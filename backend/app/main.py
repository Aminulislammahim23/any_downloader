import logging
import shutil
from contextlib import asynccontextmanager
from importlib.metadata import version

from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response

from .config import settings
from .download import DownloadResponse, error_response
from .errors import AppError
from .extract import get_info, worker_env
from .formats import build_options
from .limits import client_key, download_bucket, download_slots, info_bucket
from .media import make_client
from .schemas import ErrorResponse, HealthResponse, InfoRequest, InfoResponse
from .urls import parse_video_url

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)  # would log signed media URLs
log = logging.getLogger("app")


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with make_client() as client:
        app.state.http = client
        yield


app = FastAPI(title="Any Downloader API", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


def error_json(exc: AppError) -> JSONResponse:
    return JSONResponse({"error": {"code": exc.code, "message": exc.message}}, exc.status)


@app.exception_handler(AppError)
async def _app_error(_: Request, exc: AppError) -> JSONResponse:
    return error_json(exc)


@app.exception_handler(RequestValidationError)
async def _bad_request(_: Request, __: RequestValidationError) -> JSONResponse:
    return error_json(AppError("unsupported_url"))


@app.exception_handler(Exception)
async def _unexpected(_: Request, exc: Exception) -> JSONResponse:
    log.error("unhandled error", exc_info=exc)
    return error_json(AppError("internal"))


def _errors(*codes: int) -> dict:
    return {code: {"model": ErrorResponse} for code in codes}


@app.get("/api/health")
async def health() -> HealthResponse:
    ffmpeg = shutil.which("ffmpeg") is not None
    deno = shutil.which("deno", path=worker_env()["PATH"]) is not None
    return HealthResponse(
        status="ok" if ffmpeg and deno else "degraded",
        yt_dlp_version=version("yt-dlp"),
        ffmpeg=ffmpeg,
        js_runtime=deno,
    )


@app.post("/api/info", responses=_errors(400, 403, 404, 413, 429, 500, 502, 503, 504))
async def info(body: InfoRequest, request: Request) -> InfoResponse:
    info_bucket.check(client_key(request))
    ref = parse_video_url(body.url)
    data = await get_info(ref, request.app.state.http)
    options = build_options(data, settings.max_filesize)
    if not options:
        raise AppError("too_large" if data.get("formats") else "no_video")
    return InfoResponse(
        title=data.get("title") or "Untitled",
        thumbnail=data.get("thumbnail"),
        duration=data.get("duration"),
        uploader=data.get("uploader") or data.get("channel"),
        source=ref.source,
        formats=[o.public for o in options],
    )


@app.get(
    "/api/download",
    response_class=Response,
    responses={
        200: {"description": "The file, as an attachment.", "content": {"video/mp4": {}}},
        206: {"description": "Part of the file (progressive formats only)."},
        **_errors(400, 403, 404, 413, 429, 500, 502, 503, 504),
    },
    description="Errors are JSON, or a small HTML page when the client accepts text/html. "
    "If the source breaks mid-transfer the connection is cut without a clean end.",
)
async def download(
    request: Request,
    url: str = Query(max_length=2048),
    format_id: str = Query(max_length=64, pattern=r"^[\w.+-]+$"),
) -> Response:
    try:
        key = client_key(request)
        download_bucket.check(key)
        ref = parse_video_url(url)
    except AppError as exc:
        return error_response(exc, request.headers.get("accept", ""))
    return DownloadResponse(ref, format_id, request.app.state.http, download_slots, key)
