"""URL allowlisting. Nothing the user types is ever fetched as typed.

A link is parsed down to (source, video id) and a canonical URL is rebuilt from
those, so ports, credentials, extra hosts, and odd paths cannot survive.
"""

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit

from .errors import AppError

YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
}
YOUTU_BE_HOSTS = {"youtu.be", "www.youtu.be"}
INSTAGRAM_HOSTS = {"instagram.com", "www.instagram.com", "m.instagram.com"}

# Hosts that media bytes may be fetched from (including after redirects).
MEDIA_HOST_SUFFIXES = (".googlevideo.com", ".cdninstagram.com", ".fbcdn.net")

_YT_ID = re.compile(r"[A-Za-z0-9_-]{11}", re.ASCII)
_YT_PATH = re.compile(r"/(?:shorts|live|embed|v)/([^/]+)/?")
_IG_PATH = re.compile(r"(?:/[\w.]+)?/(p|reel|reels|tv)/([A-Za-z0-9_-]{5,64})/?", re.ASCII)


@dataclass(frozen=True)
class VideoRef:
    source: str  # "youtube" | "instagram"
    url: str  # canonical


def parse_video_url(raw: str) -> VideoRef:
    raw = raw.strip()
    # Reject anything parsers might disagree about (whitespace, control, "\\").
    if not raw or len(raw) > 2048 or re.search(r"[\s\x00-\x1f\x7f\\]", raw):
        raise AppError("unsupported_url")
    try:
        parts = urlsplit(raw)
        host, port = (parts.hostname or "").lower(), parts.port
    except ValueError:
        raise AppError("unsupported_url") from None
    if parts.scheme.lower() not in {"http", "https"} or "@" in parts.netloc:
        raise AppError("unsupported_url")
    if port not in (None, 80, 443):
        raise AppError("unsupported_url")

    if host in YOUTUBE_HOSTS or host in YOUTU_BE_HOSTS:
        video_id = ""
        if host in YOUTU_BE_HOSTS:
            video_id = parts.path.strip("/")
        elif parts.path.rstrip("/") == "/watch":
            video_id = parse_qs(parts.query).get("v", [""])[0]
        elif m := _YT_PATH.fullmatch(parts.path):
            video_id = m.group(1)
        if _YT_ID.fullmatch(video_id):
            return VideoRef("youtube", f"https://www.youtube.com/watch?v={video_id}")
    elif host in INSTAGRAM_HOSTS:
        if m := _IG_PATH.fullmatch(parts.path):
            kind = "reel" if m.group(1) == "reels" else m.group(1)
            return VideoRef("instagram", f"https://www.instagram.com/{kind}/{m.group(2)}/")
    raise AppError("unsupported_url")


def is_allowed_media_url(url: str) -> bool:
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return False
    return (
        parts.scheme == "https"
        and port in (None, 443)
        and "@" not in parts.netloc
        and (parts.hostname or "").lower().endswith(MEDIA_HOST_SUFFIXES)
    )
