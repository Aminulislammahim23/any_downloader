"""The public API contract. Exported to backend/openapi.json."""

from typing import Literal

from pydantic import BaseModel, Field


class InfoRequest(BaseModel):
    url: str = Field(max_length=2048, examples=["https://www.youtube.com/watch?v=aqz-KE-bpKQ"])


class FormatInfo(BaseModel):
    format_id: str = Field(description="Pass to /api/download. Opaque.")
    ext: str = Field(description="Container of the file the user receives.")
    resolution: str = Field(description='"1080p"; "original" if unknown; "audio" if audio-only.')
    fps: float | None = None
    filesize: int | None = Field(None, description="Exact bytes, when known.")
    filesize_approx: int | None = Field(None, description="Estimated bytes.")
    vcodec: str | None = None
    acodec: str | None = Field(None, description="For merged formats: the audio merged in.")
    has_audio: bool = Field(description="The source stream itself carries audio.")
    needs_merge: bool = Field(
        description="Video-only source; audio is merged in while downloading. "
        "The delivered file has audio when has_audio OR needs_merge."
    )
    direct_url: str | None = Field(
        None, description="CDN URL of a progressive file. Short-lived and often IP-bound."
    )


class InfoResponse(BaseModel):
    title: str
    thumbnail: str | None = None
    duration: float | None = Field(None, description="Seconds.")
    uploader: str | None = None
    source: Literal["youtube", "instagram"]
    formats: list[FormatInfo] = Field(
        description="Highest resolution first, audio-only options last."
    )


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    yt_dlp_version: str
    ffmpeg: bool
    js_runtime: bool = Field(description="Deno is available (YouTube needs it).")


class ErrorBody(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorBody
