"""The /api/download response.

A plain ASGI response rather than StreamingResponse, because it needs to:
  * watch for client disconnects from the very start (extraction included);
  * drop clients that stop reading, so they can't hold slots and processes;
  * produce the first bytes BEFORE committing to a 200, so failures get a real
    status code;
  * never terminate a failed body cleanly. The connection is cut instead, so the
    browser reports a failed download rather than saving a truncated file.
"""

import asyncio
import hashlib
import html
import logging
import re
from collections.abc import AsyncIterator
from contextlib import aclosing

import httpx
from starlette.datastructures import Headers
from starlette.responses import HTMLResponse, JSONResponse, Response
from starlette.types import Receive, Scope, Send

from .config import settings
from .errors import AppError
from .extract import get_info
from .ffmpeg import OUTPUT_ARGS, merge_args, run_ffmpeg
from .filenames import content_disposition, sanitize_filename
from .formats import Option, build_options
from .limits import DownloadSlots
from .media import MediaError, open_media
from .urls import VideoRef

log = logging.getLogger("app.download")

CONTENT_TYPES = {
    "mp4": "video/mp4",
    "webm": "video/webm",
    "m4a": "audio/mp4",
    "mp3": "audio/mpeg",
}


class ClientStalled(Exception):
    pass


def parse_range(header: str | None, total: int) -> tuple[int, int] | None:
    """One satisfiable byte range, or None to send the whole file."""
    m = re.fullmatch(r"bytes=(\d*)-(\d*)", (header or "").strip(), re.ASCII)
    if not m or not (m[1] or m[2]) or total <= 0:
        return None
    if not m[1]:
        start, end = max(0, total - int(m[2])), total - 1
    else:
        start, end = int(m[1]), min(int(m[2]) if m[2] else total - 1, total - 1)
    return (start, end) if start <= end else None


def error_response(exc: AppError, accept: str) -> Response:
    if "text/html" not in accept:
        return JSONResponse({"error": {"code": exc.code, "message": exc.message}}, exc.status)
    home = html.escape(settings.cors_origins[0] if settings.cors_origins else "/", quote=True)
    return HTMLResponse(
        '<!doctype html><html lang="en"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width"><title>Download failed</title>'
        "<style>:root{color-scheme:light dark}body{font:16px/1.5 system-ui;max-width:32rem;"
        "margin:20vh auto;padding:0 1.5rem}</style>"
        f'<h1>Download failed</h1><p>{html.escape(exc.message)}</p><a href="{home}">Go back</a>',
        exc.status,
    )


