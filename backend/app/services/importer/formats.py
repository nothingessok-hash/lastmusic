"""Format recognition and web page media discovery for the universal importer.

The importer reads the first bytes of a download and identifies the real file
type, not just the URL extension or the Content-Type header. It also looks for
plain media file URLs on ordinary web pages (for example og:audio tags or
<audio src> elements). It never bypasses DRM or access controls.
"""

from __future__ import annotations

import html as html_lib
import re
from dataclasses import dataclass
from io import BytesIO
from urllib.parse import urljoin, urlsplit

from app.services.metadata import (
    clean_text,
    looks_like_adts_aac_header,
    looks_like_mp3_header,
)

MANIFEST_CONTENT_TYPES = {
    "application/vnd.apple.mpegurl",
    "application/x-mpegurl",
    "application/dash+xml",
    "audio/mpegurl",
    "audio/x-mpegurl",
}
PAGE_CONTENT_TYPES = {"text/html", "application/xhtml+xml"}
TEXT_CONTENT_TYPES = {
    "application/json",
    "application/xml",
    "application/rss+xml",
    "application/atom+xml",
    "application/javascript",
    "text/plain",
    "text/xml",
    "text/csv",
    "text/css",
    "text/javascript",
}


@dataclass(frozen=True)
class FormatInfo:
    key: str
    label: str
    kind: str  # audio | video | page | unsupported
    handling: str  # store | convert | discover | unsupported
    code: str = "not_audio"
    note: str | None = None


def _suffix(filename_hint: str | None) -> str:
    if not filename_hint:
        return ""
    name = filename_hint.replace("\\", "/").rsplit("/", 1)[-1].lower()
    if "." not in name:
        return ""
    return name.rsplit(".", 1)[-1]


def looks_like_html(header: bytes) -> bool:
    sample = header[:4096]
    stripped = sample.lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    if stripped.startswith((b"<!doctype html", b"<html", b"<head", b"<body")):
        return True
    if b"<html" in stripped[:2048] or b"<!doctype html" in stripped[:2048]:
        return True
    if stripped.startswith(b"<!--") and b"<" in stripped[:512]:
        return True
    return False


def _streaming_info() -> FormatInfo:
    return FormatInfo(
        key="streaming",
        label="Streaming playlist (HLS/DASH)",
        kind="unsupported",
        handling="unsupported",
        code="streaming_not_supported",
        note=(
            "This link points to a streaming playlist (HLS/DASH), not a complete media file. "
            "The importer only downloads complete audio or video files."
        ),
    )


def _page_info() -> FormatInfo:
    return FormatInfo(
        key="html",
        label="Web page",
        kind="page",
        handling="discover",
        code="not_audio",
        note="No playable audio or video file was found on the web page.",
    )


def _image_info(key: str, label: str) -> FormatInfo:
    return FormatInfo(
        key=key,
        label=label,
        kind="unsupported",
        handling="unsupported",
        note="Images are not audio or video files and cannot be added to the music library.",
    )


