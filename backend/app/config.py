"""Application settings, loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent
DEFAULT_DATA_DIR = PROJECT_ROOT / "data"
DEFAULT_FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    value = os.getenv(name)
    if value is None:
        return default
    try:
        return int(value)
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    data_dir: Path = DEFAULT_DATA_DIR
    frontend_dist: Path = DEFAULT_FRONTEND_DIST
    max_upload_bytes: int = 200 * 1024 * 1024
    max_import_bytes: int = 200 * 1024 * 1024
    request_timeout: float = 20.0
    allow_private_urls: bool = False
    cors_origins: tuple[str, ...] = (
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    )

    @property
    def db_path(self) -> Path:
        return self.data_dir / "music.db"

    @property
    def music_dir(self) -> Path:
        return self.data_dir / "music"

    @property
    def artwork_dir(self) -> Path:
        return self.data_dir / "artwork"

    @property
    def tmp_dir(self) -> Path:
        return self.data_dir / "tmp"

    def ensure_directories(self) -> None:
        for directory in (self.data_dir, self.music_dir, self.artwork_dir, self.tmp_dir):
            directory.mkdir(parents=True, exist_ok=True)

    @classmethod
    def from_env(cls, data_dir: str | Path | None = None) -> "Settings":
        raw_origins = os.getenv(
            "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
        )
        origins = tuple(
            origin.strip().rstrip("/")
            for origin in raw_origins.split(",")
            if origin.strip()
        )
        max_mb = max(1, _env_int("MAX_UPLOAD_MB", 200))
        return cls(
            data_dir=Path(data_dir).resolve()
            if data_dir is not None
            else Path(os.getenv("MUSIC_DATA_DIR", str(DEFAULT_DATA_DIR))).resolve(),
            frontend_dist=Path(
                os.getenv("FRONTEND_DIST", str(DEFAULT_FRONTEND_DIST))
            ).resolve(),
            max_upload_bytes=max_mb * 1024 * 1024,
            max_import_bytes=max_mb * 1024 * 1024,
            request_timeout=float(max(1, _env_int("IMPORT_TIMEOUT_SECONDS", 20))),
            allow_private_urls=_env_bool("ALLOW_PRIVATE_IMPORT_URLS", False),
            cors_origins=origins,
        )
