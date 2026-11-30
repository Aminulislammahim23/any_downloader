"""Error codes, their HTTP status, and the only text clients ever see.

`classify` runs inside the extraction worker and reduces a yt-dlp exception to
one of these codes; the original message is logged server-side only.
"""

import re

ERRORS: dict[str, tuple[int, str]] = {
    "unsupported_url": (400, "That link isn't supported."),
    "no_video": (400, "That post doesn't contain a video."),
    "live": (400, "Live streams and upcoming premieres can't be downloaded."),
    "private": (403, "This video is private or limited to certain members."),
    "age_restricted": (403, "This video is age-restricted and can't be downloaded."),
    "login_required": (403, "This video requires signing in, so it can't be downloaded."),
    "instagram_login": (
        403,
        "Instagram requires a logged-in session for this post. The server admin needs to "
        "provide an Instagram cookie file (IG_COOKIES_FILE).",
    ),
    "instagram_cookies_rejected": (
        403,
        "Instagram refused the server's session. The cookie file (IG_COOKIES_FILE) may have "
        "expired, or the account can't see this post.",
    ),
    "geo_blocked": (403, "This video isn't available in the server's country."),
    "drm": (403, "This video is DRM-protected and can't be downloaded."),
    "not_found": (404, "This video was removed or doesn't exist."),
    "format_gone": (404, "That format is no longer available. Search for the video again."),
    "too_long": (413, "This video is too long for this server."),
    "too_large": (413, "This file is too large for this server."),
    "platform_rate_limited": (429, "Too many requests, try again in a minute."),
    "instagram_rate_limited": (
        429,
        "Too many requests, try again in a minute. Instagram limits anonymous access; the "
        "server admin can add a cookie file (IG_COOKIES_FILE).",
    ),
    "rate_limited": (429, "Too many requests, try again in a minute."),
    "too_many_downloads": (
        429,
        "Too many downloads at once. Wait for one to finish and try again.",
    ),
    "internal": (500, "Something went wrong on our side."),
    "extract_failed": (
        502,
        "Couldn't read that video. The site may have changed; try again later.",
    ),
    "source_failed": (502, "The video source stopped responding. Please try again."),
    "busy": (503, "The server is busy. Please try again shortly."),
    "timeout": (504, "The site took too long to respond. Please try again."),
}


class AppError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code
        self.status, self.message = ERRORS[code]


# Order matters: the first match wins.
_PATTERNS: list[tuple[str, str]] = [
    # A bot check is a block on this server's IP, not a property of the video.
    (r"not a bot|http error 429|too many requests", "platform_rate_limited"),
    (r"confirm your age|age.?restricted|inappropriate for some users", "age_restricted"),
    (r"in your country|from your location|geo.?restrict|in your region", "geo_blocked"),
    (r"\bdrm\b", "drm"),
    (r"premieres in|live event will begin|is offline|live stream recording is not", "live"),
    (r"no video in this post|no video formats found", "no_video"),
    (r"private|members.?only|join this channel|followers", "private"),
    (r"not available on this app", "extract_failed"),
    (r"log.?in|sign in|cookies|empty media response|http error 401", "login_required"),
    (r"rate.?limit", "platform_rate_limited"),
    (
        r"http error (404|410)|unavailable|removed|no longer available|terminated"
        r"|does ?n.t exist|not available|deleted",
        "not_found",
    ),
    (r"unsupported url|not a valid url|no suitable extractor", "unsupported_url"),
    (r"timed out|timeout", "timeout"),
]


def classify(message: str, source: str, *, has_cookies: bool = False, geo: bool = False) -> str:
    """Map a yt-dlp error message to a code in ERRORS."""
    if geo:
        return "geo_blocked"
    # URLs (ids, wiki links) must not trigger keyword matches.
    text = re.sub(r"https?://\S+", "", message.lower().replace("’", "'"))
    code = next((c for pattern, c in _PATTERNS if re.search(pattern, text)), "extract_failed")
    if source == "instagram":
        # "rate-limit reached or login required": anonymous access was refused.
        if re.search(r"rate.?limit", text) and "429" not in text:
            code = "login_required"
        if code == "platform_rate_limited" and not has_cookies:
            return "instagram_rate_limited"
        if code == "login_required":
            return "instagram_cookies_rejected" if has_cookies else "instagram_login"
    return code
