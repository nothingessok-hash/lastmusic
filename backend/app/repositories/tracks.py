"""Database access for tracks in the music library."""

from __future__ import annotations

import sqlite3
import uuid
from typing import Any

from app.database import Database, utc_now_iso
from app.errors import NotFoundError

TRACK_COLUMNS = (
    "id",
    "title",
    "artist",
    "album",
    "duration",
    "source_type",
    "provider",
    "external_id",
    "original_url",
    "audio_file",
    "artwork_file",
    "artwork_url",
    "mime_type",
    "file_size",
    "is_external",
    "embed_url",
    "embed_height",
    "license_url",
    "date_added",
)


def track_to_public(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    """Convert a database row to the public track shape. File paths stay private."""
    record = dict(row)
    track_id = record["id"]
    is_external = bool(record["is_external"])
    has_audio = bool(record["audio_file"]) and not is_external
    if record["artwork_file"]:
        artwork_url = f"/api/tracks/{track_id}/artwork"
    else:
        artwork_url = record["artwork_url"]
    return {
        "id": track_id,
        "title": record["title"],
        "artist": record["artist"],
        "album": record["album"],
        "duration": record["duration"],
        "source_type": record["source_type"],
        "provider": record["provider"],
        "is_external": is_external,
        "audio_url": f"/api/tracks/{track_id}/audio" if has_audio else None,
        "artwork_url": artwork_url,
        "original_url": record["original_url"],
        "embed_url": record["embed_url"] if is_external else None,
        "embed_height": record["embed_height"] if is_external else None,
        "license_url": record["license_url"],
        "mime_type": record["mime_type"],
        "file_size": record["file_size"],
        "date_added": record["date_added"],
    }


class TrackRepository:
    def __init__(self, db: Database):
        self.db = db

    def create(self, fields: dict[str, Any]) -> dict[str, Any]:
        record = {column: fields.get(column) for column in TRACK_COLUMNS}
        record["id"] = record["id"] or str(uuid.uuid4())
        record["date_added"] = record["date_added"] or utc_now_iso()
        record["is_external"] = 1 if record["is_external"] else 0
        placeholders = ", ".join("?" for _ in TRACK_COLUMNS)
        columns = ", ".join(TRACK_COLUMNS)
        with self.db.session() as connection:
            connection.execute(
                f"INSERT INTO tracks ({columns}) VALUES ({placeholders})",
                tuple(record[column] for column in TRACK_COLUMNS),
            )
        return track_to_public(record)

    def list(self) -> list[dict[str, Any]]:
        with self.db.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM tracks ORDER BY date_added DESC, rowid DESC"
            ).fetchall()
        return [track_to_public(row) for row in rows]

    def get_record(self, track_id: str) -> dict[str, Any]:
        with self.db.connect() as connection:
            row = connection.execute(
                "SELECT * FROM tracks WHERE id = ?", (track_id,)
            ).fetchone()
        if row is None:
            raise NotFoundError("Track not found.", code="track_not_found")
        return dict(row)

    def get(self, track_id: str) -> dict[str, Any]:
        return track_to_public(self.get_record(track_id))

    def exists(self, track_id: str) -> bool:
        with self.db.connect() as connection:
            row = connection.execute(
                "SELECT 1 FROM tracks WHERE id = ?", (track_id,)
            ).fetchone()
        return row is not None

    def find_external(self, provider: str, external_id: str) -> dict[str, Any] | None:
        with self.db.connect() as connection:
            row = connection.execute(
                """
                SELECT * FROM tracks
                WHERE is_external = 1 AND provider = ? AND external_id = ?
                ORDER BY date_added ASC LIMIT 1
                """,
                (provider, external_id),
            ).fetchone()
        return track_to_public(row) if row is not None else None

    def find_imported(
        self,
        *,
        provider: str,
        external_id: str | None = None,
        original_url: str | None = None,
    ) -> dict[str, Any] | None:
        """Find an existing stored (non-embed) import to prevent duplicate downloads."""
        if external_id:
            query = (
                "SELECT * FROM tracks WHERE is_external = 0 AND provider = ? "
                "AND external_id = ? ORDER BY date_added ASC, rowid ASC LIMIT 1"
            )
            params: tuple[str, ...] = (provider, external_id)
        elif original_url:
            query = (
                "SELECT * FROM tracks WHERE is_external = 0 AND provider = ? "
                "AND original_url = ? ORDER BY date_added ASC, rowid ASC LIMIT 1"
            )
            params = (provider, original_url)
        else:
            return None
        with self.db.connect() as connection:
            row = connection.execute(query, params).fetchone()
        return track_to_public(row) if row is not None else None

    def delete_record(self, track_id: str) -> dict[str, Any]:
        with self.db.session() as connection:
            row = connection.execute(
                "SELECT * FROM tracks WHERE id = ?", (track_id,)
            ).fetchone()
            if row is None:
                raise NotFoundError("Track not found.", code="track_not_found")
            connection.execute("DELETE FROM tracks WHERE id = ?", (track_id,))
        return dict(row)
