"""Per-IP limits, in memory. Run a single server process so they are global."""

import ipaddress
import time
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager

from starlette.requests import HTTPConnection

from .config import settings
from .errors import AppError


def client_key(request: HTTPConnection) -> str:
    ip = request.client.host if request.client else "unknown"
    if settings.trust_proxy_headers:
        # The last entry is the one our own proxy added; earlier ones are forgeable.
        forwarded = request.headers.get("x-forwarded-for", "").split(",")[-1].strip()
        ip = forwarded or ip
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return ip
    if addr.version == 4:
        return str(addr)
    if addr.ipv4_mapped:
        return str(addr.ipv4_mapped)
    # One IPv6 user typically owns a whole /64.
    return str(ipaddress.IPv6Network((addr.packed, 64), strict=False))


class TokenBucket:
    def __init__(self, per_minute: int, clock=time.monotonic):
        self.capacity = float(per_minute)
        self.rate = per_minute / 60
        self._clock = clock
        self._buckets: dict[str, tuple[float, float]] = {}

    def check(self, key: str) -> None:
        now = self._clock()
        if len(self._buckets) > 10_000:
            # After a minute a bucket is full again, i.e. the same as no entry.
            self._buckets = {k: v for k, v in self._buckets.items() if now - v[1] < 60}
        tokens, last = self._buckets.get(key, (self.capacity, now))
        tokens = min(self.capacity, tokens + (now - last) * self.rate)
        if tokens < 1:
            self._buckets[key] = (tokens, now)
            raise AppError("rate_limited")
        self._buckets[key] = (tokens - 1, now)


class DownloadSlots:
    def __init__(self, per_key: int, total: int):
        self.per_key, self.total = per_key, total
        self._active: Counter[str] = Counter()

    @contextmanager
    def hold(self, key: str) -> Iterator[None]:
        if self._active[key] >= self.per_key:
            raise AppError("too_many_downloads")
        if self._active.total() >= self.total:
            raise AppError("busy")
        self._active[key] += 1
        try:
            yield
        finally:
            self._active[key] -= 1
            if not self._active[key]:
                del self._active[key]

    @property
    def active(self) -> int:
        return self._active.total()


info_bucket = TokenBucket(settings.info_rate_per_minute)
download_bucket = TokenBucket(settings.download_rate_per_minute)
download_slots = DownloadSlots(settings.max_downloads_per_ip, settings.max_downloads_total)
