import pytest

from app import extract, limits


@pytest.fixture(autouse=True)
def fresh_state():
    extract._cache.clear()
    limits.info_bucket._buckets.clear()
    limits.download_bucket._buckets.clear()


def stream(format_id, **kw):
    """A raw yt-dlp format dict."""
    return {
        "format_id": format_id,
        "url": f"https://rr1.googlevideo.com/{format_id}",
        "protocol": "https",
        "ext": "mp4",
        "vcodec": "none",
        "acodec": "none",
        **kw,
    }


def video(format_id, height, width=None, vcodec="avc1.64", **kw):
    width = width or height * 16 // 9
    return stream(format_id, height=height, width=width, vcodec=vcodec, **kw)


AUDIO = stream("140", ext="m4a", acodec="mp4a.40.2", abr=129, filesize=1000)
