import pytest

from app.errors import ERRORS, classify

BOT = "Sign in to confirm you’re not a bot. Use --cookies-from-browser or --cookies"


@pytest.mark.parametrize(
    "message, status",
    [
        ("Private video. Sign in if you've been granted access to this video", 403),
        ("Sign in to confirm your age. This video may be inappropriate for some users.", 403),
        ("Join this channel to get access to members-only content", 403),
        ("The uploader has not made this video available in your country", 403),
        ("This video is DRM protected", 403),
        ("Video unavailable. This video has been removed by the uploader", 404),
        ("This video is unavailable", 404),
        ("Unable to download webpage: HTTP Error 404: Not Found", 404),
        ("HTTP Error 429: Too Many Requests", 429),
        ("Video unavailable. The current session has been rate-limited by YouTube", 429),
        (BOT, 429),
        ("Unsupported URL: x", 400),
        ("Premieres in 3 hours", 400),
        ("The following content is not available on this app", 502),
        ("Some new kind of breakage; please report this issue on https://x/private", 502),
    ],
)
def test_youtube_messages(message, status):
    assert ERRORS[classify("ERROR: [youtube] abc: " + message, "youtube")][0] == status


@pytest.mark.parametrize(
    "message, code",
    [
        ("Instagram sent an empty media response. use --cookies", "instagram_login"),
        ("Requested content is not available, rate-limit reached or login required", "instagram_login"),
        ("You need to log in to access this content", "instagram_login"),
        ("HTTP Error 429: Too Many Requests", "instagram_rate_limited"),
        ("There is no video in this post", "no_video"),
    ],
)
def test_instagram_messages(message, code):
    assert classify(message, "instagram") == code
    assert "IG_COOKIES_FILE" in ERRORS[code][1] or code == "no_video"


def test_instagram_with_cookies_blames_the_cookies():
    assert classify("login required", "instagram", has_cookies=True) == "instagram_cookies_rejected"
