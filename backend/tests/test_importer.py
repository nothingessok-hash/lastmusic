"""Tests for the link importer: direct audio, Internet Archive and official embeds."""

from __future__ import annotations

import time
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from app.errors import ImportFailure
from app.main import create_app
from app.services.importer.external_embed import ExternalEmbedImporter
from app.services.importer.internet_archive import InternetArchiveImporter
from audio_fixtures import TINY_PNG, make_mp3_bytes, make_mp4_bytes, make_wav_bytes

YOUTUBE_EMBED = "https://www.youtube.com/embed/dQw4w9WgXcQ?feature=oembed"
VIMEO_EMBED = "https://player.vimeo.com/video/76979871?app_id=122963"
SOUNDCLOUD_EMBED = (
    "https://w.soundcloud.com/player/?visual=true&url=https%3A%2F%2Fapi.soundcloud.com%2Ftracks%2F293"
    "&show_artwork=true&maxheight=166&maxwidth=480"
)
SPOTIFY_EMBED = "https://open.spotify.com/embed/track/4cOdK2wGLETKBW3PvgPWqT?utm_source=oembed"


def post_import(client: TestClient, url: str, playlist_id: str):
    return client.post("/api/import", json={"url": url, "playlist_id": playlist_id})


def start_import_job(client: TestClient, url: str, playlist_id: str):
    response = client.post(
        "/api/import/jobs", json={"url": url, "playlist_id": playlist_id}
    )
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["status_url"] == f"/api/import/jobs/{body['job_id']}"
    return body["job_id"]


def wait_for_job(client: TestClient, job_id: str, timeout: float = 30.0) -> dict:
    deadline = time.monotonic() + timeout
    last: dict | None = None
    while time.monotonic() < deadline:
        response = client.get(f"/api/import/jobs/{job_id}")
        assert response.status_code == 200, response.text
        last = response.json()
        if last["status"] in {"completed", "failed", "external_only"}:
            return last
        time.sleep(0.05)
    raise AssertionError(f"Import job did not finish in time: {last}")


def stored_files(directory: Path) -> list[Path]:
    return [path for path in directory.rglob("*") if path.is_file()]


# ---------------------------------------------------------------------------
# Direct audio links
# ---------------------------------------------------------------------------


def test_direct_audio_import_downloads_stores_and_plays(
    client: TestClient, settings, default_playlist, media_server, mp3_bytes
) -> None:
    media_server.add("/media/song.mp3", mp3_bytes, "audio/mpeg")
    url = media_server.base_url + "/media/song.mp3"

    response = post_import(client, url, default_playlist["id"])
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] == "imported"
    assert result["mode"] == "downloaded"
    assert result["added_to_playlist"] is True
    assert result["playlist_id"] == default_playlist["id"]
    assert "Downloaded" in result["message"]

    track = result["track"]
    assert track["title"] == "Test Song"
    assert track["artist"] == "Test Artist"
    assert track["album"] == "Test Album"
    assert track["provider"] == "direct"
    assert track["source_type"] == "import"
    assert track["is_external"] is False
    assert track["original_url"] == url
    assert track["license_url"] is None
    assert track["audio_url"] == f"/api/tracks/{track['id']}/audio"
    assert track["duration"] == pytest.approx(3.127, abs=0.2)
    assert "audio_file" not in track

    stored = client.get(track["audio_url"])
    assert stored.status_code == 200
    assert stored.content == mp3_bytes

    playlist = client.get(f"/api/playlists/{default_playlist['id']}").json()
    assert [item["id"] for item in playlist["tracks"]] == [track["id"]]
    assert stored_files(settings.music_dir)
    assert stored_files(settings.tmp_dir) == []


def test_direct_import_uses_filename_when_audio_has_no_tags(
    client: TestClient, default_playlist, media_server, wav_bytes
) -> None:
    media_server.add(
        "/download",
        wav_bytes,
        "audio/wav",
        headers={"Content-Disposition": 'attachment; filename="Nice Melody.wav"'},
    )
    url = media_server.base_url + "/download?id=7"
    response = post_import(client, url, default_playlist["id"])
    assert response.status_code == 200, response.text
    track = response.json()["track"]
    assert track["title"] == "Nice Melody"
    assert track["artist"] == "Unknown Artist"
    assert track["mime_type"] == "audio/wav"


