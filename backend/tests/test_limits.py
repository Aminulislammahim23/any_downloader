import dataclasses

import pytest
from starlette.requests import Request

from app import limits
from app.errors import AppError
from app.limits import DownloadSlots, TokenBucket, client_key


def test_bucket_refills_and_is_per_key():
    now = [0.0]
    bucket = TokenBucket(10, clock=lambda: now[0])
    for _ in range(10):
        bucket.check("a")
    with pytest.raises(AppError) as exc:
        bucket.check("a")
    assert exc.value.status == 429
    bucket.check("b")
    now[0] += 6
    bucket.check("a")


def test_download_slots():
    slots = DownloadSlots(per_key=1, total=2)
    with slots.hold("a"):
        with pytest.raises(AppError), slots.hold("a"):
            pass
        with slots.hold("b"), pytest.raises(AppError) as exc, slots.hold("c"):
            pass
        assert exc.value.status == 503
    assert slots.active == 0


def request(ip, forwarded):
    return Request(
        {"type": "http", "client": (ip, 1), "headers": [(b"x-forwarded-for", forwarded.encode())]}
    )


def test_client_key(monkeypatch):
    assert client_key(request("9.9.9.9", "1.1.1.1")) == "9.9.9.9"
    assert client_key(request("::ffff:9.9.9.9", "")) == "9.9.9.9"
    assert client_key(request("2001:db8::1", "")) == client_key(request("2001:db8::2", ""))
    monkeypatch.setattr(
        limits, "settings", dataclasses.replace(limits.settings, trust_proxy_headers=True)
    )
    # Only the hop our proxy appended is trusted.
    assert client_key(request("10.0.0.1", "6.6.6.6, 1.1.1.1")) == "1.1.1.1"
