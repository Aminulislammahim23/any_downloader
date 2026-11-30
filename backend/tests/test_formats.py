from app.formats import best_audio, build_options

from .conftest import AUDIO, stream, video

BIG = 10**12


def options(formats, duration=100, limit=BIG):
    return build_options({"formats": formats, "duration": duration}, limit)


def videos(formats, **kw):
    return [o.public for o in options(formats, **kw) if o.public.resolution != "audio"]


def test_one_option_per_resolution_highest_first():
    out = videos([video("a", 360), video("b", 1080), video("c", 720), video("d", 1080, tbr=1), AUDIO])
    assert [f.resolution for f in out] == ["1080p", "720p", "360p"]
    assert out[0].format_id == "d"


def test_drops_broken_entries():
    out = options(
        [
            stream("sb0", ext="mhtml", height=180, width=320, vcodec=None),
            video("drm", 1080, has_drm=True),
            video("nourl", 1080, url=None),
            video("dmg", 1080, format_note="1080p, DAMAGED"),
            video("rtmp", 1080, protocol="rtmp"),
            video("ssrf", 1080, url="https://127.0.0.1/x"),
            stream("773", ext="m4a", vcodec=None, acodec=None),
            video("ok", 720),
            AUDIO,
        ]
    )
    assert [o.public.format_id for o in out] == ["ok", "audio-m4a", "audio-mp3"]


def test_video_only_is_merged_with_audio():
    o = options([video("137", 1080, filesize=5000), AUDIO])[0]
    assert o.mode == "merge"
    assert [s["format_id"] for s in o.streams] == ["137", "140"]
    f = o.public
    assert (f.has_audio, f.needs_merge, f.direct_url) == (False, True, None)
    assert (f.filesize, f.filesize_approx) == (None, 6000)
    assert f.acodec == "mp4a.40.2"


def test_progressive_is_proxied():
    o = options([video("18", 360, acodec="mp4a", filesize=7), AUDIO])[0]
    assert o.mode == "proxy"
    assert o.public.has_audio and not o.public.needs_merge and o.public.direct_url
    assert o.public.filesize == 7


def test_progressive_beats_video_only_at_same_resolution_and_fps():
    out = videos([video("134", 360, fps=30, tbr=999), video("18", 360, fps=30, acodec="mp4a"), AUDIO])
    assert [f.format_id for f in out] == ["18"]


def test_preference_fps_then_plain_then_codec():
    same = [
        video("vp9", 1080, fps=60, vcodec="vp9", ext="webm", tbr=9000),
        video("hls", 1080, fps=60, protocol="m3u8_native", tbr=9000),
        video("avc", 1080, fps=60),
        video("av1", 1080, fps=60, vcodec="av01.0"),
        video("slow", 1080, fps=30, tbr=9000),
        AUDIO,
    ]
    assert [f.format_id for f in videos(same)] == ["avc"]


def test_merged_webm_source_is_delivered_as_mp4():
    assert videos([video("313", 2160, vcodec="vp9", ext="webm"), AUDIO])[0].ext == "mp4"


def test_vertical_video_is_named_by_short_side():
    assert videos([video("a", 1920, width=1080), AUDIO])[0].resolution == "1080p"


def test_resolution_prefers_platform_label():
    # Ultra-wide: YouTube calls 1920x800 "1080p".
    assert videos([video("a", 800, width=1920, format_note="1080p60"), AUDIO])[0].resolution == "1080p"


def test_silent_video_without_any_audio():
    out = options([video("a", 720)])
    assert [o.public.format_id for o in out] == ["a"]
    assert not out[0].public.has_audio and not out[0].public.needs_merge


def test_instagram_unknown_codecs_count_as_progressive():
    out = options([video("0", 1280, width=720, vcodec=None, acodec=None)])
    assert [(o.public.format_id, o.mode) for o in out] == [
        ("0", "proxy"), ("audio-m4a", "m4a"), ("audio-mp3", "mp3"),
    ]  # fmt: skip


def test_best_audio_prefers_original_stereo_non_drc():
    pick = best_audio(
        [
            AUDIO,
            {**AUDIO, "format_id": "140-drc", "abr": 200},
            {**AUDIO, "format_id": "258", "abr": 388, "audio_channels": 6},
            {**AUDIO, "format_id": "251", "acodec": "opus", "abr": 160},
            {**AUDIO, "format_id": "dub", "abr": 300, "language_preference": -10},
            {**AUDIO, "format_id": "hls", "abr": 300, "protocol": "m3u8_native"},
        ]
    )
    assert pick["format_id"] == "140"


def test_filesize_guard_hides_oversized():
    out = options([video("big", 2160, filesize=10_000), video("ok", 720, filesize=100), AUDIO], limit=5000)
    assert [o.public.format_id for o in out][0] == "ok"


def unlabeled(format_id, **kw):
    """Instagram progressive: no codecs, no dimensions."""
    return stream(format_id, vcodec=None, acodec=None, **kw)


def test_unlabeled_progressive_is_skipped_when_labeled_formats_have_sound():
    out = options([unlabeled("1"), video("v", 720), AUDIO])
    assert [o.public.format_id for o in out] == ["v", "audio-m4a", "audio-mp3"]
    assert out[1].streams == [AUDIO]  # never mistaken for an audio stream


def test_unlabeled_progressive_is_offered_when_only_it_has_sound():
    out = options([unlabeled("1"), unlabeled("2"), video("v", 720)])
    assert [(o.public.format_id, o.public.resolution) for o in out] == [
        ("v", "720p"), ("1", "original"), ("audio-m4a", "audio"), ("audio-mp3", "audio"),
    ]  # fmt: skip
    assert out[1].public.has_audio


def test_unlabeled_progressive_alone():
    assert [f.resolution for f in videos([unlabeled("1"), unlabeled("2")])] == ["original"]


def test_silent_unlabeled_adds_nothing():
    silent = {**unlabeled("1"), "acodec": "none"}
    assert [o.public.format_id for o in options([silent, video("v", 720)])] == ["v"]