def test_direct_import_rejects_pages_fake_audio_and_empty_files(
    client: TestClient, settings, default_playlist, media_server
) -> None:
    media_server.add("/page", b"<html><body>Hello</body></html>", "text/html; charset=utf-8")
    media_server.add("/fake.mp3", b"<html><body>not audio</body></html>", "audio/mpeg")
    media_server.add("/cover.png", TINY_PNG, "image/png")
    media_server.add("/empty.mp3", b"", "audio/mpeg")

    cases = [
        ("/page", "not_audio", "web page"),
        ("/fake.mp3", "not_audio", "did not return a supported audio or video file"),
        ("/cover.png", "not_audio", "image/png"),
        ("/empty.mp3", "empty_file", "empty file"),
    ]
    for path, code, text in cases:
        response = post_import(client, media_server.base_url + path, default_playlist["id"])
        assert response.status_code == 422, (path, response.text)
        body = response.json()
        assert body["code"] == code, (path, body)
        assert text in body["detail"].lower(), (path, body)

    assert client.get("/api/tracks").json() == []
    detail = client.get(f"/api/playlists/{default_playlist['id']}").json()
    assert detail["tracks"] == []
    assert stored_files(settings.music_dir) == []
    assert stored_files(settings.tmp_dir) == []


def test_import_validates_urls_before_network(
    client: TestClient, default_playlist, media_server
) -> None:
    invalid_urls = [
        "not a url",
        "ftp://example.com/song.mp3",
        "file:///etc/passwd",
        "https://user:password@example.com/song.mp3",
        "javascript:alert(1)",
        "http://",
    ]
    for url in invalid_urls:
        response = post_import(client, url, default_playlist["id"])
        assert response.status_code == 400, (url, response.text)
        assert response.json()["code"] == "invalid_url", url

    empty = post_import(client, "", default_playlist["id"])
    assert empty.status_code == 422
    assert empty.json()["code"] == "validation_error"

    missing_playlist = post_import(
        client, media_server.base_url + "/media/song.mp3", "missing"
    )
    assert missing_playlist.status_code == 404
    assert missing_playlist.json()["code"] == "playlist_not_found"
    assert media_server.requests == []
    assert client.get("/api/tracks").json() == []


def test_import_blocks_private_network_addresses_by_default(
    settings, media_server, mp3_bytes
) -> None:
    media_server.add("/song.mp3", mp3_bytes, "audio/mpeg")
    blocked_settings = replace(
        settings,
        data_dir=settings.data_dir / "blocked",
        allow_private_urls=False,
    )
    with TestClient(create_app(blocked_settings)) as blocked_client:
        playlist_id = blocked_client.get("/api/playlists").json()[0]["id"]
        response = post_import(
            blocked_client, media_server.base_url + "/song.mp3", playlist_id
        )
        assert response.status_code == 422
        assert response.json()["code"] == "blocked_address"
        assert "local or private network" in response.json()["detail"]
        assert media_server.requests == []
        assert blocked_client.get("/api/tracks").json() == []


def test_import_enforces_download_size_limit(settings, media_server, wav_bytes) -> None:
    media_server.add("/big.wav", wav_bytes, "audio/wav")
    small_settings = replace(
        settings,
        data_dir=settings.data_dir / "small-import",
        max_import_bytes=1000,
    )
    with TestClient(create_app(small_settings)) as small_client:
        playlist_id = small_client.get("/api/playlists").json()[0]["id"]
        response = post_import(small_client, media_server.base_url + "/big.wav", playlist_id)
        assert response.status_code == 413
        assert response.json()["code"] == "file_too_large"
        assert small_client.get("/api/tracks").json() == []
        assert stored_files(small_settings.music_dir) == []
        assert stored_files(small_settings.tmp_dir) == []


# ---------------------------------------------------------------------------
# Internet Archive (mocked Metadata API; download step patched to a local file)
# ---------------------------------------------------------------------------


def archive_handler(items: dict[str, dict[str, Any]]) -> Callable[[httpx.Request], httpx.Response]:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "archive.org"
        if request.url.path.startswith("/metadata/"):
            identifier = request.url.path.rsplit("/", 1)[-1]
            if identifier in items:
                return httpx.Response(200, json=items[identifier])
            return httpx.Response(404, json={"error": "not found"})
        raise AssertionError(f"Unexpected request to {request.url}")

    return handler


def install_archive_importer(
    app,
    items: dict[str, dict[str, Any]],
    download_bytes: bytes,
    download_calls: list[str],
) -> None:
    context = app.state.ctx
    mock_client = httpx.Client(transport=httpx.MockTransport(archive_handler(items)))
    importer = InternetArchiveImporter(
        context.http,
        context.storage,
        context.settings.max_import_bytes,
        api_client=mock_client,
    )

    def fake_download(
        download_url: str, storage, report=None, expected_size: int | None = None
    ) -> Path:
        download_calls.append(download_url)
        temp_path = storage.new_temp_path()
        temp_path.write_bytes(download_bytes)
        return temp_path

    importer._download = fake_download  # type: ignore[method-assign]
    context.registry.importers[0] = importer


def archive_payload(identifier: str, **metadata: Any) -> dict[str, Any]:
    base = {
        "identifier": identifier,
        "title": "Archive Item",
        "creator": "Archive Artist",
        "licenseurl": "http://creativecommons.org/licenses/by/4.0/",
        "mediatype": "audio",
    }
    base.update(metadata)
    return {"metadata": base, "files": []}


