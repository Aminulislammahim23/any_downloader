"""Extraction worker: imports yt-dlp and extracts one video.

Runs as its own process (python -m app.worker) so a hung extraction can really
be killed: Python threads can't be. JSON in on stdin, JSON out on stdout.
"""

import json
import os
import shutil
import sys
import tempfile

import yt_dlp
from yt_dlp.networking.exceptions import HTTPError
from yt_dlp.utils import DownloadError, GeoRestrictedError

from .errors import classify

_INFO_KEYS = ("id", "title", "thumbnail", "duration", "uploader", "channel", "live_status")
_FORMAT_KEYS = (
    "format_id", "format_note", "ext", "url", "protocol", "width", "height", "fps",
    "filesize", "filesize_approx", "vcodec", "acodec", "abr", "tbr", "audio_channels",
    "language_preference", "has_drm", "http_headers",
)  # fmt: skip


class _Logger:
    def debug(self, msg): ...
    def info(self, msg): ...

    def warning(self, msg):
        print("warning:", msg, file=sys.stderr)

    def error(self, msg):
        print("error:", msg, file=sys.stderr)


def _prune(info: dict) -> dict:
    out = {k: info.get(k) for k in _INFO_KEYS}
    out["formats"] = [{k: f.get(k) for k in _FORMAT_KEYS} for f in info.get("formats") or []]
    return out


def extract(job: dict) -> dict:
    source, cookies = job["source"], job.get("cookies_file")
    opts = {
        "quiet": True,
        "no_warnings": False,
        "noprogress": True,
        "logger": _Logger(),
        "noplaylist": True,
        "skip_download": True,
        "cachedir": False,
        "socket_timeout": 10,
        "extractor_retries": 1,
        "http_headers": {"User-Agent": job["user_agent"]},
        # Never fall through to yt-dlp's generic extractor (it fetches anything).
        "allowed_extractors": [source],
    }
    if source == "instagram":
        # Carousels can mix photos and videos; a photo must not fail the post.
        opts["ignore_no_formats_error"] = True

    with tempfile.TemporaryDirectory(prefix="extract-") as tmp:
        if cookies:
            # yt-dlp rewrites its cookie file on exit, so give it a private copy.
            opts["cookiefile"] = shutil.copyfile(cookies, os.path.join(tmp, "cookies.txt"))
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(job["url"], download=False)
        except DownloadError as exc:
            cause = exc.exc_info[1] if exc.exc_info else None
            message = str(exc)
            http = getattr(cause, "cause", None)
            if isinstance(http, HTTPError):
                message += f" HTTP Error {http.status}"
            print("extraction failed:", message, file=sys.stderr)
            code = classify(
                message,
                source,
                has_cookies=bool(cookies),
                geo=isinstance(cause, GeoRestrictedError),
            )
            return {"error": code}

    if info and info.get("_type") == "playlist":
        videos = [e for e in info.get("entries") or [] if e and e.get("formats")]
        if not videos:
            return {"error": "no_video"}
        info = {**videos[0], "title": info.get("title") or videos[0].get("title")}
    return {"info": _prune(info)} if info else {"error": "extract_failed"}


if __name__ == "__main__":
    out, sys.stdout = sys.stdout, sys.stderr  # keep stdout clean for the result
    json.dump(extract(json.load(sys.stdin)), out)
