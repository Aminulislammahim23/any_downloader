"""Run the extraction worker with a hard timeout, and cache results briefly."""

import asyncio
import json
import logging
import os
import signal
import sys
import time
from collections import OrderedDict

import httpx

from .config import settings
from .errors import ERRORS, AppError
from .urls import VideoRef

log = logging.getLogger("app.extract")

_CACHE_MAX = 128
_cache: OrderedDict[str, tuple[float, dict]] = OrderedDict()
_slots = asyncio.Semaphore(settings.max_extractions)


def worker_env() -> dict[str, str]:
    # pip installs the `deno` binary next to python; make it findable even when
    # the virtualenv isn't activated.
    bin_dir = os.path.dirname(sys.executable)
    return {**os.environ, "PATH": bin_dir + os.pathsep + os.environ.get("PATH", "")}


def kill_group(proc: asyncio.subprocess.Process) -> None:
    """Kill a process started with start_new_session=True and all its children."""
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


async def _run_worker(ref: VideoRef) -> dict:
    cookies = settings.ig_cookies_file if ref.source == "instagram" else None
    if cookies and not os.path.isfile(cookies):
        log.warning("IG_COOKIES_FILE does not exist: %s", cookies)
        cookies = None
    job = {
        "url": ref.url,
        "source": ref.source,
        "user_agent": settings.user_agent,
        "cookies_file": cookies,
    }
    proc = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "app.worker",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        start_new_session=True,
        cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        env=worker_env(),
    )  # fmt: skip
    try:
        stdout, stderr = await asyncio.wait_for(
            proc.communicate(json.dumps(job).encode()), settings.extract_timeout
        )
    except TimeoutError:
        log.warning("extraction timed out: %s", ref.url)
        raise AppError("timeout") from None
    finally:
        # Also covers cancellation (client went away).
        if proc.returncode is None:
            kill_group(proc)
            await proc.wait()

    try:
        result = json.loads(stdout)
    except ValueError:
        result = {"error": "extract_failed"}
    if code := result.get("error"):
        log.warning("extraction of %s -> %s\n%s", ref.url, code, stderr.decode(errors="replace"))
        raise AppError(code if code in ERRORS else "extract_failed")
    return result["info"]


async def get_info(ref: VideoRef, client: httpx.AsyncClient, *, fresh: bool = False) -> dict:
    hit = _cache.get(ref.url)
    if hit and not fresh and time.monotonic() - hit[0] < settings.info_cache_seconds:
        return hit[1]
    try:
        await asyncio.wait_for(_slots.acquire(), 10)
    except TimeoutError:
        raise AppError("busy") from None
    try:
        info = await _run_worker(ref)
    finally:
        _slots.release()

    if info.get("live_status") in {"is_live", "is_upcoming", "post_live"}:
        raise AppError("live")
    if ref.source == "instagram":
        from .enrich import enrich  # enrich imports this module

        await enrich(client, info)
    if (info.get("duration") or 0) > settings.max_duration:
        raise AppError("too_long")
    _cache[ref.url] = (time.monotonic(), info)
    _cache.move_to_end(ref.url)
    while len(_cache) > _CACHE_MAX:
        _cache.popitem(last=False)
    return info