def identify_header(
    header: bytes, content_type: str, filename_hint: str | None = None
) -> FormatInfo | None:
    """Identify a media file from its first bytes, content type and file name."""
    ct = (content_type or "").split(";")[0].strip().lower()
    ext = _suffix(filename_hint)

    if ct in MANIFEST_CONTENT_TYPES:
        return _streaming_info()

    # Audio files the library stores unchanged.
    if looks_like_mp3_header(header):
        return FormatInfo("mp3", "MP3 audio", "audio", "store")
    if header.startswith(b"fLaC"):
        return FormatInfo("flac", "FLAC audio", "audio", "store")
    if header.startswith(b"OggS"):
        if ct.startswith("video/") or ext == "ogv":
            return FormatInfo("ogv", "Ogg video", "video", "convert")
        return FormatInfo("ogg", "OGG audio", "audio", "store")

    # Other common containers that FFmpeg can extract and convert to MP3.
    if len(header) >= 12 and header[:4] == b"RIFF":
        form = header[8:12]
        if form == b"WAVE":
            return FormatInfo("wav", "WAV audio", "audio", "store")
        if form == b"AVI ":
            return FormatInfo("avi", "AVI video", "video", "convert")
        if form == b"WEBP":
            return _image_info("webp", "WebP image")
    if looks_like_adts_aac_header(header):
        return FormatInfo("aac", "AAC audio", "audio", "convert")
    if len(header) >= 12 and header[4:8] == b"ftyp":
        brand = header[8:12].lower()
        if (
            brand in {b"m4a ", b"m4b ", b"m4p "}
            or ext in {"m4a", "m4b"}
            or ct in {"audio/mp4", "audio/x-m4a"}
        ):
            return FormatInfo("m4a", "M4A audio", "audio", "convert")
        return FormatInfo("mp4", "MP4/MOV video", "video", "convert")
    if header.startswith(b"\x1a\x45\xdf\xa3"):
        return FormatInfo("webm", "WebM/Matroska video", "video", "convert")
    if header.startswith(b"FLV"):
        return FormatInfo("flv", "FLV video", "video", "convert")
    if len(header) >= 12 and header[:4] == b"FORM" and header[8:12] in {b"AIFF", b"AIFC"}:
        return FormatInfo("aiff", "AIFF audio", "audio", "convert")
    if header.startswith(b"\x30\x26\xb2\x75\x8e\x66\xcf\x11"):
        if ext == "wma" or ct.startswith("audio/"):
            return FormatInfo("wma", "WMA audio", "audio", "convert")
        return FormatInfo("wmv", "WMV/ASF video", "video", "convert")
    if header.startswith(b"caff"):
        return FormatInfo("caf", "CAF audio", "audio", "convert")
    if header.startswith(b"#!AMR"):
        return FormatInfo("amr", "AMR audio", "audio", "convert")
    if len(header) >= 189 and header[0] == 0x47 and header[188] == 0x47:
        return FormatInfo("mpegts", "MPEG-TS video", "video", "convert")

    # Recognisable formats that cannot become music library tracks.
    if header[:4] == b"MThd" or ct in {"audio/midi", "audio/x-midi"}:
        return FormatInfo(
            "midi",
            "MIDI file",
            "unsupported",
            "unsupported",
            note=(
                "MIDI files contain instrument instructions, not recorded audio, "
                "so they cannot be converted to MP3."
            ),
        )
    if header.startswith(b"\x89PNG\r\n\x1a\n") or ct == "image/png":
        return _image_info("png", "PNG image")
    if header.startswith(b"\xff\xd8\xff") or ct in {"image/jpeg", "image/jpg"}:
        return _image_info("jpg", "JPEG image")
    if header.startswith((b"GIF87a", b"GIF89a")) or ct == "image/gif":
        return _image_info("gif", "GIF image")
    if (ct.startswith("image/") and header[:2] == b"BM") or ext == "bmp" and header[:2] == b"BM":
        return _image_info("bmp", "BMP image")
    if ct == "image/svg+xml" or header.lstrip()[:4].lower() == b"<svg":
        return _image_info("svg", "SVG image")
    if ct.startswith("image/"):
        subtype = ct.split("/", 1)[1].split("+", 1)[0] or "image"
        return _image_info(subtype, f"{subtype.upper()} image")
    if header.startswith(b"%PDF") or ct == "application/pdf":
        return FormatInfo(
            "pdf",
            "PDF document",
            "unsupported",
            "unsupported",
            note="PDF documents are not audio or video files and cannot be imported.",
        )
    if header.startswith((b"PK\x03\x04", b"PK\x05\x06")) or ct in {
        "application/zip",
        "application/x-zip-compressed",
    }:
        return FormatInfo(
            "zip",
            "ZIP archive",
            "unsupported",
            "unsupported",
            note="Extract archives first. This link returns a ZIP file, not an audio or video file.",
        )
    if header.startswith(b"Rar!"):
        return FormatInfo(
            "rar",
            "RAR archive",
            "unsupported",
            "unsupported",
            note="Extract archives first. This link returns a RAR file, not an audio or video file.",
        )
    if header.startswith(b"7z\xbc\xaf\x27\x1c"):
        return FormatInfo(
            "7z",
            "7-Zip archive",
            "unsupported",
            "unsupported",
            note="Extract archives first. This link returns a 7-Zip file, not an audio or video file.",
        )
    if header.startswith(b"\x1f\x8b"):
        return FormatInfo(
            "gzip",
            "Gzip archive",
            "unsupported",
            "unsupported",
            note="Extract compressed files first. This link returns a Gzip file, not an audio or video file.",
        )
    if len(header) >= 262 and header[257:262] == b"ustar":
        return FormatInfo(
            "tar",
            "TAR archive",
            "unsupported",
            "unsupported",
            note="Extract archives first. This link returns a TAR file, not an audio or video file.",
        )

    stripped = header.lstrip(b"\xef\xbb\xbf \t\r\n")
    if stripped.startswith(b"#EXTM3U") or b"<mpd" in header[:4096].lower():
        return _streaming_info()
    if ct in PAGE_CONTENT_TYPES or looks_like_html(header):
        return _page_info()
    if ct in TEXT_CONTENT_TYPES or ct.startswith("text/"):
        return FormatInfo(
            "text",
            "Text or data file",
            "unsupported",
            "unsupported",
            note="This link points to a text or data file, not an audio or video file.",
        )
    return None


