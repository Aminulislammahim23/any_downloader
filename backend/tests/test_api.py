import asyncio
import dataclasses
import json
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import extract, main
from app.errors import AppError

from .conftest import AUDIO, video

URL = "https://youtu.be/aqz-KE-bpKQ"
INFO = {"title": "T", "duration": 10, "uploader": "U", "formats": [video("137", 1080), AUDIO]}


@pytest.fixture
def client():
    with TestClient(main.app, raise_server_exceptions=False) as c:
        yield c


def worker_returns(monkeypatch, result):
    async def fake(ref):
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(extract, "_run_worker", fake)


def test_info(client, monkeypatch):
    worker_returns(monkeypatch, INFO)
    body = client.post("/api/info", json={"url": URL}).json()
    assert body["source"] == "youtube"
    assert [f["format_id"] for f in body["formats"]] == ["137", "audio-m4a", "audio-mp3"]


@pytest.mark.parametrize("payload", [{}, {"url": 5}, {"url": "http://127.0.0.1/"}])
def test_bad_input_is_400(client, payload):
    r = client.post("/api/info", json=payload)
    assert r.status_code == 400
    assert r.json()["error"]["message"] == "That link isn't supported."


@pytest.mark.parametrize(
    "info, status",
    [
        ({**INFO, "duration": 10**6}, 413),
        ({**INFO, "live_status": "is_live"}, 400),
        ({**INFO, "formats": []}, 400),
        (AppError("not_found"), 404),
    ],
)
def test_info_guards(client, monkeypatch, info, status):
    worker_returns(monkeypatch, info)
    assert client.post("/api/info", json={"url": URL}).status_code == status


def test_unexpected_errors_do_not_leak(client, monkeypatch):
    worker_returns(monkeypatch, RuntimeError("secret internals"))
    r = client.post("/api/info", json={"url": URL})
    assert r.status_code == 500 and "secret" not in r.text


def test_info_rate_limit(client):
    codes = [client.post("/api/info", json={"url": "x"}).status_code for _ in range(11)]
    assert codes == [400] * 10 + [429]


def test_download_errors_are_json_or_html(client, monkeypatch):
    worker_returns(monkeypatch, INFO)
    q = {"url": URL, "format_id": "nope"}
    assert client.get("/api/download", params=q).json()["error"]["code"] == "format_gone"
    r = client.get("/api/download", params=q, headers={"accept": "text/html"})
    assert r.status_code == 404 and r.headers["content-type"].startswith("text/html")


def test_extraction_timeout_kills_worker(monkeypatch):
    real, spawned = asyncio.create_subprocess_exec, []

    async def hang(*_, **kw):
        spawned.append(await real(sys.executable, "-c", "import time; time.sleep(60)", **kw))
        return spawned[0]

    monkeypatch.setattr(asyncio, "create_subprocess_exec", hang)
    monkeypatch.setattr(
        extract, "settings", dataclasses.replace(extract.settings, extract_timeout=1)
    )
    began = time.monotonic()
    with pytest.raises(AppError) as exc:
        asyncio.run(extract._run_worker(main.parse_video_url(URL)))
    assert exc.value.status == 504 and time.monotonic() - began < 10
    assert spawned[0].returncode is not None


def test_health(client):
    body = client.get("/api/health").json()
    assert body["yt_dlp_version"]


def test_openapi_file_is_current():
    path = Path(__file__).parents[1] / "openapi.json"
    assert json.loads(path.read_text()) == main.app.openapi(), "run: python -m app.export_openapi"
