import pytest

from app.errors import AppError
from app.urls import is_allowed_media_url, parse_video_url

YT = "https://www.youtube.com/watch?v=aqz-KE-bpKQ"


@pytest.mark.parametrize(
    "raw, canonical",
    [
        (YT, YT),
        ("http://youtube.com/watch?v=aqz-KE-bpKQ", YT),
        ("https://m.youtube.com/watch?app=x&v=aqz-KE-bpKQ&list=PL123&t=5", YT),
        ("https://music.youtube.com/watch?v=aqz-KE-bpKQ", YT),
        ("HTTPS://WWW.YouTube.COM/watch?v=aqz-KE-bpKQ", YT),
        ("  https://youtu.be/aqz-KE-bpKQ?si=abc \n", YT),
        ("https://www.youtube.com/shorts/aqz-KE-bpKQ", YT),
        ("https://www.youtube.com/live/aqz-KE-bpKQ/", YT),
        ("https://www.youtube.com:443/watch?v=aqz-KE-bpKQ", YT),
        ("https://instagram.com/reel/Cabc_-123/?igsh=x", "https://www.instagram.com/reel/Cabc_-123/"),
        ("https://www.instagram.com/reels/Cabc123", "https://www.instagram.com/reel/Cabc123/"),
        ("https://www.instagram.com/some.user/p/Cabc123/", "https://www.instagram.com/p/Cabc123/"),
    ],
)
def test_accepts_and_canonicalizes(raw, canonical):
    assert parse_video_url(raw).url == canonical


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "not a url",
        "aqz-KE-bpKQ",
        "ftp://youtube.com/watch?v=aqz-KE-bpKQ",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "//youtube.com/watch?v=aqz-KE-bpKQ",
        "http://localhost:8000/",
        "http://127.0.0.1/watch?v=aqz-KE-bpKQ",
        "http://169.254.169.254/latest/meta-data",
        "http://[::1]/watch?v=aqz-KE-bpKQ",
        "http://[bad/watch?v=aqz-KE-bpKQ",
        "https://vimeo.com/1",
        # look-alike hosts and parser confusion
        "https://youtube.com.evil.com/watch?v=aqz-KE-bpKQ",
        "https://evilyoutube.com/watch?v=aqz-KE-bpKQ",
        "https://youtube.com@evil.com/watch?v=aqz-KE-bpKQ",
        "https://user:pw@youtube.com/watch?v=aqz-KE-bpKQ",
        "https://evil.com\\@youtube.com/watch?v=aqz-KE-bpKQ",
        "https://evil.com/?https://youtube.com/watch?v=aqz-KE-bpKQ",
        "https://youtube.com:8080/watch?v=aqz-KE-bpKQ",
        "https://youtube.com:99999/watch?v=aqz-KE-bpKQ",
        "https://youtube.com/watch?v=aqz-KE-bpKQ\nHost: evil",
        # right host, not a single video
        "https://www.youtube.com/",
        "https://www.youtube.com/@Blender",
        "https://www.youtube.com/playlist?list=PL123",
        "https://www.youtube.com/watch?v=tooshort",
        "https://www.youtube.com/redirect?q=http://127.0.0.1",
        "https://www.instagram.com/someuser/",
        "https://www.instagram.com/accounts/login/",
        "https://youtu.be/" + "a" * 3000,
    ],
)
def test_rejects(raw):
    with pytest.raises(AppError) as exc:
        parse_video_url(raw)
    assert (exc.value.status, exc.value.message) == (400, "That link isn't supported.")


def test_media_host_allowlist():
    assert is_allowed_media_url("https://rr4---sn-x.googlevideo.com/videoplayback?a=1")
    assert is_allowed_media_url("https://scontent.cdninstagram.com/v.mp4")
    for bad in (
        "http://rr4.googlevideo.com/x",
        "https://googlevideo.com.evil.com/x",
        "https://evilgooglevideo.com/x",
        "https://a@rr4.googlevideo.com/x",
        "https://rr4.googlevideo.com:22/x",
        "https://127.0.0.1/x",
    ):
        assert not is_allowed_media_url(bad)
