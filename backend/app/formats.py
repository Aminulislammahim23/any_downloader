"""Turn yt-dlp's raw format list into the few options a user should see.

An Option is also the download plan: which source stream(s) to fetch and how to
deliver them. /api/info and /api/download both use build_options, so what is
listed is exactly what can be downloaded.
"""

import re
from dataclasses import dataclass
from typing import Literal

from .schemas import FormatInfo
from .urls import is_allowed_media_url

MP3_KBPS = 192


@dataclass
class Option:
    public: FormatInfo
    mode: Literal["proxy", "merge", "m4a", "mp3"]
    streams: list[dict]


def _is_hls(f: dict) -> bool:
    return (f.get("protocol") or "").startswith("m3u8")


def _has_video(f: dict) -> bool:
    # Instagram's progressive MP4s come without any codec or dimensions.
    if f.get("vcodec") == "none":
        return False
    return bool(f.get("vcodec") or f.get("height") or f.get("ext") in ("mp4", "webm"))


def _has_audio(f: dict) -> bool:
    return f.get("acodec") != "none"


def _usable(f: dict) -> bool:
    note = (f.get("format_note") or "").lower()
    return (
        bool(f.get("url"))
        and is_allowed_media_url(f["url"])
        and f.get("ext") != "mhtml"
        and not f.get("has_drm")
        and not any(bad in note for bad in ("storyboard", "damaged", "throttled"))
        and (f.get("protocol") in (None, "https") or _is_hls(f))
    )


def _lines(f: dict) -> int:
    """The "1080" in 1080p. Vertical video is named by its short side."""
    if m := re.match(r"(\d{3,4})p", f.get("format_note") or ""):
        return int(m.group(1))
    sides = [s for s in (f.get("width"), f.get("height")) if s]
    return min(sides) if sides else 0


def _codec_rank(vcodec: str | None) -> int:
    """Prefer what plays in the most players: H.264, then AV1, then the rest."""
    v = vcodec or ""
    return 2 if v.startswith("avc") else 1 if v.startswith("av01") else 0


def _video_key(f: dict) -> tuple:
    return (
        round(f.get("fps") or 0),
        not _is_hls(f),  # plain files have exact sizes and are more reliable
        _has_audio(f),  # progressive: no merge needed, resumable
        _codec_rank(f.get("vcodec")),
        f.get("tbr") or 0,
    )


def _is_aac(f: dict) -> bool:
    return (f.get("acodec") or "").startswith("mp4a")


def best_audio(formats: list[dict]) -> dict | None:
    candidates = [f for f in formats if not _has_video(f) and _has_audio(f)]
    return max(
        candidates,
        default=None,
        key=lambda f: (
            f.get("language_preference") or -1,  # original track over dubs
            not _is_hls(f),
            "drc" not in (f.get("format_id") or ""),
            bool(f.get("acodec")),
            (f.get("audio_channels") or 2) <= 2,  # surround AAC/AC-3 plays poorly
            _is_aac(f),  # every merged file is an MP4
            f.get("abr") or f.get("tbr") or 0,
        ),
    )


def _size(f: dict, duration: float | None) -> tuple[int | None, int | None]:
    """(exact, approximate); at most one is set."""
    if f.get("filesize"):
        return int(f["filesize"]), None
    if f.get("filesize_approx"):
        return None, int(f["filesize_approx"])
    if f.get("tbr") and duration:
        return None, int(f["tbr"] * 125 * duration)
    return None, None


def _total(streams: list[dict], duration: float | None) -> int | None:
    sizes = [exact or approx for exact, approx in (_size(f, duration) for f in streams)]
    return sum(s for s in sizes if s) if all(sizes) else None


def _video_option(f: dict, audio: dict | None, duration: float | None) -> Option:
    has_audio = _has_audio(f)
    merge = not has_audio and audio is not None
    streams = [f, audio] if merge and audio else [f]
    plain = not merge and not _is_hls(f)
    # A remux adds container overhead, so only untouched files have exact sizes.
    exact, approx = _size(f, duration) if plain else (None, _total(streams, duration))
    acodec = audio.get("acodec") if merge and audio else f.get("acodec")
    return Option(
        FormatInfo(
            format_id=f["format_id"],
            ext=(f.get("ext") or "mp4") if plain else "mp4",
            resolution=f"{_lines(f)}p" if _lines(f) else "original",
            fps=f.get("fps"),
            filesize=exact,
            filesize_approx=approx,
            vcodec=f.get("vcodec"),
            acodec=acodec,
            has_audio=has_audio,
            needs_merge=merge,
            direct_url=f["url"] if plain and has_audio else None,
        ),
        "proxy" if plain else "merge",
        streams,
    )


def _audio_options(source: dict, duration: float | None) -> list[Option]:
    audio_only = not _has_video(source)
    # An AAC file can be handed over untouched; otherwise ffmpeg extracts it.
    plain = audio_only and _is_aac(source) and not _is_hls(source)
    exact, approx = _size(source, duration) if audio_only else (None, None)
    if not plain:
        exact, approx = None, exact or approx

    def option(fid, ext, acodec, exact, approx, mode):
        return Option(
            FormatInfo(
                format_id=fid, ext=ext, resolution="audio", vcodec="none", acodec=acodec,
                filesize=exact, filesize_approx=approx, has_audio=True, needs_merge=False,
            ),
            mode,
            [source],
        )  # fmt: skip

    mp3_size = int(MP3_KBPS * 125 * duration) if duration else None
    return [
        option(
            "audio-m4a", "m4a", source.get("acodec") if plain else "mp4a",
            exact, approx, "proxy" if plain else "m4a",
        ),
        option("audio-mp3", "mp3", "mp3", None, mp3_size, "mp3"),
    ]  # fmt: skip


def build_options(info: dict, max_filesize: int) -> list[Option]:
    duration = info.get("duration")
    formats = [f for f in info.get("formats") or [] if _usable(f)]
    audio = best_audio(formats)

    best: dict[int, dict] = {}
    unlabeled: list[dict] = []
    for f in filter(_has_video, formats):
        lines = _lines(f)
        if not lines:
            unlabeled.append(f)
        elif lines not in best or _video_key(f) > _video_key(best[lines]):
            best[lines] = f

    videos = [best[n] for n in sorted(best, reverse=True)]
    # A file of unknown resolution is only worth listing when it is all there is,
    # or when it is the only one with sound.
    has_sound = audio is not None or any(_has_audio(f) for f in videos)
    extra = [f for f in unlabeled if not has_sound and _has_audio(f)]
    if not videos:
        extra = extra or unlabeled
    videos += extra[:1]

    options = [_video_option(f, audio, duration) for f in videos]
    # Without a separate audio stream, take audio from the smallest muxed video.
    muxed = [f for f in reversed(videos) if _has_audio(f)]
    if source := audio or (muxed[0] if muxed else None):
        options += _audio_options(source, duration)

    def fits(o: Option) -> bool:
        return (o.public.filesize or o.public.filesize_approx or 0) <= max_filesize

    return [o for o in options if fits(o)]
