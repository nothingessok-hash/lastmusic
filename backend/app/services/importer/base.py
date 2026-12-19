"""Shared importer data types and progress stages."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Literal
from urllib.parse import SplitResult

from app.errors import ImportFailure

PROVIDER_LABELS = {
    "upload": "Upload",
    "direct": "Direct file link",
    "internet_archive": "Internet Archive",
    "youtube": "YouTube",
    "vimeo": "Vimeo",
    "soundcloud": "SoundCloud",
    "spotify": "Spotify",
}

STAGE_LABELS = {
    "analyzing": "Analyzing URL",
    "metadata": "Retrieving metadata",
    "permissions": "Checking download permissions",
    "downloading": "Downloading authorized media",
    "extracting": "Extracting audio",
    "converting": "Converting audio",
    "saving": "Saving to library",
    "playlist": "Adding to playlist",
    "completed": "Completed",
}

# report(stage_key, message, percent). percent is only sent for real byte progress.
ProgressCallback = Callable[[str, str, int | None], None]


def emit_progress(
    report: ProgressCallback | None, stage: str, message: str, percent: int | None = None
) -> None:
    if report is not None:
        report(stage, message, percent)


@dataclass
class ImportedMedia:
    """The result of one importer. Downloaded files are temporary until stored."""

    kind: Literal["audio", "external"]
    provider: str
    source_url: str
    external_id: str | None = None
    temp_path: Path | None = None
    filename_hint: str | None = None
    fallback_title: str | None = None
    fallback_artist: str | None = None
    fallback_album: str | None = None
    fallback_duration: float | None = None
    artwork_url: str | None = None
    license_url: str | None = None
    embed_url: str | None = None
    embed_height: int | None = None
    # True when the downloaded file is a video or container that must become MP3.
    process_to_mp3: bool = False


@dataclass
class MediaProbe:
    """What the importer knows about a link before it downloads anything."""

    provider: str
    source_url: str
    final_url: str | None = None
    redirected: bool = False
    filename_hint: str | None = None
    content_type: str | None = None
    media_format: str | None = None
    format_label: str | None = None
    kind: Literal["audio", "video", "page", "unsupported", "external"] = "audio"
    handling: Literal["store", "convert", "external", "unsupported"] = "store"
    size_bytes: int | None = None
    title: str | None = None
    artist: str | None = None
    album: str | None = None
    duration: float | None = None
    artwork_url: str | None = None
    license_url: str | None = None
    external_id: str | None = None
    embed_url: str | None = None
    embed_height: int | None = None
    reason: str | None = None
    code: str | None = None


class BaseImporter(ABC):
    name: str = "base"
    display_name: str = "Source"

    @abstractmethod
    def can_handle(self, parsed: SplitResult, url: str) -> bool:
        """Return True when this importer should handle the URL."""

    def inspect_media(
        self,
        url: str,
        parsed: SplitResult,
        report: ProgressCallback | None = None,
    ) -> MediaProbe:
        """Recognise the link and return a preview without adding anything."""
        raise ImportFailure(
            "This source does not support link previews.",
            status_code=422,
            code="preview_not_supported",
        )

    @abstractmethod
    def import_media(
        self,
        url: str,
        parsed: SplitResult,
        report: ProgressCallback | None = None,
        known_external: Callable[[str], bool] | None = None,
    ) -> ImportedMedia:
        """Identify the link and return downloaded media or external embed data.

        known_external lets an importer skip the download when the resolved provider
        external_id is already stored in the library.
        """
