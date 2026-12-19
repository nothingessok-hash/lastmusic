"""Local audio and artwork file storage."""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.config import Settings
from app.services.metadata import clean_text, extract_audio_metadata, filename_title

ARTWORK_MEDIA_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
}


class AudioStorage:
    def __init__(self, settings: Settings):
        self.settings = settings
        settings.ensure_directories()

    def new_temp_path(self, suffix: str = ".part") -> Path:
        self.settings.tmp_dir.mkdir(parents=True, exist_ok=True)
        return self.settings.tmp_dir / f"{uuid.uuid4().hex}{suffix}"

    def audio_path(self, relative_path: str) -> Path:
        return self.settings.music_dir / relative_path

    def artwork_path(self, relative_path: str) -> Path:
        return self.settings.artwork_dir / relative_path

    @staticmethod
    def artwork_media_type(relative_path: str) -> str:
        return ARTWORK_MEDIA_TYPES.get(Path(relative_path).suffix.lower(), "application/octet-stream")

    def _unlink_under(self, base: Path, relative_path: str | None) -> None:
        if not relative_path:
            return
        try:
            base_resolved = base.resolve()
            target = (base / relative_path).resolve()
            if target.is_relative_to(base_resolved):
                target.unlink(missing_ok=True)
        except OSError:
            pass

    def delete_audio(self, audio_file: str | None, artwork_file: str | None) -> None:
        self._unlink_under(self.settings.music_dir, audio_file)
        self._unlink_under(self.settings.artwork_dir, artwork_file)

    def ingest_audio(
        self,
        temp_path: Path,
        filename_hint: str | None,
        track_id: str,
        *,
        fallback_title: str | None = None,
        fallback_artist: str | None = None,
        fallback_album: str | None = None,
        fallback_duration: float | None = None,
        artwork_url: str | None = None,
        artwork_bytes_override: bytes | None = None,
        artwork_extension_override: str | None = None,
    ) -> dict[str, Any]:
        """Validate a temporary audio file, store it, and return internal track fields.

        Embedded tags take priority. Provider metadata is used when a tag is missing.
        The caller owns temp_path until this function is called.
        """
        metadata = extract_audio_metadata(temp_path, filename_hint)
        now = datetime.now(timezone.utc)
        relative_audio = Path(f"{now:%Y}") / f"{now:%m}" / f"{track_id}.{metadata.format.extension}"
        destination = self.settings.music_dir / relative_audio
        destination.parent.mkdir(parents=True, exist_ok=True)
        artwork_file: str | None = None

        try:
            os.replace(temp_path, destination)
            chosen_artwork = metadata.artwork_bytes or artwork_bytes_override
            chosen_extension = metadata.artwork_extension or artwork_extension_override
            if chosen_artwork and chosen_extension:
                artwork_file = f"{track_id}.{chosen_extension}"
                artwork_destination = self.settings.artwork_dir / artwork_file
                artwork_destination.parent.mkdir(parents=True, exist_ok=True)
                artwork_destination.write_bytes(chosen_artwork)

            title = (
                metadata.title
                or clean_text(fallback_title)
                or metadata.filename_title
                or filename_title(filename_hint)
                or "Untitled"
            )
            artist = metadata.artist or clean_text(fallback_artist) or "Unknown Artist"
            album = metadata.album or clean_text(fallback_album) or None
            duration = metadata.duration
            if (duration is None or duration <= 0) and fallback_duration:
                duration = round(float(fallback_duration), 3)

            return {
                "id": track_id,
                "title": title,
                "artist": artist,
                "album": album,
                "duration": duration,
                "audio_file": relative_audio.as_posix(),
                "artwork_file": artwork_file,
                "artwork_url": artwork_url,
                "mime_type": metadata.format.mime_type,
                "file_size": destination.stat().st_size,
                "is_external": 0,
            }
        except Exception:
            self.delete_audio(relative_audio.as_posix(), artwork_file)
            raise
