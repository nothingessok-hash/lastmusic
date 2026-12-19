"""Importer for direct file links on any public web host.

It recognises media from the file bytes, works with unusual or missing file
extensions, follows validated redirects, reads basic metadata, and finds plain
media files linked from ordinary web pages.
"""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Callable
from urllib.parse import SplitResult, unquote, urlsplit, urlunsplit

import httpx

from app.errors import ImportFailure
from app.services.importer.base import (
    BaseImporter,
    ImportedMedia,
    MediaProbe,
    ProgressCallback,
    emit_progress,
)
from app.services.importer.formats import (
    PAGE_CONTENT_TYPES,
    FormatInfo,
    extract_page_media,
    identify_header,
    read_partial_tags,
)
from app.services.importer.network import SafeHttpClient
from app.services.metadata import SUPPORTED_FORMATS_TEXT, clean_text
from app.services.storage import AudioStorage

CHUNK_SIZE = 64 * 1024
PROBE_BYTES = 64 * 1024
DISCOVERY_BYTES = 300 * 1024
OCTET_TYPES = {
    "application/octet-stream",
    "binary/octet-stream",
    "application/download",
    "application/ogg",
    "application/x-ogg",
}
MANIFEST_TYPES = {
    "application/vnd.apple.mpegurl",
    "application/x-mpegurl",
    "application/dash+xml",
    "audio/mpegurl",
    "audio/x-mpegurl",
}
TEXT_TYPES = {
    "application/json",
    "application/xml",
    "application/xhtml+xml",
    "text/html",
    "text/plain",
    "text/xml",
}
DISCOVERY_HEADERS = {
    "Accept": "audio/*,video/*,application/ogg;q=0.9,application/octet-stream;q=0.5,*/*;q=0.1"
}


def normalize_direct_url(url: str) -> str:
    """Stable form of a direct URL for duplicate checks: no fragment, lower-case scheme/host."""
    parsed = urlsplit(url)
    netloc = parsed.netloc.lower()
    return urlunsplit((parsed.scheme.lower(), netloc, parsed.path or "/", parsed.query, ""))


def classify_media_header(header: bytes, content_type: str) -> str | None:
    """Return 'audio' (store directly) or 'transcode' (extract/convert to MP3), or None."""
    info = identify_header(header, content_type)
    if info is None:
        return None
    if info.handling == "store":
        return "audio"
    if info.handling == "convert":
        return "transcode"
    return None


def _clean_filename(value: str) -> str | None:
    name = unquote(value).replace("\\", "/").rsplit("/", 1)[-1].strip().strip('"')
    name = name.replace("\x00", "")
    return name[:255] or None


def _filename_hint(response: httpx.Response, source_url: str) -> str | None:
    disposition = response.headers.get("content-disposition")
    if disposition:
        match = re.search(r"filename\*\s*=\s*UTF-8''([^;]+)", disposition, re.IGNORECASE)
        if match:
            name = _clean_filename(match.group(1))
            if name:
                return name
        match = re.search(r'filename\s*=\s*"([^"]+)"', disposition, re.IGNORECASE)
        if match:
            name = _clean_filename(match.group(1))
            if name:
                return name
        match = re.search(r"filename\s*=\s*([^;]+)", disposition, re.IGNORECASE)
        if match:
            name = _clean_filename(match.group(1))
            if name:
                return name
    try:
        final_url = str(response.url)
    except Exception:
        final_url = source_url
    path_name = unquote(urlsplit(final_url).path.rstrip("/").rsplit("/", 1)[-1])
    return _clean_filename(path_name) if path_name else None


def _megabytes(byte_count: int) -> str:
    return f"{byte_count / (1024 * 1024):.1f} MB"


