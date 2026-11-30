"""Real ffmpeg, fake CDN: what a user ends up with on disk."""

import asyncio
import copy
import dataclasses
import json
import re
import shutil
import subprocess
import tempfile

import httpx
import pytest
from starlette.testclient import TestClient

from app import download, enrich, extract, main, media
from app.download import DownloadResponse, parse_range
from app.limits import DownloadSlots
from app.urls import VideoRef

from .conftest import AUDIO, video

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
REF = VideoRef("youtube", "https://www.youtube.com/watch?v=aqz-KE-bpKQ")
INFO = {
    "title": "T",
    "duration": 20,
    "formats": [video("137", 1080), video("18", 360, acodec="mp4a"), AUDIO],
}


@pytest.fixture(scope="session")
def files(tmp_path_factory):
    d = tmp_path_factory.mktemp("media")
    src = ["-f", "lavfi", "-i", "testsrc=s=320x180:r=30:d=20", "-f", "lavfi", "-i", "sine=d=20"]
    codecs = ["-c:v", "mpeg4", "-b:v", "2M", "-g", "30", "-c:a", "aac"]
    dash = ["-movflags", "frag_keyframe+empty_moov+default_base_moof"]
    for name, args in {
        "137": ["-map", "0:v", *codecs, *dash],
        "140": ["-map", "1:a", *codecs, *dash],
        "18": ["-map", "0:v", "-map", "1:a", *codecs, "-movflags", "faststart"],
    }.items():
        out = d / f"{name}.mp4"
        subprocess.run(["ffmpeg", "-v", "error", *src, *args, str(out)], check=True)
    return {p.stem: p.read_bytes() for p in d.iterdir()}


class CDN:
    def __init__(self, files):
        self.files, self.break_after, self.requests = files, None, 0
        self.forbidden = 0

    def __call__(self, request):
        self.requests += 1
        if self.forbidden:
            self.forbidden -= 1
            return httpx.Response(403)
        data = self.files[request.url.path.strip("/")]
        m = re.fullmatch(r"bytes=(\d+)-(\d+)", request.headers["range"])
        start, end = int(m[1]), min(int(m[2]), len(data) - 1)
        if self.break_after is not None and start >= self.break_after:
            return httpx.Response(500)
        return httpx.Response(
            206,
            stream=httpx.ByteStream(data[start : end + 1]),
            headers={"content-range": f"bytes {start}-{end}/{len(data)}"},
        )


@pytest.fixture
def cdn(files, monkeypatch):
    cdn = CDN(files)
    monkeypatch.setattr(media, "RANGE_SIZE", 50_000)

    async def no_wait(_):
        pass

    async def worker(ref):
        return copy.deepcopy(INFO)

    monkeypatch.setattr(media.asyncio, "sleep", no_wait)
    monkeypatch.setattr(extract, "_run_worker", worker)
    return cdn


@pytest.fixture
def client(cdn):
    with TestClient(main.app) as c:
        main.app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(cdn))
        yield c


def get(client, format_id, **headers):
    return client.get("/api/download", params={"url": REF.url, "format_id": format_id}, headers=headers)


def probe(data, tmp_path):
    path = tmp_path / "out"
    path.write_bytes(data)
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
        capture_output=True, check=True,
    )  # fmt: skip
    parsed = json.loads(out.stdout)
    return sorted(s["codec_type"] for s in parsed["streams"]), float(parsed["format"]["duration"])


def test_merged_download_has_video_and_audio(client, tmp_path):
    r = get(client, "137")
    assert r.status_code == 200 and r.headers["content-type"] == "video/mp4"
    assert r.headers["content-disposition"].startswith('attachment; filename="T (1080p).mp4"')
    kinds, duration = probe(r.content, tmp_path)
    assert kinds == ["audio", "video"] and abs(duration - 20) < 0.5


def test_audio_downloads(client, files, tmp_path):
    assert get(client, "audio-m4a").content == files["140"]
    r = get(client, "audio-mp3")
    assert r.headers["content-type"] == "audio/mpeg"
    kinds, duration = probe(r.content, tmp_path)
    assert kinds == ["audio"] and abs(duration - 20) < 0.5


