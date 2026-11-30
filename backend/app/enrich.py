"""Fill in what Instagram leaves out: duration and file sizes.

Best effort: a failure only means a size or duration stays unknown.
"""

import asyncio
import logging

import httpx

from .extract import kill_group
from .formats import build_options
from .media import MediaError, open_media, request_headers

log = logging.getLogger("app.enrich")
TIMEOUT = 8


async def _probe_duration(stream: dict) -> float | None:
    headers = "".join(f"{k}: {v}\r\n" for k, v in request_headers(stream).items())
    proc = await asyncio.create_subprocess_exec(
        "ffprobe", "-v", "error", "-protocol_whitelist", "https,tls,tcp",
        "-headers", headers, "-show_entries", "format=duration", "-of", "csv=p=0", stream["url"],
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        start_new_session=True,
    )  # fmt: skip
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), TIMEOUT)
        return float(out)
    except (TimeoutError, ValueError):
        return None
    finally:
        if proc.returncode is None:
            kill_group(proc)
            await proc.wait()


async def _probe_size(client: httpx.AsyncClient, stream: dict) -> None:
    try:
        async with asyncio.timeout(TIMEOUT):
            stream["filesize"] = (await open_media(client, stream)).total
    except (MediaError, TimeoutError) as exc:
        log.info("size probe failed: %r", exc)


async def enrich(client: httpx.AsyncClient, info: dict) -> None:
    """Update `info` in place. Only streams a user can be offered are probed."""
    streams = {
        s["format_id"]: s
        for option in build_options(info, max_filesize=2**63)
        for s in option.streams
    }.values()
    unsized = [s for s in streams if not s.get("filesize") and not s.get("filesize_approx")]
    await asyncio.gather(*(_probe_size(client, s) for s in unsized))
    if not info.get("duration") and streams:
        smallest = min(streams, key=lambda s: s.get("filesize") or 2**63)
        info["duration"] = await _probe_duration(smallest)
