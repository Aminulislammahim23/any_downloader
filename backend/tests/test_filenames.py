import pytest

from app.filenames import content_disposition, sanitize_filename


@pytest.mark.parametrize(
    "title, expected",
    [
        ("Simple title", "Simple title.mp4"),
        ("AC/DC \\ live", "AC DC live.mp4"),
        ("../../etc/passwd", "etc passwd.mp4"),
        ("fire \U0001f525\U0001f44d\U0001f3fd wow ❤️", "fire wow.mp4"),
        ("a\x00b\x1bc\r\nd", "abc d.mp4"),
        ("rtl‮gpj", "rtlgpj.mp4"),
        ('what? "yes": <no>|*', "what yes no.mp4"),
        ("আমার গান", "আমার গান.mp4"),
        ("日本語", "日本語.mp4"),
        ("／wide／slash", "wide slash.mp4"),
        ("...hidden...", "hidden.mp4"),
        ("\U0001f525", "video.mp4"),
        ("", "video.mp4"),
        ("CON", "video CON.mp4"),
    ],
)
def test_sanitize(title, expected):
    assert sanitize_filename(title, "mp4") == expected


def test_length_is_capped_and_extension_kept():
    for title in ("x" * 500, "日" * 500):
        name = sanitize_filename(title, "mp4", "1080p")
        assert name.endswith(" (1080p).mp4")
        assert len(name) <= 140 and len(name.encode()) <= 255


def test_content_disposition_is_header_safe():
    value = content_disposition(sanitize_filename('日本 "x"\r\nSet-Cookie: a=b', "mp4"))
    assert value.isascii() and "\r" not in value and "\n" not in value
    assert value.startswith('attachment; filename="') and "filename*=UTF-8''%E6%97%A5" in value


def test_content_disposition_fallback_name():
    assert 'filename="video.mp4"' in content_disposition("日本.mp4")
