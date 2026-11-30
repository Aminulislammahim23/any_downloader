import re
import unicodedata
from urllib.parse import quote

MAX_CHARS = 120
MAX_BYTES = 180  # most filesystems cap names at 255 bytes; leave room for the rest

# So: emoji/symbols. Sk: includes skin tones. C*: control, format (bidi), private.
# Me: enclosing marks (keycaps). Letters and marks of every script are kept.
_DROP = {"So", "Sk", "Cc", "Cf", "Cs", "Co", "Cn", "Me"}
_RESERVED = re.compile(r"(con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?", re.IGNORECASE)


def _clean(text: str) -> str:
    text = re.sub(r"\s", " ", unicodedata.normalize("NFKC", text))
    text = re.sub(r'[/\\<>:"|?*]', " ", text)
    text = "".join(
        c
        for c in text
        if unicodedata.category(c) not in _DROP and not "︀" <= c <= "️"
    )
    return re.sub(r" +", " ", text).strip(" .")


def sanitize_filename(title: str, ext: str, suffix: str = "") -> str:
    """Build "Title (suffix).ext" that is safe on every OS and in HTTP headers."""
    stem = _clean(title)[:MAX_CHARS]
    stem = stem.encode()[:MAX_BYTES].decode(errors="ignore").strip(" .")
    if not stem or _RESERVED.fullmatch(stem):
        stem = f"video {stem}".strip()
    tail = f" ({_clean(suffix)})" if suffix else ""
    return f"{stem}{tail}.{re.sub(r'[^A-Za-z0-9]', '', ext) or 'bin'}"


def content_disposition(filename: str) -> str:
    stem, _, ext = filename.rpartition(".")
    ascii_stem = unicodedata.normalize("NFKD", stem).encode("ascii", "ignore").decode()
    ascii_stem = re.sub(r" +", " ", re.sub(r"[^\w .()\-]", "", ascii_stem)).strip()
    if not re.search(r"\w", ascii_stem):
        ascii_stem = "video"
    return f"attachment; filename=\"{ascii_stem}.{ext}\"; filename*=UTF-8''{quote(filename, safe='')}"
