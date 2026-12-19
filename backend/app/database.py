"""SQLite connection handling, schema setup and the default playlist."""

from __future__ import annotations

import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

DEFAULT_PLAYLIST_NAME = "My Playlist"

SCHEMA = """
CREATE TABLE IF NOT EXISTS tracks (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    artist TEXT NOT NULL,
    album TEXT,
    duration REAL,
    source_type TEXT NOT NULL CHECK (source_type IN ('upload', 'import')),
    provider TEXT NOT NULL,
    external_id TEXT,
    original_url TEXT,
    audio_file TEXT,
    artwork_file TEXT,
    artwork_url TEXT,
    mime_type TEXT,
    file_size INTEGER,
    is_external INTEGER NOT NULL DEFAULT 0 CHECK (is_external IN (0, 1)),
    embed_url TEXT,
    embed_height INTEGER,
    license_url TEXT,
    date_added TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS playlists (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS playlist_tracks (
    playlist_id TEXT NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
    track_id TEXT NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    added_at TEXT NOT NULL,
    PRIMARY KEY (playlist_id, track_id)
);

CREATE INDEX IF NOT EXISTS idx_playlist_tracks_order
    ON playlist_tracks (playlist_id, position);
CREATE INDEX IF NOT EXISTS idx_playlist_tracks_track
    ON playlist_tracks (track_id);
CREATE INDEX IF NOT EXISTS idx_tracks_external
    ON tracks (provider, external_id);
CREATE INDEX IF NOT EXISTS idx_tracks_original_url
    ON tracks (provider, original_url);
"""


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Database:
    def __init__(self, path: Path):
        self.path = path

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=15)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 5000")
        return connection

    @contextmanager
    def session(self) -> Iterator[sqlite3.Connection]:
        connection = self.connect()
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def initialize(self) -> None:
        """Create the schema and seed one default playlist when none exist."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.session() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.executescript(SCHEMA)
            count = connection.execute("SELECT COUNT(*) FROM playlists").fetchone()[0]
            if count == 0:
                connection.execute(
                    "INSERT INTO playlists (id, name, created_at) VALUES (?, ?, ?)",
                    (str(uuid.uuid4()), DEFAULT_PLAYLIST_NAME, utc_now_iso()),
                )