def _unsupported_message(info: FormatInfo, content_type: str) -> str:
    reported = content_type or "an unknown content type"
    if info.key == "html":
        if content_type in PAGE_CONTENT_TYPES or content_type.startswith("text/"):
            return (
                "This link points to a web page, not a direct audio or video file. "
                "No playable audio or video file was found on the page. "
                f"For direct links, use a URL that returns {SUPPORTED_FORMATS_TEXT} audio "
                "or a video file such as MP4 or WebM."
            )
        return (
            "The link did not return a supported audio or video file. "
            f"The server reported '{reported}', but the content is a web page (HTML) "
            "with no playable audio or video file."
        )
    if info.code == "streaming_not_supported":
        return info.note or (
            "This link points to a streaming playlist, not a complete audio or video file."
        )
    if info.kind == "unsupported" and info.note:
        return f"This link returned {reported}: {info.label}. {info.note}"
    return f"This link returned {reported}, which is not a supported audio or video file."


def _unknown_message(content_type: str) -> str:
    if content_type.startswith(("audio/", "video/")) or content_type in OCTET_TYPES:
        return (
            "The link did not return a supported audio or video file. "
            f"The server reported '{content_type or 'no content type'}', but the file "
            "content was not recognised as audio or video."
        )
    return (
        f"This link returned '{content_type or 'an unknown content type'}', which is not a "
        f"supported audio or video file. Direct links must return {SUPPORTED_FORMATS_TEXT} "
        "audio or a video file such as MP4 or WebM."
    )


def _apply_page_title(result: ImportedMedia | MediaProbe, page_title: str | None) -> None:
    if not page_title:
        return
    stem = None
    if result.filename_hint:
        stem = Path(result.filename_hint).stem
    if isinstance(result, MediaProbe):
        if not result.title or (stem and result.title == stem):
            result.title = page_title
    else:
        if not result.fallback_title or (stem and result.fallback_title == stem):
            result.fallback_title = page_title


