"""Importer for Internet Archive media items with an explicit open license.

Uses the official Internet Archive Metadata API:
https://archive.org/metadata/{identifier}

A download is allowed only when the item states a recognised Creative Commons,
public domain, or GNU license, or explicitly says "public domain" in its rights
statement. Multi-track items require a link to a specific file. Audio files are
stored unchanged; video and other containers are converted to MP3 by FFmpeg.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Callable
from urllib.parse import SplitResult, quote, unquote, urlsplit

import httpx

from app.errors import AppError, ImportFailure
from app.services.importer.base import (
    BaseImporter,
    ImportedMedia,
    MediaProbe,
    ProgressCallback,
    emit_progress,
)
from app.services.importer.network import SafeHttpClient, fetch_json
from app.services.metadata import clean_text
from app.services.storage import AudioStorage

ARCHIVE_HOSTS = {"archive.org", "www.archive.org"}
DETAILS_PATTERN = re.compile(r"^/details/([^/]+)(?:/(.+))?$", re.IGNORECASE)
IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,199}$")
CHUNK_SIZE = 64 * 1024

# extension: (media_format, format_label, kind, handling)
ARCHIVE_FORMATS: dict[str, tuple[str, str, str, str]] = {
    "mp3": ("mp3", "MP3 audio", "audio", "store"),
    "ogg": ("ogg", "OGG audio", "audio", "store"),
    "oga": ("ogg", "OGG audio", "audio", "store"),
    "flac": ("flac", "FLAC audio", "audio", "store"),
    "wav": ("wav", "WAV audio", "audio", "store"),
    "m4a": ("m4a", "M4A audio", "audio", "convert"),
    "aac": ("aac", "AAC audio", "audio", "convert"),
    "aiff": ("aiff", "AIFF audio", "audio", "convert"),
    "aif": ("aiff", "AIFF audio", "audio", "convert"),
    "wma": ("wma", "WMA audio", "audio", "convert"),
    "mp4": ("mp4", "MP4 video", "video", "convert"),
    "mov": ("mov", "MOV video", "video", "convert"),
    "webm": ("webm", "WebM video", "video", "convert"),
    "mkv": ("mkv", "Matroska video", "video", "convert"),
    "avi": ("avi", "AVI video", "video", "convert"),
    "flv": ("flv", "FLV video", "video", "convert"),
    "ogv": ("ogv", "Ogg video", "video", "convert"),
}
FORMAT_RANK = {
    "mp3": 0,
    "ogg": 1,
    "flac": 2,
    "wav": 3,
    "m4a": 4,
    "aac": 5,
    "mp4": 6,
    "mov": 7,
    "webm": 8,
    "mkv": 9,
    "avi": 10,
    "flv": 11,
    "ogv": 12,
    "aiff": 13,
    "wma": 14,
}


def _archive_format(filename: str) -> tuple[str, str, str, str] | None:
    suffix = PurePosixPath(filename.replace("\\", "/")).suffix.lower().lstrip(".")
    return ARCHIVE_FORMATS.get(suffix)


def _positive_int(value: Any) -> int | None:
    try:
        number = int(float(value))
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _positive_float(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return round(number, 3) if number > 0 else None


def _license_allows_download(licenseurl: Any, rights: Any) -> tuple[bool, str | None]:
    license_text = clean_text(licenseurl, 500)
    if license_text:
        try:
            parsed = urlsplit(license_text)
            host = (parsed.hostname or "").lower()
            path = parsed.path.lower()
        except ValueError:
            host, path, parsed = "", "", None
        if parsed is not None and parsed.scheme in {"http", "https"}:
            if host in {"creativecommons.org", "www.creativecommons.org"} and path.startswith(
                ("/licenses/", "/publicdomain/", "/publicdomain/mark/", "/publicdomain/zero/")
            ):
                return True, license_text
            if host in {"gnu.org", "www.gnu.org"} and path.startswith(("/licenses/", "/copyleft/")):
                return True, license_text
    rights_text = clean_text(rights, 1000) or ""
    if re.search(r"\bpublic\s+domain\b|\bcc0\b", rights_text, re.IGNORECASE):
        return True, None
    return False, None


def _quote_file_path(filename: str) -> str:
    parts: list[str] = []
    for part in filename.replace("\\", "/").split("/"):
        if part in {"", ".", ".."}:
            continue
        parts.append(quote(part, safe=""))
    return "/".join(parts)


@dataclass
class ResolvedArchiveMedia:
    identifier: str
    entry: dict[str, Any]
    filename: str
    base_name: str
    media_format: str
    format_label: str
    kind: str
    handling: str
    file_size: int | None
    license_url: str | None
    external_id: str
    source_url: str
    download_url: str
    fallback_title: str | None
    fallback_artist: str | None
    fallback_album: str | None
    fallback_duration: float | None


class InternetArchiveImporter(BaseImporter):
    name = "internet_archive"
    display_name = "Internet Archive"

    def __init__(
        self,
        http: SafeHttpClient,
        storage: AudioStorage,
        max_bytes: int,
        timeout: float = 20.0,
        api_client: httpx.Client | None = None,
    ):
        self.http = http
        self.storage = storage
        self.max_bytes = max_bytes
        self.timeout = timeout
        self.api_client = api_client

    def can_handle(self, parsed: SplitResult, url: str) -> bool:
        host = (parsed.hostname or "").lower().rstrip(".")
        return (
            host in ARCHIVE_HOSTS
            and parsed.scheme.lower() in {"http", "https"}
            and DETAILS_PATTERN.match(parsed.path) is not None
        )

    def inspect_media(
        self,
        url: str,
        parsed: SplitResult,
        report: ProgressCallback | None = None,
    ) -> MediaProbe:
        resolved = self._resolve(url, parsed, report)
        return MediaProbe(
            provider=self.name,
            source_url=resolved.source_url,
            final_url=resolved.download_url,
            filename_hint=resolved.base_name,
            media_format=resolved.media_format,
            format_label=resolved.format_label,
            kind=resolved.kind,  # type: ignore[arg-type]
            handling=resolved.handling,  # type: ignore[arg-type]
            size_bytes=resolved.file_size,
            title=resolved.fallback_title,
            artist=resolved.fallback_artist,
            album=resolved.fallback_album,
            duration=resolved.fallback_duration,
            license_url=resolved.license_url,
            external_id=resolved.external_id,
        )

    def import_media(
        self,
        url: str,
        parsed: SplitResult,
        report: ProgressCallback | None = None,
        known_external: Callable[[str], bool] | None = None,
    ) -> ImportedMedia:
        resolved = self._resolve(url, parsed, report)
        if known_external is not None and known_external(resolved.external_id):
            # Already in the library: skip the download and let the service reuse it.
            return ImportedMedia(
                kind="audio",
                provider=self.name,
                source_url=resolved.source_url,
                external_id=resolved.external_id,
                temp_path=None,
                filename_hint=resolved.base_name,
                license_url=resolved.license_url,
            )

        temp_path = self._download(
            resolved.download_url,
            self.storage,
            report=report,
            expected_size=resolved.file_size,
        )
        return ImportedMedia(
            kind="audio",
            provider=self.name,
            source_url=resolved.source_url,
            external_id=resolved.external_id,
            temp_path=temp_path,
            filename_hint=resolved.base_name,
            fallback_title=resolved.fallback_title,
            fallback_artist=resolved.fallback_artist,
            fallback_album=resolved.fallback_album,
            fallback_duration=resolved.fallback_duration,
            license_url=resolved.license_url,
            process_to_mp3=resolved.handling == "convert",
        )

    def _resolve(
        self,
        url: str,
        parsed: SplitResult,
        report: ProgressCallback | None,
    ) -> ResolvedArchiveMedia:
        emit_progress(report, "analyzing", "Analyzing the Internet Archive link.")
        match = DETAILS_PATTERN.match(parsed.path)
        if match is None:
            raise ImportFailure(
                "Paste an Internet Archive item link in the form https://archive.org/details/ITEM.",
                status_code=422,
                code="unsupported_url",
            )
        identifier = unquote(match.group(1)).strip()
        if not IDENTIFIER_PATTERN.fullmatch(identifier):
            raise ImportFailure(
                "The Internet Archive identifier in this link is not valid.",
                status_code=422,
                code="unsupported_url",
            )
        file_choice = unquote(match.group(2)).strip("/") if match.group(2) else None

        emit_progress(report, "metadata", "Retrieving item information from Internet Archive.")
        metadata_url = f"https://archive.org/metadata/{quote(identifier, safe='')}"
        payload = fetch_json(
            metadata_url,
            {},
            "Internet Archive",
            timeout=self.timeout,
            client=self.api_client,
        )

        metadata = payload.get("metadata")
        files = payload.get("files")
        metadata = metadata if isinstance(metadata, dict) else {}
        files = files if isinstance(files, list) else []

        if not metadata and not files:
            raise ImportFailure(
                "Internet Archive did not return information for this item.",
                status_code=422,
                code="not_found",
            )

        candidates: list[dict[str, Any]] = []
        for item in files:
            if not isinstance(item, dict):
                continue
            name = item.get("name")
            if not isinstance(name, str) or not name:
                continue
            fmt = _archive_format(name)
            if fmt is None:
                continue
            if str(item.get("private", "")).lower() == "true":
                continue
            candidates.append(
                {
                    "entry": item,
                    "name": name,
                    "media_format": fmt[0],
                    "format_label": fmt[1],
                    "kind": fmt[2],
                    "handling": fmt[3],
                }
            )

        if not candidates:
            raise ImportFailure(
                "This Internet Archive item has no supported audio or video files "
                "(for example MP3, WAV, FLAC, OGG, MP4, or WebM).",
                status_code=422,
                code="no_audio",
            )

        groups: dict[str, list[dict[str, Any]]] = {}
        for candidate in candidates:
            base_name = candidate["name"].replace("\\", "/").rsplit("/", 1)[-1]
            stem = PurePosixPath(base_name).stem
            groups.setdefault(stem, []).append(candidate)

        multi_group = len(groups) > 1
        if file_choice:
            wanted = file_choice.replace("\\", "/")
            matches = [c for c in candidates if c["name"] == wanted]
            if not matches:
                matches = [c for c in candidates if c["name"].lower() == wanted.lower()]
            if not matches:
                raise ImportFailure(
                    f"This Internet Archive item does not contain a media file named '{wanted}'.",
                    status_code=422,
                    code="file_not_found",
                )
            selected = matches[0]
        elif multi_group:
            first_group = next(iter(groups.values()))
            example = (
                f"https://archive.org/details/{quote(identifier, safe='')}/"
                f"{_quote_file_path(first_group[0]['name'])}"
            )
            raise ImportFailure(
                f"This Internet Archive item contains {len(groups)} audio tracks. "
                "Paste a link to one specific file instead, for example: " + example,
                status_code=422,
                code="multiple_tracks",
            )
        else:
            only_group = next(iter(groups.values()))
            selected = min(
                only_group,
                key=lambda c: FORMAT_RANK.get(c["media_format"], 50),
            )

        emit_progress(
            report,
            "permissions",
            "Checking the item license, access status, and file size.",
        )
        if (
            str(metadata.get("access-restricted-item", "")).lower() == "true"
            or str(payload.get("is_dark", "")).lower() == "true"
        ):
            raise ImportFailure(
                "This Internet Archive item is access-restricted. The importer does not bypass access controls.",
                status_code=422,
                code="access_denied",
            )
        permitted, license_url = _license_allows_download(
            metadata.get("licenseurl"), metadata.get("rights")
        )
        if not permitted:
            raise ImportFailure(
                "This Internet Archive item does not state a Creative Commons, public domain, or GNU license. "
                "The importer only downloads items that explicitly permit it, so nothing was added. "
                "You can open the item on archive.org to check its rights.",
                status_code=422,
                code="download_not_permitted",
            )

        entry = selected["entry"]
        filename = selected["name"]
        file_size = _positive_int(entry.get("size"))
        if file_size is not None and file_size > self.max_bytes:
            raise ImportFailure(
                f"The media file is larger than the {self.max_bytes // (1024 * 1024)} MB import limit.",
                status_code=413,
                code="file_too_large",
            )

        identifier_quoted = quote(identifier, safe="")
        external_id = f"{identifier}/{filename}"
        download_url = (
            f"https://archive.org/download/{identifier_quoted}/{_quote_file_path(filename)}"
        )
        if file_choice:
            source_url = (
                f"https://archive.org/details/{identifier_quoted}/{_quote_file_path(filename)}"
            )
        else:
            source_url = f"https://archive.org/details/{identifier_quoted}"

        creator_value = metadata.get("creator")
        if isinstance(creator_value, list):
            creators = [clean_text(value, 200) for value in creator_value]
            creator = ", ".join(value for value in creators if value)[:300] or None
        else:
            creator = clean_text(creator_value)
        item_title = clean_text(metadata.get("title")) or identifier
        file_title = clean_text(entry.get("title"))
        base_name = filename.replace("\\", "/").rsplit("/", 1)[-1]
        stem = clean_text(PurePosixPath(base_name).stem)

        if file_choice or multi_group:
            fallback_title = file_title or stem or item_title
            fallback_album = clean_text(entry.get("album")) or item_title
        else:
            fallback_title = file_title or item_title
            fallback_album = clean_text(entry.get("album"))
        fallback_artist = clean_text(entry.get("artist")) or creator or "Unknown Artist"

        return ResolvedArchiveMedia(
            identifier=identifier,
            entry=entry,
            filename=filename,
            base_name=base_name,
            media_format=selected["media_format"],
            format_label=selected["format_label"],
            kind=selected["kind"],
            handling=selected["handling"],
            file_size=file_size,
            license_url=license_url,
            external_id=external_id,
            source_url=source_url,
            download_url=download_url,
            fallback_title=fallback_title,
            fallback_artist=fallback_artist,
            fallback_album=fallback_album,
            fallback_duration=_positive_float(entry.get("length")),
        )

    def _download(
        self,
        download_url: str,
        storage: AudioStorage,
        report: ProgressCallback | None = None,
        expected_size: int | None = None,
    ) -> Path:
        temp_path = storage.new_temp_path()
        try:
            with self.http.stream(
                download_url, headers={"Accept": "audio/*,video/*,application/octet-stream;q=0.8,*/*;q=0.1"}
            ) as response:
                status = response.status_code
                if status in (401, 403):
                    raise ImportFailure(
                        f"Internet Archive refused the download (HTTP {status}). "
                        "The importer does not bypass access controls.",
                        status_code=422,
                        code="access_denied",
                    )
                if status == 404:
                    raise ImportFailure(
                        "The audio file was not found on Internet Archive.",
                        status_code=422,
                        code="not_found",
                    )
                if not 200 <= status < 300:
                    raise ImportFailure(
                        f"Internet Archive returned HTTP {status} for the audio file.",
                        status_code=422,
                        code="source_error",
                    )
                content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
                if content_type.startswith("text/") or content_type in {"application/json", "application/xml"}:
                    raise ImportFailure(
                        "Internet Archive returned a web page instead of the media file. "
                        "The file may require a different download link or may be unavailable.",
                        status_code=422,
                        code="not_audio",
                    )
                emit_progress(
                    report,
                    "downloading",
                    "Downloading authorized media from Internet Archive...",
                    0 if expected_size else None,
                )
                total = 0
                last_percent = 0
                last_report_time = time.monotonic()
                with open(temp_path, "wb") as output:
                    try:
                        for chunk in response.iter_bytes(CHUNK_SIZE):
                            if not chunk:
                                continue
                            total += len(chunk)
                            if total > self.max_bytes:
                                raise ImportFailure(
                                    f"The media file is larger than the {self.max_bytes // (1024 * 1024)} MB import limit.",
                                    status_code=413,
                                    code="file_too_large",
                                )
                            output.write(chunk)
                            if expected_size and expected_size > 0:
                                percent = min(99, int(total * 100 / expected_size))
                                if percent >= last_percent + 2:
                                    last_percent = percent
                                    last_report_time = time.monotonic()
                                    emit_progress(
                                        report,
                                        "downloading",
                                        f"Downloading authorized media from Internet Archive... {percent}% "
                                        f"({total / (1024 * 1024):.1f} MB of {expected_size / (1024 * 1024):.1f} MB)",
                                        percent,
                                    )
                            else:
                                now = time.monotonic()
                                if now - last_report_time >= 0.4:
                                    last_report_time = now
                                    emit_progress(
                                        report,
                                        "downloading",
                                        f"Downloading authorized media from Internet Archive... {total / (1024 * 1024):.1f} MB",
                                        None,
                                    )
                    except ImportFailure:
                        raise
                    except httpx.TimeoutException as exc:
                        raise ImportFailure(
                            "The download from Internet Archive took too long.",
                            status_code=504,
                            code="download_timeout",
                        ) from exc
                    except httpx.HTTPError as exc:
                        raise ImportFailure(
                            "The download from Internet Archive was interrupted.",
                            status_code=502,
                            code="download_failed",
                        ) from exc
                if total == 0:
                    raise ImportFailure(
                        "Internet Archive returned an empty media file.",
                        status_code=422,
                        code="empty_file",
                    )
                emit_progress(report, "downloading", "Download complete.", 100)
                return temp_path
        except Exception:
            temp_path.unlink(missing_ok=True)
            raise