def read_partial_tags(
    data: bytes, media_format: str | None
) -> tuple[str | None, str | None, str | None]:
    """Read ID3v2 title/artist/album from the first downloaded bytes, if present."""
    if media_format != "mp3" or len(data) < 10:
        return None, None, None
    try:
        from mutagen.id3 import ID3

        tags = ID3(BytesIO(data[:64 * 1024]))
    except Exception:
        return None, None, None

    def first_text(frame_id: str) -> str | None:
        try:
            frames = tags.getall(frame_id)
        except Exception:
            return None
        for frame in frames:
            value = clean_text(getattr(frame, "text", None))
            if value:
                return value
        return None

    return first_text("TIT2"), first_text("TPE1"), first_text("TALB")


@dataclass
class PageMedia:
    url: str
    title: str | None = None


MEDIA_META_KEYS = {
    "og:audio",
    "og:audio:url",
    "og:audio:secure_url",
    "og:video",
    "og:video:url",
    "og:video:secure_url",
    "twitter:player:stream",
}
_TAG_PATTERN = re.compile(r"<([a-zA-Z][\w:-]*)\b([^>]*)>", re.DOTALL)
_ATTR_PATTERN = re.compile(
    r"""([a-zA-Z_:][-a-zA-Z0-9_:.]*)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+))"""
)
_TITLE_PATTERN = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_CONTENT_URL_PATTERN = re.compile(r'"contentUrl"\s*:\s*"([^"]+)"', re.IGNORECASE)
_MAX_PAGE_SCAN = 300_000


def _parse_attrs(raw: str) -> dict[str, str]:
    attrs: dict[str, str] = {}
    for match in _ATTR_PATTERN.finditer(raw):
        name = match.group(1).lower()
        value = match.group(2)
        if value is None:
            value = match.group(3) if match.group(3) is not None else match.group(4)
        attrs.setdefault(name, html_lib.unescape((value or "").strip()))
    return attrs


def _resolve_media_url(base_url: str, raw: str) -> str | None:
    candidate = raw.strip()
    if not candidate or len(candidate) > 2048:
        return None
    try:
        joined = urljoin(base_url, candidate)
        parsed = urlsplit(joined)
    except ValueError:
        return None
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        return None
    return joined


def extract_page_media(html_text: str, base_url: str) -> PageMedia | None:
    """Find a plain media file URL on an HTML page. Returns None when none exists."""
    text = html_text[:_MAX_PAGE_SCAN]
    title = None
    title_match = _TITLE_PATTERN.search(text)
    if title_match:
        title = clean_text(html_lib.unescape(title_match.group(1)))

    audio_meta: list[str] = []
    audio_tags: list[str] = []
    video_meta: list[str] = []
    video_tags: list[str] = []
    other_candidates: list[str] = []

    for tag_match in _TAG_PATTERN.finditer(text):
        tag = tag_match.group(1).lower()
        attrs = _parse_attrs(tag_match.group(2))
        if tag == "meta":
            key = (
                attrs.get("property")
                or attrs.get("name")
                or attrs.get("itemprop")
                or ""
            ).lower()
            content = attrs.get("content", "")
            if key in {"og:title", "twitter:title"} and content:
                title = clean_text(content) or title
            elif key in MEDIA_META_KEYS and content:
                if "audio" in key or key.startswith("twitter:player"):
                    audio_meta.append(content)
                else:
                    video_meta.append(content)
        elif tag == "audio":
            src = attrs.get("src")
            if src:
                audio_tags.append(src)
        elif tag == "video":
            src = attrs.get("src")
            if src:
                video_tags.append(src)
        elif tag == "source":
            src = attrs.get("src")
            if src:
                other_candidates.append(src)
        elif tag == "link":
            rel = attrs.get("rel", "").lower()
            href = attrs.get("href")
            if href and "enclosure" in rel:
                other_candidates.append(href)

    for match in _CONTENT_URL_PATTERN.finditer(text):
        other_candidates.append(match.group(1).replace("\\/", "/"))

    ordered = (
        audio_meta
        + audio_tags
        + video_meta
        + video_tags
        + other_candidates
    )
    seen: set[str] = set()
    for candidate in ordered:
        resolved = _resolve_media_url(base_url, candidate)
        if resolved and resolved not in seen:
            seen.add(resolved)
            return PageMedia(url=resolved, title=title)
    return None