class DirectAudioImporter(BaseImporter):
    name = "direct"
    display_name = "direct media link"

    def __init__(self, http: SafeHttpClient, storage: AudioStorage, max_bytes: int):
        self.http = http
        self.storage = storage
        self.max_bytes = max_bytes

    def can_handle(self, parsed: SplitResult, url: str) -> bool:
        # This is the fallback importer. Known providers are checked first.
        return parsed.scheme.lower() in {"http", "https"} and bool(parsed.hostname)

    def inspect_media(
        self,
        url: str,
        parsed: SplitResult,
        report: ProgressCallback | None = None,
    ) -> MediaProbe:
        result = self._process(url, report=report, inspect_only=True)
        assert isinstance(result, MediaProbe)
        return result

    def import_media(
        self,
        url: str,
        parsed: SplitResult,
        report: ProgressCallback | None = None,
        known_external: Callable[[str], bool] | None = None,
    ) -> ImportedMedia:
        result = self._process(url, report=report, inspect_only=False)
        assert isinstance(result, ImportedMedia)
        return result

    # --- Shared recognition and download --------------------------------
    def _process(
        self,
        url: str,
        *,
        report: ProgressCallback | None,
        inspect_only: bool,
        depth: int = 0,
    ) -> ImportedMedia | MediaProbe:
        source_url = normalize_direct_url(url)
        limit_mb = self.max_bytes // (1024 * 1024)
        temp_path: Path | None = None
        try:
            with self.http.stream(url, headers=DISCOVERY_HEADERS) as response:
                status = response.status_code
                if status in (401, 403):
                    raise ImportFailure(
                        f"The server refused access to this link (HTTP {status}). "
                        "The importer does not bypass access controls.",
                        status_code=422,
                        code="access_denied",
                    )
                if status == 404:
                    raise ImportFailure(
                        "The server returned 404: the media file was not found.",
                        status_code=422,
                        code="not_found",
                    )
                if status == 429:
                    raise ImportFailure(
                        "The server is rate-limiting requests. Try again later.",
                        status_code=429,
                        code="rate_limited",
                    )
                if not 200 <= status < 300:
                    raise ImportFailure(
                        f"The server returned HTTP {status} for this link.",
                        status_code=422,
                        code="source_error",
                    )

                content_type = (
                    response.headers.get("content-type", "").split(";")[0].strip().lower()
                )
                filename = _filename_hint(response, source_url)
                try:
                    final_url = str(response.url)
                except Exception:
                    final_url = url
                redirected = normalize_direct_url(final_url) != source_url

                emit_progress(
                    report,
                    "metadata",
                    f"Inspecting the file type ({content_type or 'unknown content type'}) "
                    "and file name.",
                )

                declared_length_raw = response.headers.get("content-length")
                declared_length: int | None = None
                if declared_length_raw:
                    try:
                        declared_length = int(declared_length_raw)
                    except ValueError:
                        declared_length = None

                if declared_length is not None and declared_length > self.max_bytes:
                    message = f"The media file is larger than the {limit_mb} MB import limit."
                    if inspect_only:
                        return MediaProbe(
                            provider=self.name,
                            source_url=source_url,
                            final_url=final_url,
                            redirected=redirected,
                            filename_hint=filename,
                            content_type=content_type or None,
                            format_label="File too large",
                            kind="unsupported",
                            handling="unsupported",
                            size_bytes=declared_length,
                            reason=message,
                            code="file_too_large",
                        )
                    raise ImportFailure(message, status_code=413, code="file_too_large")

                if not inspect_only:
                    emit_progress(
                        report,
                        "permissions",
                        f"The server allows direct access to this file (HTTP {status}). "
                        "Only a normal file download is used; no access controls are bypassed.",
                    )
                    emit_progress(
                        report,
                        "downloading",
                        "Downloading authorized media...",
                        0 if declared_length else None,
                    )

                iterator = response.iter_bytes(CHUNK_SIZE)
                initial = bytearray()
                exhausted = False
                while len(initial) < 64:
                    try:
                        chunk = next(iterator)
                    except StopIteration:
                        exhausted = True
                        break
                    if chunk:
                        initial.extend(chunk)
                        if len(initial) >= PROBE_BYTES:
                            break

                if not initial and exhausted:
                    message = "The link returned an empty file."
                    if inspect_only:
                        return MediaProbe(
                            provider=self.name,
                            source_url=source_url,
                            final_url=final_url,
                            redirected=redirected,
                            filename_hint=filename,
                            content_type=content_type or None,
                            format_label="Empty file",
                            kind="unsupported",
                            handling="unsupported",
                            size_bytes=0,
                            reason=message,
                            code="empty_file",
                        )
                    raise ImportFailure(message, status_code=422, code="empty_file")

                header = bytes(initial[:PROBE_BYTES])
                info = identify_header(header, content_type, filename)

                if info is None:
                    message = _unknown_message(content_type)
                    code = "not_audio"
                    if inspect_only:
                        return MediaProbe(
                            provider=self.name,
                            source_url=source_url,
                            final_url=final_url,
                            redirected=redirected,
                            filename_hint=filename,
                            content_type=content_type or None,
                            format_label="Unknown file type",
                            kind="unsupported",
                            handling="unsupported",
                            size_bytes=declared_length,
                            reason=message,
                            code=code,
                        )
                    raise ImportFailure(message, status_code=422, code=code)

                if info.handling == "discover":
                    page_bytes = bytearray(initial)
                    while len(page_bytes) < DISCOVERY_BYTES and not exhausted:
                        try:
                            chunk = next(iterator)
                        except StopIteration:
                            exhausted = True
                            break
                        if chunk:
                            page_bytes.extend(chunk[: DISCOVERY_BYTES - len(page_bytes)])
                    page = None
                    if depth == 0:
                        html_text = bytes(page_bytes).decode("utf-8", errors="ignore")
                        page = extract_page_media(html_text, final_url)
                    if page is not None:
                        result = self._process(
                            page.url,
                            report=report,
                            inspect_only=inspect_only,
                            depth=depth + 1,
                        )
                        _apply_page_title(result, page.title)
                        return result
                    message = _unsupported_message(info, content_type)
                    if inspect_only:
                        return MediaProbe(
                            provider=self.name,
                            source_url=source_url,
                            final_url=final_url,
                            redirected=redirected,
                            filename_hint=filename,
                            content_type=content_type or None,
                            media_format=info.key,
                            format_label=info.label,
                            kind=info.kind,
                            handling="unsupported",
                            size_bytes=declared_length,
                            reason=message,
                            code=info.code,
                        )
                    raise ImportFailure(message, status_code=422, code=info.code)

                if info.handling == "unsupported":
                    message = _unsupported_message(info, content_type)
                    if inspect_only:
                        return MediaProbe(
                            provider=self.name,
                            source_url=source_url,
                            final_url=final_url,
                            redirected=redirected,
                            filename_hint=filename,
                            content_type=content_type or None,
                            media_format=info.key,
                            format_label=info.label,
                            kind=info.kind,
                            handling="unsupported",
                            size_bytes=declared_length,
                            reason=message,
                            code=info.code,
                        )
                    raise ImportFailure(message, status_code=422, code=info.code)

                # Supported audio or convertible media.
                tag_title, tag_artist, tag_album = read_partial_tags(header, info.key)
                fallback_title = clean_text(tag_title)
                if not fallback_title and filename:
                    fallback_title = clean_text(Path(filename).stem)

                if inspect_only:
                    return MediaProbe(
                        provider=self.name,
                        source_url=source_url,
                        final_url=final_url,
                        redirected=redirected,
                        filename_hint=filename,
                        content_type=content_type or None,
                        media_format=info.key,
                        format_label=info.label,
                        kind=info.kind,
                        handling=info.handling,
                        size_bytes=declared_length,
                        title=fallback_title,
                        artist=clean_text(tag_artist),
                        album=clean_text(tag_album),
                    )

                temp_path = self.storage.new_temp_path()
                last_percent = 0
                last_report_time = time.monotonic()

                def report_progress(total_now: int) -> None:
                    nonlocal last_percent, last_report_time
                    if declared_length and declared_length > 0:
                        percent = min(99, int(total_now * 100 / declared_length))
                        if percent >= last_percent + 2:
                            last_percent = percent
                            last_report_time = time.monotonic()
                            emit_progress(
                                report,
                                "downloading",
                                f"Downloading authorized media... {percent}% "
                                f"({_megabytes(total_now)} of {_megabytes(declared_length)})",
                                percent,
                            )
                    else:
                        now = time.monotonic()
                        if now - last_report_time >= 0.4:
                            last_report_time = now
                            emit_progress(
                                report,
                                "downloading",
                                f"Downloading authorized media... {_megabytes(total_now)}",
                                None,
                            )

                with open(temp_path, "wb") as output:
                    total = len(initial)
                    if total > self.max_bytes:
                        raise ImportFailure(
                            f"The media file is larger than the {limit_mb} MB import limit.",
                            status_code=413,
                            code="file_too_large",
                        )
                    output.write(initial)
                    report_progress(total)
                    while not exhausted:
                        try:
                            chunk = next(iterator)
                        except StopIteration:
                            break
                        if not chunk:
                            continue
                        total += len(chunk)
                        if total > self.max_bytes:
                            raise ImportFailure(
                                f"The media file is larger than the {limit_mb} MB import limit.",
                                status_code=413,
                                code="file_too_large",
                            )
                        output.write(chunk)
                        report_progress(total)

                emit_progress(report, "downloading", "Download complete.", 100)

                return ImportedMedia(
                    kind="audio",
                    provider=self.name,
                    source_url=source_url,
                    temp_path=temp_path,
                    filename_hint=filename,
                    fallback_title=fallback_title,
                    fallback_artist=clean_text(tag_artist),
                    fallback_album=clean_text(tag_album),
                    process_to_mp3=info.handling == "convert",
                )
        except Exception:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
            raise