def test_progressive_is_byte_identical_and_resumable(client, files):
    full = get(client, "18")
    assert full.content == files["18"]
    assert full.headers["content-length"] == str(len(files["18"]))
    part = get(client, "18", **{"range": "bytes=1000-", "if-range": full.headers["etag"]})
    assert part.status_code == 206 and part.content == files["18"][1000:]
    stale = get(client, "18", **{"range": "bytes=1000-", "if-range": '"other"'})
    assert stale.status_code == 200 and stale.content == files["18"]


def test_expired_urls_are_refreshed_once(client, cdn, files):
    cdn.forbidden = 1
    assert get(client, "18").content == files["18"]
    cdn.forbidden = 99
    assert get(client, "137").status_code == 502


def test_source_redirecting_off_the_cdn_is_refused(client):
    main.app.state.http = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda r: httpx.Response(302, headers={"location": "http://169.254.169.254/"})
        )
    )
    assert get(client, "18").status_code == 502


def test_instagram_gets_sizes_and_duration(client, files, monkeypatch):
    async def probe(stream):
        return 20.0

    monkeypatch.setattr(enrich, "_probe_duration", probe)
    monkeypatch.setitem(INFO, "duration", None)
    body = client.post("/api/info", json={"url": "https://instagram.com/reel/Cabc123/"}).json()
    by_id = {f["format_id"]: f for f in body["formats"]}
    assert body["duration"] == 20
    assert by_id["18"]["filesize"] == len(files["18"])
    assert by_id["137"]["filesize_approx"] == len(files["137"]) + AUDIO["filesize"]


async def run_response(cdn, format_id, receive, send, slots=None):
    async with httpx.AsyncClient(transport=httpx.MockTransport(cdn)) as http:
        r = DownloadResponse(REF, format_id, http, slots or DownloadSlots(3, 3), "ip")
        await r({"type": "http", "headers": []}, receive, send)


async def never():
    await asyncio.Event().wait()


@pytest.mark.parametrize("format_id", ["137", "18"])
def test_broken_source_never_ends_cleanly(cdn, format_id):
    cdn.break_after = 200_000
    sent = []

    async def send(message):
        sent.append(message)

    asyncio.run(run_response(cdn, format_id, never, send))
    assert sent[0]["status"] == 200
    assert all(m.get("more_body", True) for m in sent), "truncated file was sent as complete"


@pytest.mark.parametrize("how", ["disconnect", "stall"])
def test_gone_or_stalled_client_kills_ffmpeg(cdn, monkeypatch, tmp_path, how):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(
        download, "settings", dataclasses.replace(download.settings, stall_timeout=1)
    )
    real, procs = asyncio.create_subprocess_exec, []

    async def spy(*args, **kw):
        procs.append(await real(*args, **kw))
        return procs[-1]

    monkeypatch.setattr(asyncio, "create_subprocess_exec", spy)
    slots = DownloadSlots(3, 3)

    async def scenario():
        streaming = asyncio.Event()

        async def send(message):
            if message["type"] == "http.response.body":
                assert list(tmp_path.iterdir())
                streaming.set()
                await asyncio.Event().wait()  # client reads nothing more

        async def receive():
            await (streaming.wait() if how == "disconnect" else never())
            return {"type": "http.disconnect"}

        await asyncio.wait_for(run_response(cdn, "137", receive, send, slots), 15)

    asyncio.run(scenario())
    assert len(procs) == 1 and procs[0].returncode is not None
    assert list(tmp_path.iterdir()) == []
    assert slots.active == 0


@pytest.mark.parametrize(
    "header, expected",
    [
        (None, None),
        ("bytes=0-", (0, 99)),
        ("bytes=10-19", (10, 19)),
        ("bytes=90-500", (90, 99)),
        ("bytes=-10", (90, 99)),
        ("bytes=100-", None),
        ("bytes=5-2", None),
        ("bytes=0-1,4-5", None),
        ("bytes=-", None),
        ("junk", None),
    ],
)
def test_parse_range(header, expected):
    assert parse_range(header, 100) == expected