class DownloadResponse(Response):
    def __init__(
        self, ref: VideoRef, format_id: str, client: httpx.AsyncClient, slots: DownloadSlots, key: str
    ):
        super().__init__()
        self.ref, self.format_id = ref, format_id
        self.client, self.slots, self.key = client, slots, key
        self.started = False

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def guarded_send(message) -> None:
            try:
                await asyncio.wait_for(send(message), settings.stall_timeout)
            except TimeoutError:
                raise ClientStalled from None

        async def disconnected() -> None:
            while (await receive())["type"] != "http.disconnect":
                pass

        work = asyncio.create_task(self._run(Headers(scope=scope), guarded_send))
        watch = asyncio.create_task(disconnected())
        try:
            await asyncio.wait({work, watch}, return_when=asyncio.FIRST_COMPLETED)
            if not work.done():
                log.info("client disconnected, aborting %s", self.ref.url)
        finally:
            work.cancel()
            watch.cancel()
            await asyncio.gather(work, watch, return_exceptions=True)

        error = None if work.cancelled() else work.exception()
        if error is None:
            return
        if not isinstance(error, AppError):
            log.error("download of %s failed", self.ref.url, exc_info=error)
            error = AppError(
                "source_failed" if isinstance(error, MediaError | TimeoutError) else "internal"
            )
        if not self.started:
            accept = Headers(scope=scope).get("accept", "")
            await error_response(error, accept)(scope, receive, send)
        # Otherwise: return without ending the body; the server cuts the connection.

    async def _run(self, headers: Headers, send: Send) -> None:
        with self.slots.hold(self.key):
            try:
                await self._deliver(headers, send, fresh=False)
            except MediaError as exc:
                if self.started:
                    raise
                # Media URLs expire and are sometimes refused; get new ones once.
                log.info("retrying %s with fresh URLs: %s", self.ref.url, exc)
                await self._deliver(headers, send, fresh=True)

    async def _deliver(self, headers: Headers, send: Send, *, fresh: bool) -> None:
        info = await get_info(self.ref, self.client, fresh=fresh)
        options = {o.public.format_id: o for o in build_options(info, settings.max_filesize)}
        option = options.get(self.format_id)
        if option is None:
            raise AppError("format_gone")

        out = {
            "content-type": CONTENT_TYPES.get(option.public.ext, "application/octet-stream"),
            "content-disposition": content_disposition(self._filename(info, option)),
            "cache-control": "no-store",
            "x-content-type-options": "nosniff",
        }
        if option.mode == "proxy":
            status, body = await self._proxy(info, option, headers, out)
        else:
            status, body = 200, await self._converted(option)
            out["accept-ranges"] = "none"

        async with aclosing(body):
            sent = 0
            # Nothing is committed until the first bytes exist.
            async with asyncio.timeout(settings.stall_timeout):
                block = await anext(body, None)
            if block is None:
                raise MediaError("no output")
            await send(
                {
                    "type": "http.response.start",
                    "status": status,
                    "headers": [(k.encode(), v.encode("latin-1")) for k, v in out.items()],
                }
            )
            self.started = True
            while block is not None:
                sent += len(block)
                if sent > settings.max_filesize:
                    raise AppError("too_large")
                await send({"type": "http.response.body", "body": block, "more_body": True})
                block = await anext(body, None)
        await send({"type": "http.response.body", "body": b"", "more_body": False})

    @staticmethod
    def _filename(info: dict, option: Option) -> str:
        suffix = "" if option.public.resolution == "audio" else option.public.resolution
        return sanitize_filename(info.get("title") or "video", option.public.ext, suffix)

    async def _proxy(
        self, info: dict, option: Option, headers: Headers, out: dict[str, str]
    ) -> tuple[int, AsyncIterator[bytes]]:
        media = await open_media(self.client, option.streams[0])
        if media.total is None:
            return 200, media.read()
        if media.total > settings.max_filesize:
            raise AppError("too_large")
        if not media.ranges:
            out["content-length"] = str(media.total)
            return 200, media.read()

        # The CDN URL changes between requests, the file doesn't: this is what
        # lets a browser resume.
        identity = f"{self.ref.url}|{option.streams[0]['format_id']}|{media.total}"
        etag = f'"{hashlib.sha256(identity.encode()).hexdigest()[:32]}"'
        out |= {"accept-ranges": "bytes", "etag": etag}
        wanted = parse_range(headers.get("range"), media.total)
        if wanted is None or headers.get("if-range", etag) != etag:
            out["content-length"] = str(media.total)
            return 200, media.read()
        start, end = wanted
        out["content-length"] = str(end - start + 1)
        out["content-range"] = f"bytes {start}-{end}/{media.total}"
        return 206, media.read(start, end)

    async def _converted(self, option: Option) -> AsyncIterator[bytes]:
        inputs = [
            s if (s.get("protocol") or "").startswith("m3u8") else await open_media(self.client, s)
            for s in option.streams
        ]
        sizes = [getattr(i, "total", None) or 0 for i in inputs]
        if sum(sizes) > settings.max_filesize and option.mode == "merge":
            raise AppError("too_large")
        if option.mode == "merge":
            args = merge_args(len(inputs) > 1)
        elif option.mode == "m4a":
            # Unknown codecs come from Instagram MP4s, which carry AAC.
            acodec = option.streams[0].get("acodec") or "mp4a"
            args = OUTPUT_ARGS["m4a" if acodec.startswith("mp4a") else "m4a-transcode"]
        else:
            args = OUTPUT_ARGS["mp3"]
        return run_ffmpeg(inputs, args)
