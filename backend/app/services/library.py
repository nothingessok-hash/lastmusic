"""Library operations: store uploaded/imported audio and external embed entries."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

from app.repositories.tracks import TrackRepository
from app.services.storage import AudioStorage

PROVIDERS_WITH_EXTERNAL_PLAYBACK = {"youtube", "vimeo", "soundcloud", "spotify"}


class LibraryService:
    def __init__(self, storage: AudioStorage, tracks: TrackRepository):
        self.storage = storage
        self.tracks = tracks

    def add_audio_file(
        self,
        temp_path: Path,
        filename_hint: str | None,
        *,
        source_type: str,
        provider: str,
        original_url: str | None = None,
        external_id: str | None = None,
        license_url: str | None = None,
        fallback_title: str | None = None,
        fallback_artist: str | None = None,
        fallback_album: str | None = None,
        fallback_duration: float | None = None,
        artwork_url: str | None = None,
        artwork_bytes_override: bytes | None = None,
        artwork_extension_override: str | None = None,
    ) -> dict[str, Any]:
        track_id = str(uuid.uuid4())
        fields = self.storage.ingest_audio(
            temp_path,
            filename_hint,
            track_id,
            fallback_title=fallback_title,
            fallback_artist=fallback_artist,
            fallback_album=fallback_album,
            fallback_duration=fallback_duration,
            artwork_url=artwork_url,
            artwork_bytes_override=artwork_bytes_override,
            artwork_extension_override=artwork_extension_override,
        )
        fields.update(
            source_type=source_type,
            provider=provider,
            external_id=external_id,
            original_url=original_url,
            embed_url=None,
            embed_height=None,
            license_url=license_url,
        )
        try:
            return self.tracks.create(fields)
        except Exception:
            self.storage.delete_audio(fields.get("audio_file"), fields.get("artwork_file"))
            raise

    def add_external(
        self,
        *,
        provider: str,
        external_id: str,
        title: str,
        artist: str,
        album: str | None,
        duration: float | None,
        artwork_url: str | None,
        original_url: str,
        embed_url: str,
        embed_height: int | None,
    ) -> dict[str, Any]:
        fields = {
            "id": str(uuid.uuid4()),
            "title": title,
            "artist": artist,
            "album": album,
            "duration": duration,
            "source_type": "import",
            "provider": provider,
            "external_id": external_id,
            "original_url": original_url,
            "audio_file": None,
            "artwork_file": None,
            "artwork_url": artwork_url,
            "mime_type": None,
            "file_size": None,
            "is_external": 1,
            "embed_url": embed_url,
            "embed_height": embed_height,
            "license_url": None,
        }
        return self.tracks.create(fields)

    def delete_track(self, track_id: str) -> None:
        record = self.tracks.delete_record(track_id)
        self.storage.delete_audio(record.get("audio_file"), record.get("artwork_file"))
