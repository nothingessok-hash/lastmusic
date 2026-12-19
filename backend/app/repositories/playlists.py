"""Database access for playlists and their ordered tracks."""

from __future__ import annotations

import sqlite3
import uuid
from typing import Any

from app.database import Database, utc_now_iso
from app.errors import AppError, ConflictError, NotFoundError
from app.repositories.tracks import track_to_public

SUMMARY_SELECT = """
SELECT
    p.id,
    p.name,
    p.created_at,
    COUNT(pt.track_id) AS track_count,
    COALESCE(SUM(t.duration), 0.0) AS total_duration
FROM playlists p
LEFT JOIN playlist_tracks pt ON pt.playlist_id = p.id
LEFT JOIN tracks t ON t.id = pt.track_id
"""


def _summary_from_row(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "track_count": int(row["track_count"]),
        "total_duration": float(row["total_duration"] or 0.0),
        "created_at": row["created_at"],
    }


class PlaylistRepository:
    def __init__(self, db: Database):
        self.db = db

    @staticmethod
    def _require_playlist(connection: sqlite3.Connection, playlist_id: str) -> sqlite3.Row:
        row = connection.execute(
            "SELECT * FROM playlists WHERE id = ?", (playlist_id,)
        ).fetchone()
        if row is None:
            raise NotFoundError("Playlist not found.", code="playlist_not_found")
        return row

    def _summary(self, connection: sqlite3.Connection, playlist_id: str) -> dict[str, Any]:
        row = connection.execute(
            SUMMARY_SELECT + " WHERE p.id = ? GROUP BY p.id", (playlist_id,)
        ).fetchone()
        if row is None:
            raise NotFoundError("Playlist not found.", code="playlist_not_found")
        return _summary_from_row(row)

    def ensure_exists(self, playlist_id: str) -> None:
        with self.db.connect() as connection:
            self._require_playlist(connection, playlist_id)

    def list(self) -> list[dict[str, Any]]:
        with self.db.connect() as connection:
            rows = connection.execute(
                SUMMARY_SELECT + " GROUP BY p.id ORDER BY p.created_at ASC, p.rowid ASC"
            ).fetchall()
        return [_summary_from_row(row) for row in rows]

    def get_detail(self, playlist_id: str) -> dict[str, Any]:
        with self.db.connect() as connection:
            summary = self._summary(connection, playlist_id)
            rows = connection.execute(
                """
                SELECT t.*
                FROM playlist_tracks pt
                JOIN tracks t ON t.id = pt.track_id
                WHERE pt.playlist_id = ?
                ORDER BY pt.position ASC, pt.added_at ASC
                """,
                (playlist_id,),
            ).fetchall()
        summary["tracks"] = [track_to_public(row) for row in rows]
        return summary

    def create(self, name: str) -> dict[str, Any]:
        playlist_id = str(uuid.uuid4())
        with self.db.session() as connection:
            connection.execute(
                "INSERT INTO playlists (id, name, created_at) VALUES (?, ?, ?)",
                (playlist_id, name, utc_now_iso()),
            )
            return self._summary(connection, playlist_id)

    def rename(self, playlist_id: str, name: str) -> dict[str, Any]:
        with self.db.session() as connection:
            self._require_playlist(connection, playlist_id)
            connection.execute(
                "UPDATE playlists SET name = ? WHERE id = ?", (name, playlist_id)
            )
            return self._summary(connection, playlist_id)

    def delete(self, playlist_id: str) -> None:
        with self.db.session() as connection:
            self._require_playlist(connection, playlist_id)
            connection.execute("DELETE FROM playlists WHERE id = ?", (playlist_id,))

    def add_track(self, playlist_id: str, track_id: str) -> dict[str, Any]:
        with self.db.session() as connection:
            self._require_playlist(connection, playlist_id)
            track = connection.execute(
                "SELECT 1 FROM tracks WHERE id = ?", (track_id,)
            ).fetchone()
            if track is None:
                raise NotFoundError("Track not found.", code="track_not_found")
            exists = connection.execute(
                "SELECT 1 FROM playlist_tracks WHERE playlist_id = ? AND track_id = ?",
                (playlist_id, track_id),
            ).fetchone()
            if exists is not None:
                raise ConflictError(
                    "This track is already in the playlist.", code="already_in_playlist"
                )
            next_position = connection.execute(
                "SELECT COALESCE(MAX(position), -1) + 1 FROM playlist_tracks WHERE playlist_id = ?",
                (playlist_id,),
            ).fetchone()[0]
            connection.execute(
                """
                INSERT INTO playlist_tracks (playlist_id, track_id, position, added_at)
                VALUES (?, ?, ?, ?)
                """,
                (playlist_id, track_id, next_position, utc_now_iso()),
            )
        return self.get_detail(playlist_id)

    def remove_track(self, playlist_id: str, track_id: str) -> dict[str, Any]:
        with self.db.session() as connection:
            self._require_playlist(connection, playlist_id)
            cursor = connection.execute(
                "DELETE FROM playlist_tracks WHERE playlist_id = ? AND track_id = ?",
                (playlist_id, track_id),
            )
            if cursor.rowcount == 0:
                raise NotFoundError(
                    "This track is not in the playlist.", code="track_not_in_playlist"
                )
            remaining = connection.execute(
                """
                SELECT track_id FROM playlist_tracks
                WHERE playlist_id = ?
                ORDER BY position ASC, added_at ASC
                """,
                (playlist_id,),
            ).fetchall()
            for position, row in enumerate(remaining):
                connection.execute(
                    "UPDATE playlist_tracks SET position = ? WHERE playlist_id = ? AND track_id = ?",
                    (position, playlist_id, row["track_id"]),
                )
        return self.get_detail(playlist_id)

    def reorder(self, playlist_id: str, track_ids: list[str]) -> dict[str, Any]:
        if len(set(track_ids)) != len(track_ids):
            raise AppError(
                "The new order must contain every track exactly once.",
                status_code=400,
                code="invalid_order",
            )
        with self.db.session() as connection:
            self._require_playlist(connection, playlist_id)
            rows = connection.execute(
                "SELECT track_id FROM playlist_tracks WHERE playlist_id = ?",
                (playlist_id,),
            ).fetchall()
            current_ids = {row["track_id"] for row in rows}
            if set(track_ids) != current_ids:
                raise AppError(
                    "The new order must contain every track in the playlist exactly once.",
                    status_code=400,
                    code="invalid_order",
                )
            for position, track_id in enumerate(track_ids):
                connection.execute(
                    "UPDATE playlist_tracks SET position = ? WHERE playlist_id = ? AND track_id = ?",
                    (position, playlist_id, track_id),
                )
        return self.get_detail(playlist_id)