def test_archive_single_track_download_uses_item_metadata(
    client: TestClient, app, settings, default_playlist, wav_bytes
) -> None:
    payload = archive_payload("single-item")
    payload["files"] = [
        {"name": "single-item.wav", "format": "WAVE", "size": str(len(wav_bytes)), "length": "1.0"},
        {"name": "single-item_meta.xml", "format": "Metadata"},
        {"name": "cover.jpg", "format": "JPEG"},
    ]
    calls: list[str] = []
    install_archive_importer(app, {"single-item": payload}, wav_bytes, calls)

    response = post_import(
        client, "https://archive.org/details/single-item", default_playlist["id"]
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["mode"] == "downloaded"
    assert result["status"] == "imported"
    track = result["track"]
    assert track["provider"] == "internet_archive"
    assert track["title"] == "Archive Item"
    assert track["artist"] == "Archive Artist"
    assert track["album"] is None
    assert track["original_url"] == "https://archive.org/details/single-item"
    assert track["license_url"] == "http://creativecommons.org/licenses/by/4.0/"
    assert track["duration"] == pytest.approx(0.3, abs=0.05)
    assert calls == ["https://archive.org/download/single-item/single-item.wav"]
    assert stored_files(settings.tmp_dir) == []

    audio = client.get(track["audio_url"])
    assert audio.status_code == 200
    assert audio.content == wav_bytes
    playlist = client.get(f"/api/playlists/{default_playlist['id']}").json()
    assert [item["id"] for item in playlist["tracks"]] == [track["id"]]

    # The same item is not downloaded a second time.
    duplicate = post_import(
        client, "https://archive.org/details/single-item", default_playlist["id"]
    )
    assert duplicate.status_code == 200, duplicate.text
    assert duplicate.json()["status"] == "existing"
    assert duplicate.json()["added_to_playlist"] is False
    assert duplicate.json()["track"]["id"] == track["id"]
    assert calls == ["https://archive.org/download/single-item/single-item.wav"]
    assert len(client.get("/api/tracks").json()) == 1


def test_archive_multi_track_item_requires_a_specific_file(
    client: TestClient, app, default_playlist, wav_bytes
) -> None:
    payload = archive_payload(
        "multi-item",
        title="Multi Album",
        creator=["Artist A", "Artist B"],
        licenseurl="http://creativecommons.org/licenses/by-sa/3.0/",
    )
    payload["files"] = [
        {"name": "one.flac", "format": "Flac", "title": "First Song", "length": "3.0"},
        {"name": "one.mp3", "format": "MP3", "title": "First Song", "length": "3.0"},
        {"name": "two.flac", "format": "Flac", "title": "Second Song", "length": "2.0"},
        {"name": "cover.jpg", "format": "JPEG"},
    ]
    calls: list[str] = []
    install_archive_importer(app, {"multi-item": payload}, wav_bytes, calls)

    ambiguous = post_import(
        client, "https://archive.org/details/multi-item", default_playlist["id"]
    )
    assert ambiguous.status_code == 422
    body = ambiguous.json()
    assert body["code"] == "multiple_tracks"
    assert "2 audio tracks" in body["detail"]
    assert "https://archive.org/details/multi-item/one.flac" in body["detail"]
    assert calls == []
    assert client.get("/api/tracks").json() == []

    chosen = post_import(
        client,
        "https://archive.org/details/multi-item/two.flac",
        default_playlist["id"],
    )
    assert chosen.status_code == 200, chosen.text
    track = chosen.json()["track"]
    assert track["title"] == "Second Song"
    assert track["artist"] == "Artist A, Artist B"
    assert track["album"] == "Multi Album"
    assert track["original_url"] == "https://archive.org/details/multi-item/two.flac"
    assert calls == ["https://archive.org/download/multi-item/two.flac"]

    missing = post_import(
        client,
        "https://archive.org/details/multi-item/missing.mp3",
        default_playlist["id"],
    )
    assert missing.status_code == 422
    assert missing.json()["code"] == "file_not_found"
    assert calls == ["https://archive.org/download/multi-item/two.flac"]


def test_archive_requires_open_license_and_honours_public_domain_rights(
    client: TestClient, app, default_playlist, wav_bytes
) -> None:
    unlicensed = archive_payload("all-rights-reserved", licenseurl=None)
    unlicensed["metadata"].pop("licenseurl")
    unlicensed["metadata"]["rights"] = "All rights reserved."
    unlicensed["files"] = [{"name": "song.wav", "format": "WAVE"}]
    public_domain = archive_payload("public-domain", licenseurl=None, rights="Public Domain")
    public_domain["metadata"].pop("licenseurl")
    public_domain["metadata"]["title"] = "Old Recording"
    public_domain["files"] = [{"name": "old.wav", "format": "WAVE"}]
    calls: list[str] = []
    install_archive_importer(
        app,
        {"all-rights-reserved": unlicensed, "public-domain": public_domain},
        wav_bytes,
        calls,
    )

    refused = post_import(
        client, "https://archive.org/details/all-rights-reserved", default_playlist["id"]
    )
    assert refused.status_code == 422
    assert refused.json()["code"] == "download_not_permitted"
    assert calls == []
    assert client.get("/api/tracks").json() == []

    allowed = post_import(
        client, "https://archive.org/details/public-domain", default_playlist["id"]
    )
    assert allowed.status_code == 200, allowed.text
    track = allowed.json()["track"]
    assert track["title"] == "Old Recording"
    assert track["license_url"] is None
    assert calls == ["https://archive.org/download/public-domain/old.wav"]

    not_found = post_import(
        client, "https://archive.org/details/unknown-item", default_playlist["id"]
    )
    assert not_found.status_code == 422
    assert not_found.json()["code"] == "not_found"
    assert "Internet Archive" in not_found.json()["detail"]


# ---------------------------------------------------------------------------
# Official external embeds (mocked oEmbed endpoints)
# ---------------------------------------------------------------------------


def oembed_handler(request: httpx.Request) -> httpx.Response:
    host = request.url.host
    if host == "www.youtube.com" and request.url.path == "/oembed":
        target = request.url.params.get("url", "")
        if "AAAAAAAAAAA" in target:
            return httpx.Response(401, json={"error": "unauthorized"})
        if "EVILVIDEO00" in target:
            html = '<iframe src="https://evil.example/embed/EVILVIDEO00"></iframe>'
        else:
            html = f'<iframe width="356" height="200" src="{YOUTUBE_EMBED}"></iframe>'
        return httpx.Response(
            200,
            json={
                "title": "Embed Song",
                "author_name": "Embed Artist",
                "thumbnail_url": "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg",
                "width": 356,
                "height": 200,
                "html": html,
            },
        )
    if host == "vimeo.com" and request.url.path == "/api/oembed.json":
        return httpx.Response(
            200,
            json={
                "title": "The New Vimeo Player",
                "author_name": "Vimeo",
                "duration": 62,
                "width": 480,
                "height": 270,
                "thumbnail_url": "https://i.vimeocdn.com/video/example.jpg",
                "html": f'<iframe src="{VIMEO_EMBED}" width="480" height="270"></iframe>',
            },
        )
    if host == "soundcloud.com" and request.url.path == "/oembed":
        return httpx.Response(
            200,
            json={
                "title": "Flickermood by Forss",
                "author_name": "Forss",
                "height": 166,
                "width": 480,
                "thumbnail_url": "https://i1.sndcdn.com/artworks-example-t500x500.jpg",
                "html": f'<iframe width="480" height="166" src="{SOUNDCLOUD_EMBED}"></iframe>',
            },
        )
    if host == "open.spotify.com" and request.url.path == "/oembed":
        return httpx.Response(
            200,
            json={
                "title": "Never Gonna Give You Up",
                "iframe_url": SPOTIFY_EMBED,
                "width": 456,
                "height": 152,
                "thumbnail_url": "https://image-cdn-fa.spotifycdn.com/image/example.jpg",
                "html": f'<iframe src="{SPOTIFY_EMBED}"></iframe>',
            },
        )
    raise AssertionError(f"Unexpected oEmbed request to {request.url}")


def install_embed_importer(app, handler=oembed_handler) -> None:
    context = app.state.ctx
    mock_client = httpx.Client(transport=httpx.MockTransport(handler))
    context.registry.importers[1] = ExternalEmbedImporter(
        context.settings, client=mock_client
    )


def test_youtube_import_adds_external_entry_automatically_and_deduplicates(
    client: TestClient, app, default_playlist
) -> None:
    install_embed_importer(app)
    youtube_url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=42"

    # Importing a YouTube link automatically adds an official external embed.
    job_id = start_import_job(client, youtube_url, default_playlist["id"])
    job = wait_for_job(client, job_id)
    assert job["status"] == "completed", job
    assert job["error"] is None
    assert job["error_code"] is None
    assert job["external_offer"] is None
    assert [stage["key"] for stage in job["stages"]] == [
        "analyzing",
        "metadata",
        "permissions",
        "saving",
        "playlist",
        "completed",
    ]
    assert all(stage["status"] == "done" for stage in job["stages"])

    result = job["result"]
    assert result["status"] == "imported"
    assert result["mode"] == "external"
    assert result["added_to_playlist"] is True
    assert "No audio file was downloaded" in result["message"]
    assert "YouTube" in result["message"]

    track = result["track"]
    assert track["title"] == "Embed Song"
    assert track["artist"] == "Embed Artist"
    assert track["provider"] == "youtube"
    assert track["is_external"] is True
    assert track["audio_url"] is None
    assert track["embed_url"] == YOUTUBE_EMBED
    assert track["embed_height"] == 200
    assert track["original_url"] == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    assert track["artwork_url"].startswith("https://i.ytimg.com/")
    assert track["duration"] is None
    assert track["license_url"] is None
    assert track["file_size"] is None

    audio = client.get(f"/api/tracks/{track['id']}/audio")
    assert audio.status_code == 404
    assert audio.json()["code"] == "no_audio_file"
    assert client.get(f"/api/tracks/{track['id']}/artwork").status_code == 404

    playlist = client.get(f"/api/playlists/{default_playlist['id']}").json()
    assert [item["id"] for item in playlist["tracks"]] == [track["id"]]
    assert playlist["total_duration"] == 0

    # The synchronous route reuses the library entry and does not duplicate it.
    again = post_import(client, youtube_url, default_playlist["id"])
    assert again.status_code == 200, again.text
    second = again.json()
    assert second["status"] == "existing"
    assert second["mode"] == "external"
    assert second["added_to_playlist"] is False
    assert second["track"]["id"] == track["id"]
    assert "already in your library and in" in second["message"]
    assert len(client.get("/api/tracks").json()) == 1
    assert client.get(f"/api/playlists/{default_playlist['id']}").json()["track_count"] == 1

    # A different playlist gets the existing external track without a new library entry.
    created = client.post("/api/playlists", json={"name": "Videos"})
    assert created.status_code == 201
    other_id = created.json()["id"]
    third = post_import(client, "https://youtu.be/dQw4w9WgXcQ?t=10", other_id)
    assert third.status_code == 200, third.text
    assert third.json()["status"] == "existing"
    assert third.json()["mode"] == "external"
    assert third.json()["added_to_playlist"] is True
    assert "already in your library" in third.json()["message"]
    assert len(client.get("/api/tracks").json()) == 1
    assert client.get(f"/api/playlists/{other_id}").json()["track_count"] == 1

    # Explicit external confirmation still works for API callers.
    confirmed = client.post(
        "/api/import/external",
        json={"url": youtube_url, "playlist_id": default_playlist["id"]},
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "existing"
    assert confirmed.json()["mode"] == "external"
    assert confirmed.json()["added_to_playlist"] is False

    # The external confirmation route refuses links that are not external embeds.
    not_external = client.post(
        "/api/import/external",
        json={"url": "https://example.com/song.mp3", "playlist_id": default_playlist["id"]},
    )
    assert not_external.status_code == 422
    assert not_external.json()["code"] == "not_external"


def test_soundcloud_and_spotify_links_import_as_external_embeds(
    client: TestClient, app, default_playlist
) -> None:
    install_embed_importer(app)
    soundcloud_url = "https://soundcloud.com/forss/flickermood?si=abc"
    spotify_url = "https://open.spotify.com/intl-de/track/4cOdK2wGLETKBW3PvgPWqT?si=abc"

    soundcloud = post_import(client, soundcloud_url, default_playlist["id"])
    assert soundcloud.status_code == 200, soundcloud.text
    sc_result = soundcloud.json()
    assert sc_result["status"] == "imported"
    assert sc_result["mode"] == "external"
    assert sc_result["added_to_playlist"] is True
    sc_track = sc_result["track"]
    assert sc_track["provider"] == "soundcloud"
    assert sc_track["is_external"] is True
    assert sc_track["title"] == "Flickermood"
    assert sc_track["artist"] == "Forss"
    assert sc_track["embed_url"] == SOUNDCLOUD_EMBED
    assert sc_track["embed_height"] == 166
    assert sc_track["audio_url"] is None
    assert sc_track["original_url"] == "https://soundcloud.com/forss/flickermood"
    assert sc_track["artwork_url"].startswith("https://i1.sndcdn.com/")

    spotify = post_import(client, spotify_url, default_playlist["id"])
    assert spotify.status_code == 200, spotify.text
    sp_result = spotify.json()
    assert sp_result["status"] == "imported"
    assert sp_result["mode"] == "external"
    assert sp_result["added_to_playlist"] is True
    sp_track = sp_result["track"]
    assert sp_track["provider"] == "spotify"
    assert sp_track["is_external"] is True
    assert sp_track["title"] == "Never Gonna Give You Up"
    assert sp_track["artist"] == "Unknown Artist"
    assert sp_track["embed_url"] == SPOTIFY_EMBED
    assert sp_track["embed_height"] == 152
    assert sp_track["audio_url"] is None
    assert sp_track["original_url"] == "https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT"

    playlist = client.get(f"/api/playlists/{default_playlist['id']}").json()
    assert [item["id"] for item in playlist["tracks"]] == [sc_track["id"], sp_track["id"]]
    assert len(client.get("/api/tracks").json()) == 2

    # Re-importing into another playlist reuses both library entries without duplicates.
    created = client.post("/api/playlists", json={"name": "Road Trip"})
    assert created.status_code == 201
    trip_id = created.json()["id"]
    sc_again = post_import(client, soundcloud_url, trip_id)
    assert sc_again.status_code == 200, sc_again.text
    assert sc_again.json()["status"] == "existing"
    assert sc_again.json()["mode"] == "external"
    assert sc_again.json()["added_to_playlist"] is True
    assert sc_again.json()["track"]["id"] == sc_track["id"]

    sp_again = post_import(client, spotify_url, trip_id)
    assert sp_again.status_code == 200, sp_again.text
    assert sp_again.json()["status"] == "existing"
    assert sp_again.json()["added_to_playlist"] is True
    assert sp_again.json()["track"]["id"] == sp_track["id"]

    trip = client.get(f"/api/playlists/{trip_id}").json()
    assert [item["id"] for item in trip["tracks"]] == [sc_track["id"], sp_track["id"]]
    assert len(client.get("/api/tracks").json()) == 2
    assert client.get(f"/api/playlists/{default_playlist['id']}").json()["track_count"] == 2

    # Re-importing the same track into the same playlist creates no duplicate entry.
    duplicate = post_import(client, soundcloud_url, default_playlist["id"])
    assert duplicate.status_code == 200, duplicate.text
    assert duplicate.json()["status"] == "existing"
    assert duplicate.json()["added_to_playlist"] is False
    assert client.get(f"/api/playlists/{default_playlist['id']}").json()["track_count"] == 2


def test_external_embed_refusals_and_unsupported_urls_are_clear(
    client: TestClient, app, default_playlist
) -> None:
    install_embed_importer(app)

    blocked = post_import(
        client,
        "https://www.youtube.com/watch?v=AAAAAAAAAAA",
        default_playlist["id"],
    )
    assert blocked.status_code == 422
    assert blocked.json()["code"] == "access_denied"
    assert blocked.json()["detail"].startswith("YouTube refused the request")
    assert client.get("/api/tracks").json() == []

    playlist_url = post_import(
        client,
        "https://www.youtube.com/playlist?list=PL1234567890",
        default_playlist["id"],
    )
    assert playlist_url.status_code == 422
    assert playlist_url.json()["code"] == "unsupported_url"
    assert "one YouTube video" in playlist_url.json()["detail"]

    spotify_album = post_import(
        client,
        "https://open.spotify.com/album/4cOdK2wGLETKBW3PvgPWqT",
        default_playlist["id"],
    )
    assert spotify_album.status_code == 422
    assert spotify_album.json()["code"] == "unsupported_url"
    assert "one Spotify track or episode" in spotify_album.json()["detail"]

    evil_embed = post_import(
        client,
        "https://www.youtube.com/watch?v=EVILVIDEO00",
        default_playlist["id"],
    )
    assert evil_embed.status_code == 422
    assert evil_embed.json()["code"] == "no_embed"
    assert client.get("/api/tracks").json() == []


def test_external_embed_provider_parsers(app, settings) -> None:
    mock_client = httpx.Client(transport=httpx.MockTransport(oembed_handler))
    importer = ExternalEmbedImporter(settings, client=mock_client)

    vimeo = importer.import_media("https://vimeo.com/76979871", urlsplit("https://vimeo.com/76979871"))
    assert vimeo.provider == "vimeo"
    assert vimeo.external_id == "76979871"
    assert vimeo.fallback_title == "The New Vimeo Player"
    assert vimeo.fallback_artist == "Vimeo"
    assert vimeo.fallback_duration == 62.0
    assert vimeo.embed_url == VIMEO_EMBED
    assert vimeo.embed_height == 270
    assert vimeo.source_url == "https://vimeo.com/76979871"

    sc_url = "https://soundcloud.com/forss/flickermood?si=abc"
    soundcloud = importer.import_media(sc_url, urlsplit(sc_url))
    assert soundcloud.provider == "soundcloud"
    assert soundcloud.external_id == "forss/flickermood"
    assert soundcloud.fallback_title == "Flickermood"
    assert soundcloud.fallback_artist == "Forss"
    assert soundcloud.embed_url == SOUNDCLOUD_EMBED
    assert soundcloud.embed_height == 166
    assert soundcloud.source_url == "https://soundcloud.com/forss/flickermood"
    assert soundcloud.artwork_url.startswith("https://i1.sndcdn.com/")

    spotify_url = "https://open.spotify.com/intl-de/track/4cOdK2wGLETKBW3PvgPWqT?si=abc"
    spotify = importer.import_media(spotify_url, urlsplit(spotify_url))
    assert spotify.provider == "spotify"
    assert spotify.external_id == "track:4cOdK2wGLETKBW3PvgPWqT"
    assert spotify.fallback_title == "Never Gonna Give You Up"
    assert spotify.fallback_artist == "Unknown Artist"
    assert spotify.embed_url == SPOTIFY_EMBED
    assert spotify.embed_height == 152
    assert spotify.source_url == "https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT"

    bad_soundcloud = "https://soundcloud.com/forss/sets"
    with pytest.raises(ImportFailure) as error:
        importer.import_media(bad_soundcloud, urlsplit(bad_soundcloud))
    assert error.value.code == "unsupported_url"
