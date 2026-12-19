"""Tests for library upload, streaming, playlists and persistence."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from audio_fixtures import TINY_PNG, make_mp3_bytes, make_wav_bytes


def upload(
    client: TestClient,
    filename: str,
    content: bytes,
    *,
    content_type: str = "audio/mpeg",
    playlist_id: str | None = None,
):
    data = {"playlist_id": playlist_id} if playlist_id else {}
    return client.post(
        "/api/tracks/upload",
        files={"file": (filename, content, content_type)},
        data=data,
    )


def stored_files(directory: Path) -> list[Path]:
    return [path for path in directory.rglob("*") if path.is_file()]


def test_default_playlist_exists_and_library_starts_empty(client: TestClient) -> None:
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}

    playlists = client.get("/api/playlists")
    assert playlists.status_code == 200
    data = playlists.json()
    assert len(data) == 1
    assert data[0]["name"] == "My Playlist"
    assert data[0]["track_count"] == 0
    assert data[0]["total_duration"] == 0
    assert client.get("/api/tracks").json() == []


def test_upload_extracts_metadata_streams_audio_and_persists(
    client: TestClient, app, settings, default_playlist, mp3_bytes
) -> None:
    response = upload(
        client,
        "My Song.mp3",
        mp3_bytes,
        playlist_id=default_playlist["id"],
    )
    assert response.status_code == 201, response.text
    track = response.json()

    assert track["title"] == "Test Song"
    assert track["artist"] == "Test Artist"
    assert track["album"] == "Test Album"
    assert track["duration"] == pytest.approx(3.127, abs=0.2)
    assert track["source_type"] == "upload"
    assert track["provider"] == "upload"
    assert track["is_external"] is False
    assert track["audio_url"] == f"/api/tracks/{track['id']}/audio"
    assert track["artwork_url"] == f"/api/tracks/{track['id']}/artwork"
    assert track["mime_type"] == "audio/mpeg"
    assert track["file_size"] == len(mp3_bytes)
    assert track["original_url"] is None
    assert isinstance(datetime.fromisoformat(track["date_added"]), datetime)
    # Internal file paths and the server data directory are not exposed.
    assert "audio_file" not in track and "artwork_file" not in track
    assert str(settings.data_dir) not in response.text

    # The original file is stored in an organised year/month directory, not in SQLite.
    assert stored_files(settings.music_dir)
    assert len(stored_files(settings.music_dir)) == 1
    assert settings.db_path.is_file()

    # The default playlist now contains the uploaded track.
    detail = client.get(f"/api/playlists/{default_playlist['id']}").json()
    assert [item["id"] for item in detail["tracks"]] == [track["id"]]
    assert detail["track_count"] == 1
    assert detail["total_duration"] == pytest.approx(track["duration"], abs=0.01)

    # Artwork.
    artwork = client.get(track["artwork_url"])
    assert artwork.status_code == 200
    assert artwork.headers["content-type"].startswith("image/png")
    assert artwork.content == TINY_PNG

    # Full audio stream with range support for seeking.
    audio_url = track["audio_url"]
    full = client.get(audio_url)
    assert full.status_code == 200
    assert full.headers["content-type"].startswith("audio/mpeg")
    assert full.headers["accept-ranges"] == "bytes"
    assert full.content == mp3_bytes

    first = client.get(audio_url, headers={"Range": "bytes=0-99"})
    assert first.status_code == 206
    assert first.headers["content-range"] == f"bytes 0-99/{len(mp3_bytes)}"
    assert first.headers["content-length"] == "100"
    assert first.content == mp3_bytes[:100]

    tail = client.get(audio_url, headers={"Range": "bytes=-50"})
    assert tail.status_code == 206
    assert tail.content == mp3_bytes[-50:]

    middle = client.get(audio_url, headers={"Range": "bytes=100-"})
    assert middle.status_code == 206
    assert middle.content == mp3_bytes[100:]

    bad = client.get(audio_url, headers={"Range": f"bytes={len(mp3_bytes) + 10}-"})
    assert bad.status_code == 416
    assert bad.headers["content-range"] == f"bytes */{len(mp3_bytes)}"

    multi = client.get(audio_url, headers={"Range": "bytes=0-1,4-5"})
    assert multi.status_code == 416

    # Restart the application with the same data directory.
    with TestClient(create_app(settings)) as restarted:
        tracks = restarted.get("/api/tracks").json()
        assert [item["id"] for item in tracks] == [track["id"]]
        assert tracks[0]["title"] == "Test Song"
        playlists = restarted.get("/api/playlists").json()
        assert len(playlists) == 1
        assert playlists[0]["name"] == "My Playlist"
        assert playlists[0]["track_count"] == 1
        restarted_audio = restarted.get(audio_url, headers={"Range": "bytes=-50"})
        assert restarted_audio.status_code == 206
        assert restarted_audio.content == mp3_bytes[-50:]
        assert restarted.get(track["artwork_url"]).content == TINY_PNG


def test_upload_validation_rejects_bad_files(client: TestClient, settings, wav_bytes) -> None:
    fake_html = upload(client, "fake.mp3", b"<html><body>not audio</body></html>")
    assert fake_html.status_code == 400
    assert fake_html.json()["code"] == "unsupported_format"

    broken_id3 = upload(client, "broken.mp3", b"ID3" + b"\x00" * 200)
    assert broken_id3.status_code == 400
    assert broken_id3.json()["code"] == "invalid_audio"

    wrong_extension = upload(
        client, "tone.txt", wav_bytes, content_type="text/plain"
    )
    assert wrong_extension.status_code == 400
    assert wrong_extension.json()["code"] == "unsupported_format"

    empty = upload(client, "empty.mp3", b"")
    assert empty.status_code == 400
    assert empty.json()["code"] == "empty_file"

    missing_file = client.post("/api/tracks/upload")
    assert missing_file.status_code == 422
    assert missing_file.json()["code"] == "validation_error"

    # Content decides the format: a WAV file named .mp3 is stored as WAV.
    renamed = upload(client, "Tone.mp3", wav_bytes, content_type="audio/mpeg")
    assert renamed.status_code == 201, renamed.text
    track = renamed.json()
    assert track["title"] == "Tone"
    assert track["artist"] == "Unknown Artist"
    assert track["mime_type"] == "audio/wav"
    assert track["duration"] == pytest.approx(0.3, abs=0.05)
    assert stored_files(settings.music_dir)[0].suffix == ".wav"

    # Only the valid upload is in the library.
    assert len(client.get("/api/tracks").json()) == 1


def test_upload_size_limit_and_playlist_validation(
    settings, wav_bytes, mp3_bytes
) -> None:
    small_settings = replace(
        settings,
        data_dir=settings.data_dir / "small-upload",
        max_upload_bytes=1000,
    )
    with TestClient(create_app(small_settings)) as small_client:
        playlist_id = small_client.get("/api/playlists").json()[0]["id"]
        too_big = upload(
            small_client, "big.wav", wav_bytes, playlist_id=playlist_id
        )
        assert too_big.status_code == 413
        assert too_big.json()["code"] == "file_too_large"
        assert small_client.get("/api/tracks").json() == []
        assert stored_files(small_settings.music_dir) == []
        assert stored_files(small_settings.tmp_dir) == []

        small_mp3 = make_mp3_bytes(tagged=False, frame_count=1)  # 417 bytes
        missing_playlist = upload(
            small_client, "ok.mp3", small_mp3, playlist_id="does-not-exist"
        )
        assert missing_playlist.status_code == 404
        assert missing_playlist.json()["code"] == "playlist_not_found"
        assert small_client.get("/api/tracks").json() == []
        assert stored_files(small_settings.music_dir) == []


def test_playlist_create_rename_reorder_remove_and_delete(
    client: TestClient, wav_bytes
) -> None:
    track_ids: list[str] = []
    for name in ("One.wav", "Two.wav", "Three.wav"):
        response = upload(client, name, make_wav_bytes(0.3, 330.0), content_type="audio/wav")
        assert response.status_code == 201, response.text
        track_ids.append(response.json()["id"])
    one, two, three = track_ids

    # Uploads without a playlist go to the library only.
    default = client.get("/api/playlists").json()[0]
    assert default["track_count"] == 0

    blank = client.post("/api/playlists", json={"name": "   "})
    assert blank.status_code == 422
    assert blank.json()["code"] == "validation_error"
    assert "cannot be empty" in blank.json()["detail"]

    created = client.post("/api/playlists", json={"name": "  Road Trip  "})
    assert created.status_code == 201
    playlist = created.json()
    assert playlist["name"] == "Road Trip"
    assert playlist["track_count"] == 0
    playlist_id = playlist["id"]

    for track_id in track_ids:
        added = client.post(
            f"/api/playlists/{playlist_id}/tracks", json={"track_id": track_id}
        )
        assert added.status_code == 200, added.text

    detail = client.get(f"/api/playlists/{playlist_id}").json()
    assert [track["title"] for track in detail["tracks"]] == ["One", "Two", "Three"]
    assert detail["track_count"] == 3
    assert detail["total_duration"] == pytest.approx(0.9, abs=0.1)

    duplicate = client.post(
        f"/api/playlists/{playlist_id}/tracks", json={"track_id": one}
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "already_in_playlist"

    reordered = client.put(
        f"/api/playlists/{playlist_id}/order", json={"track_ids": [three, one, two]}
    )
    assert reordered.status_code == 200
    assert [track["id"] for track in reordered.json()["tracks"]] == [three, one, two]

    invalid_order = client.put(
        f"/api/playlists/{playlist_id}/order", json={"track_ids": [three, one]}
    )
    assert invalid_order.status_code == 400
    assert invalid_order.json()["code"] == "invalid_order"

    duplicate_order = client.put(
        f"/api/playlists/{playlist_id}/order", json={"track_ids": [three, three, one]}
    )
    assert duplicate_order.status_code == 400

    unknown_track = client.post(
        f"/api/playlists/{playlist_id}/tracks", json={"track_id": "missing"}
    )
    assert unknown_track.status_code == 404
    assert unknown_track.json()["code"] == "track_not_found"

    removed = client.delete(f"/api/playlists/{playlist_id}/tracks/{one}")
    assert removed.status_code == 200
    assert [track["id"] for track in removed.json()["tracks"]] == [three, two]

    remove_again = client.delete(f"/api/playlists/{playlist_id}/tracks/{one}")
    assert remove_again.status_code == 404
    assert remove_again.json()["code"] == "track_not_in_playlist"

    # Re-adding puts the track at the end after positions were compacted.
    added_again = client.post(
        f"/api/playlists/{playlist_id}/tracks", json={"track_id": one}
    )
    assert [track["id"] for track in added_again.json()["tracks"]] == [three, two, one]

    renamed = client.patch(f"/api/playlists/{playlist_id}", json={"name": "Focus"})
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Focus"
    assert renamed.json()["track_count"] == 3

    assert client.delete(f"/api/playlists/{playlist_id}").status_code == 204
    assert client.get(f"/api/playlists/{playlist_id}").status_code == 404
    assert client.delete(f"/api/playlists/{playlist_id}").status_code == 404

    # Deleting a playlist does not delete library tracks.
    assert len(client.get("/api/tracks").json()) == 3

    default_id = default["id"]
    assert client.delete(f"/api/playlists/{default_id}").status_code == 204
    assert client.get("/api/playlists").json() == []


def test_delete_track_removes_files_and_playlist_entries(
    client: TestClient, settings, default_playlist, wav_bytes
) -> None:
    uploaded = upload(
        client,
        "Delete Me.wav",
        wav_bytes,
        content_type="audio/wav",
        playlist_id=default_playlist["id"],
    )
    assert uploaded.status_code == 201
    track = uploaded.json()
    audio_url = track["audio_url"]
    assert len(stored_files(settings.music_dir)) == 1
    assert client.get(audio_url).status_code == 200

    deleted = client.delete(f"/api/tracks/{track['id']}")
    assert deleted.status_code == 204
    assert client.get(f"/api/tracks/{track['id']}").status_code == 404
    assert client.get(audio_url).status_code == 404
    assert client.get(f"/api/tracks/{track['id']}/artwork").status_code == 404
    assert client.delete(f"/api/tracks/{track['id']}").status_code == 404

    assert stored_files(settings.music_dir) == []
    detail = client.get(f"/api/playlists/{default_playlist['id']}").json()
    assert detail["tracks"] == []
    assert detail["track_count"] == 0
