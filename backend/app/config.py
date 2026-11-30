"""All runtime configuration, read once from the environment (see /.env.example)."""

import os
from dataclasses import dataclass, field

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/142.0.0.0 Safari/537.36"
)


def _int(name: str, default: int) -> int:
    # `or` so that an empty value in .env means "use the default".
    return int(os.environ.get(name) or default)


def _bool(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


def _origins() -> list[str]:
    raw = os.environ.get("CORS_ORIGINS") or "http://localhost:3000"
    return [o.strip().rstrip("/") for o in raw.split(",") if o.strip()]


@dataclass(frozen=True)
class Settings:
    cors_origins: list[str] = field(default_factory=_origins)
    user_agent: str = field(
        default_factory=lambda: os.environ.get("USER_AGENT") or DEFAULT_USER_AGENT
    )
    ig_cookies_file: str | None = field(
        default_factory=lambda: os.environ.get("IG_COOKIES_FILE") or None
    )
    trust_proxy_headers: bool = field(default_factory=lambda: _bool("TRUST_PROXY_HEADERS"))

    info_rate_per_minute: int = field(default_factory=lambda: _int("INFO_RATE_PER_MINUTE", 10))
    download_rate_per_minute: int = field(
        default_factory=lambda: _int("DOWNLOAD_RATE_PER_MINUTE", 20)
    )
    max_downloads_per_ip: int = field(default_factory=lambda: _int("MAX_DOWNLOADS_PER_IP", 3))
    max_downloads_total: int = field(default_factory=lambda: _int("MAX_DOWNLOADS_TOTAL", 20))
    max_extractions: int = field(default_factory=lambda: _int("MAX_EXTRACTIONS", 4))

    extract_timeout: int = field(default_factory=lambda: _int("EXTRACT_TIMEOUT_SECONDS", 20))
    stall_timeout: int = field(default_factory=lambda: _int("STALL_TIMEOUT_SECONDS", 60))
    info_cache_seconds: int = field(default_factory=lambda: _int("INFO_CACHE_SECONDS", 300))
    max_duration: int = field(default_factory=lambda: _int("MAX_DURATION_SECONDS", 3 * 3600))
    max_filesize: int = field(
        default_factory=lambda: _int("MAX_FILESIZE_MB", 4096) * 1024 * 1024
    )


settings = Settings()
