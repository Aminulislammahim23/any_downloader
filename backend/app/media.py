"""Fetch source media over HTTP.

Media is fetched in bounded ranges because googlevideo throttles long single
requests to roughly playback speed; this also lets a dropped connection resume.
"""

import asyncio
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from urllib.parse import urljoin

import httpx

from .urls import is_allowed_media_url

RANGE_SIZE = 10 * 1024 * 1024
READ_SIZE = 64 * 1024
MAX_FAILURES = 3


class MediaError(Exception):
    """The source refused or broke off."""


def make_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=httpx.Timeout(30, connect=10),
        limits=httpx.Limits(max_connections=200),
        follow_redirects=False,  # each hop is checked below
    )


def request_headers(stream: dict) -> dict[str, str]:
    headers = {k: str(v) for k, v in (stream.get("http_headers") or {}).items()}
    return {**headers, "Accept-Encoding": "identity"}


@asynccontextmanager
async def _get(client: httpx.AsyncClient, url: str, headers: dict[str, str]):
    for _ in range(5):
        if not is_allowed_media_url(url):
            raise MediaError("media URL host is not allowed")
        async with client.stream("GET", url, headers=headers) as r:
            if not r.is_redirect:
                yield r
                return
            url = urljoin(url, r.headers.get("location", ""))
    raise MediaError("too many redirects")


def _range_total(r: httpx.Response) -> int | None:
    m = re.fullmatch(r"bytes \d+-\d+/(\d+)", r.headers.get("content-range", ""))
    return int(m.group(1)) if m else None


@dataclass(frozen=True)
class Media:
    client: httpx.AsyncClient
    url: str
    headers: dict[str, str]
    total: int | None
    ranges: bool

    async def read(self, start: int = 0, end: int | None = None) -> AsyncIterator[bytes]:
        """Yield bytes start..end (inclusive); raise rather than end early."""
        if not self.ranges or self.total is None:
            async with _get(self.client, self.url, self.headers) as r:
                if r.status_code != 200:
                    raise MediaError(f"HTTP {r.status_code}")
                async for block in r.aiter_raw(READ_SIZE):
                    yield block
            return

        pos, last, failures = start, self.total - 1 if end is None else end, 0
        while pos <= last:
            before = pos
            headers = {
                **self.headers,
                "Range": f"bytes={pos}-{min(pos + RANGE_SIZE - 1, last)}",
            }
            error: Exception = MediaError("empty response")
            try:
                async with _get(self.client, self.url, headers) as r:
                    if r.status_code != 206:
                        raise MediaError(f"HTTP {r.status_code}")
                    async for block in r.aiter_raw(READ_SIZE):
                        block = block[: last + 1 - pos]
                        pos += len(block)
                        if block:
                            yield block
            except (httpx.HTTPError, MediaError) as exc:
                error = exc
            if pos > before:
                failures = 0
                continue
            failures += 1
            if failures >= MAX_FAILURES:
                raise MediaError(f"gave up at byte {pos}: {error!r}")
            await asyncio.sleep(failures)


async def open_media(client: httpx.AsyncClient, stream: dict) -> Media:
    """Probe a stream: is it reachable, how big is it, can it be ranged?"""
    headers = request_headers(stream)
    try:
        async with _get(client, stream["url"], {**headers, "Range": "bytes=0-0"}) as r:
            if r.status_code == 206 and (total := _range_total(r)) is not None:
                return Media(client, stream["url"], headers, total, True)
            if r.status_code == 200:
                length = r.headers.get("content-length", "")
                total = int(length) if length.isdigit() else None
                return Media(client, stream["url"], headers, total, False)
            raise MediaError(f"HTTP {r.status_code}")
    except httpx.HTTPError as exc:
        raise MediaError(repr(exc)) from exc
