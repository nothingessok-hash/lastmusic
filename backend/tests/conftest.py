"""Shared pytest fixtures."""

from __future__ import annotations

import sys
import threading
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Iterator

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
TESTS_DIR = Path(__file__).resolve().parent
for path in (str(BACKEND_DIR), str(TESTS_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from audio_fixtures import make_mp3_bytes, make_wav_bytes  # noqa: E402


class LocalMediaServer:
    """Small local HTTP server for testing direct audio imports."""

    def __init__(self) -> None:
        self.routes: dict[str, tuple[int, str, bytes, dict[str, str]]] = {}
        self.requests: list[str] = []
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                owner.requests.append(self.path)
                path = self.path.split("?", 1)[0]
                route = owner.routes.get(path)
                if route is None:
                    body = b"not found"
                    self.send_response(404)
                    self.send_header("Content-Type", "text/plain")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                status, content_type, body, extra_headers = route
                self.send_response(status)
                if content_type:
                    self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                for key, value in extra_headers.items():
                    self.send_header(key, value)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: object) -> None:  # noqa: A002
                return

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base_url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def add(
        self,
        path: str,
        body: bytes,
        content_type: str = "audio/mpeg",
        *,
        status: int = 200,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.routes[path] = (status, content_type, body, headers or {})

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)


@pytest.fixture
def media_server() -> Iterator[LocalMediaServer]:
    server = LocalMediaServer()
    try:
        yield server
    finally:
        server.close()


@pytest.fixture
def mp3_bytes() -> bytes:
    return make_mp3_bytes()


@pytest.fixture
def wav_bytes() -> bytes:
    return make_wav_bytes(0.3)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        data_dir=tmp_path / "data",
        frontend_dist=tmp_path / "frontend-dist",
        max_upload_bytes=2 * 1024 * 1024,
        max_import_bytes=2 * 1024 * 1024,
        request_timeout=5.0,
        allow_private_urls=True,
        cors_origins=(),
    )


@pytest.fixture
def app(settings: Settings):
    return create_app(settings)


@pytest.fixture
def client(app) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def default_playlist(client: TestClient) -> dict:
    playlists = client.get("/api/playlists").json()
    assert len(playlists) == 1
    return playlists[0]


def copy_settings(settings: Settings, **changes) -> Settings:
    return replace(settings, **changes)
