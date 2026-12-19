"""Tests for direct video extraction, MP3 conversion and background import jobs."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from audio_fixtures import TINY_PNG, make_mp4_bytes
from test_importer import post_import, start_import_job, wait_for_job


def stored_files(directory: Path) -> list[Path]:
    return [path for path in directory.rglob("*") if path.is_file()]


def test_direct_mp4_import_extracts_audio_to_mp3(
    client: TestClient, settings, default_playlist, media_server
) -> None:
    mp4 = make_mp4_bytes(with_audio=True)
    assert mp4[4:8] == b"ftyp"
    media_server.add("/media/clip.mp4", mp4, "video/mp4")
    url = media_server.base_url + "/media/clip.mp4"

    response = post_import(client, url, default_playlist["id"])
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] == "imported"
    assert result["mode"] == "downloaded"
    assert result["added_to_playlist"] is True
    assert "saved as an MP3 file" in result["message"]

    track = result["track"]
    assert track["title"] == "clip"
    assert track["artist"] == "Unknown Artist"
    assert track["provider"] == "direct"
    assert track["source_type"] == "import"
    assert track["is_external"] is False
    assert track["mime_type"] == "audio/mpeg"
    assert track["original_url"] == url
    assert track["duration"] == pytest.approx(1.0, abs=0.35)
    assert track["artwork_url"] is None
    assert "audio_file" not in track

    stored = client.get(track["audio_url"])
    assert stored.status_code == 200
    assert stored.headers["content-type"].startswith("audio/mpeg")
    assert len(stored.content) > 1000
    assert stored.content.startswith(b"ID3") or stored.content[0] == 0xFF

    ranged = client.get(track["audio_url"], headers={"Range": "bytes=0-99"})
    assert ranged.status_code == 206
    assert len(ranged.content) == 100

    music_files = stored_files(settings.music_dir)
    assert len(music_files) == 1
    assert music_files[0].suffix == ".mp3"
    assert stored_files(settings.tmp_dir) == []
    assert len(client.get("/api/tracks").json()) == 1
    playlist = client.get(f"/api/playlists/{default_playlist['id']}").json()
    assert [item["id"] for item in playlist["tracks"]] == [track["id"]]


def test_direct_mp4_import_preserves_tags_and_cover_artwork(
    client: TestClient, settings, default_playlist, media_server
) -> None:
    mp4 = make_mp4_bytes(
        with_audio=True,
        title="Cover Clip",
        artist="Cover Artist",
        with_artwork=True,
    )
    media_server.add("/cover.mp4", mp4, "video/mp4")
    response = post_import(
        client, media_server.base_url + "/cover.mp4", default_playlist["id"]
    )
    assert response.status_code == 200, response.text
    track = response.json()["track"]
    assert track["title"] == "Cover Clip"
    assert track["artist"] == "Cover Artist"
    assert track["mime_type"] == "audio/mpeg"
    assert track["artwork_url"] == f"/api/tracks/{track['id']}/artwork"
    assert track["duration"] == pytest.approx(1.0, abs=0.35)

    artwork = client.get(track["artwork_url"])
    assert artwork.status_code == 200
    assert artwork.headers["content-type"].startswith("image/png")
    assert artwork.content == TINY_PNG
    assert stored_files(settings.tmp_dir) == []
    assert len(stored_files(settings.music_dir)) == 1


def test_direct_video_without_audio_and_corrupt_video_fail_cleanly(
    client: TestClient, settings, default_playlist, media_server
) -> None:
    media_server.add("/silent.mp4", make_mp4_bytes(with_audio=False), "video/mp4")
    broken = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 200
    media_server.add("/broken.mp4", broken, "video/mp4")

    cases = [
        ("/silent.mp4", "no audio track"),
        ("/broken.mp4", "could not be read or converted"),
    ]
    for path, text in cases:
        response = post_import(
            client, media_server.base_url + path, default_playlist["id"]
        )
        assert response.status_code == 422, (path, response.text)
        body = response.json()
        assert body["code"] == "audio_extraction_failed", (path, body)
        assert text in body["detail"].lower(), (path, body)

    assert client.get("/api/tracks").json() == []
    playlist = client.get(f"/api/playlists/{default_playlist['id']}").json()
    assert playlist["tracks"] == []
    assert stored_files(settings.music_dir) == []
    assert stored_files(settings.tmp_dir) == []


def test_progress_callback_reports_real_download_percent(
    client: TestClient, app, default_playlist, media_server, mp3_bytes
) -> None:
    media_server.add("/percent.mp3", mp3_bytes, "audio/mpeg")
    events: list[tuple[str, str, int | None]] = []

    def record(stage: str, message: str, percent: int | None) -> None:
        events.append((stage, message, percent))

    outcome = app.state.ctx.import_service.start_import(
        media_server.base_url + "/percent.mp3", default_playlist["id"], progress=record
    )
    assert outcome.status == "imported"
    keys = [stage for stage, _message, _percent in events]
    assert keys == [
        "analyzing",
        "metadata",
        "permissions",
        "downloading",
        "downloading",
        "downloading",
        "saving",
        "playlist",
    ]
    downloading = [
        (message, percent) for stage, message, percent in events if stage == "downloading"
    ]
    assert downloading[0][1] == 0
    assert downloading[-1] == ("Download complete.", 100)
    percents = [percent for _message, percent in downloading if percent is not None]
    assert percents == sorted(percents)
    assert percents[-1] == 100
    assert all(0 <= value <= 100 for value in percents)


def test_async_job_imports_mp4_and_reports_all_stages(
    client: TestClient, settings, default_playlist, media_server
) -> None:
    media_server.add("/job.mp4", make_mp4_bytes(with_audio=True), "video/mp4")
    job_id = start_import_job(
        client, media_server.base_url + "/job.mp4", default_playlist["id"]
    )
    job = wait_for_job(client, job_id)

    assert job["id"] == job_id
    assert job["status"] == "completed", job
    assert job["error"] is None
    assert job["error_code"] is None
    assert job["external_offer"] is None
    assert job["percent"] is None
    assert [stage["key"] for stage in job["stages"]] == [
        "analyzing",
        "metadata",
        "permissions",
        "downloading",
        "extracting",
        "converting",
        "saving",
        "playlist",
        "completed",
    ]
    assert all(stage["status"] == "done" for stage in job["stages"])
    assert all(stage["label"] for stage in job["stages"])
    assert all(stage["message"] for stage in job["stages"])
    assert job["stages"][-1]["label"] == "Completed"

    result = job["result"]
    assert result["status"] == "imported"
    assert result["mode"] == "downloaded"
    assert result["track"]["mime_type"] == "audio/mpeg"
    assert result["track"]["title"] == "job"
    assert result["track"]["duration"] == pytest.approx(1.0, abs=0.35)

    playlist = client.get(f"/api/playlists/{default_playlist['id']}").json()
    assert [item["id"] for item in playlist["tracks"]] == [result["track"]["id"]]
    assert stored_files(settings.tmp_dir) == []
    assert len(client.get("/api/tracks").json()) == 1


def test_async_job_failure_reports_failed_stage_and_error(
    client: TestClient, settings, default_playlist, media_server
) -> None:
    media_server.add("/no-audio.mp4", make_mp4_bytes(with_audio=False), "video/mp4")
    job_id = start_import_job(
        client, media_server.base_url + "/no-audio.mp4", default_playlist["id"]
    )
    job = wait_for_job(client, job_id)

    assert job["status"] == "failed"
    assert job["error_code"] == "audio_extraction_failed"
    assert "no audio track" in job["error"].lower()
    assert job["message"] == job["error"]
    assert job["result"] is None
    assert job["external_offer"] is None
    stages = job["stages"]
    assert stages[-1]["key"] == "converting"
    assert stages[-1]["status"] == "failed"
    assert stages[-1]["message"] == job["error"]
    assert all(stage["status"] == "done" for stage in stages[:-1])
    assert "completed" not in [stage["key"] for stage in stages]
    assert client.get("/api/tracks").json() == []
    assert stored_files(settings.music_dir) == []
    assert stored_files(settings.tmp_dir) == []


def test_job_creation_validates_url_playlist_and_unknown_job(
    client: TestClient, default_playlist
) -> None:
    bad_url = client.post(
        "/api/import/jobs",
        json={"url": "not a url", "playlist_id": default_playlist["id"]},
    )
    assert bad_url.status_code == 400
    assert bad_url.json()["code"] == "invalid_url"

    missing_playlist = client.post(
        "/api/import/jobs",
        json={"url": "https://example.com/song.mp3", "playlist_id": "missing"},
    )
    assert missing_playlist.status_code == 404
    assert missing_playlist.json()["code"] == "playlist_not_found"

    unknown = client.get("/api/import/jobs/does-not-exist")
    assert unknown.status_code == 404
    assert unknown.json()["code"] == "import_job_not_found"


def test_duplicate_direct_import_reuses_existing_track(
    client: TestClient, settings, default_playlist, media_server, mp3_bytes
) -> None:
    media_server.add("/same.mp3", mp3_bytes, "audio/mpeg")
    base = media_server.base_url + "/same.mp3"

    first = post_import(client, base, default_playlist["id"])
    assert first.status_code == 200, first.text
    first_track = first.json()["track"]
    assert first.json()["status"] == "imported"

    # A URL fragment is ignored for duplicate checks; the file is not downloaded again.
    second = post_import(client, base + "#again", default_playlist["id"])
    assert second.status_code == 200, second.text
    second_body = second.json()
    assert second_body["status"] == "existing"
    assert second_body["mode"] == "downloaded"
    assert second_body["added_to_playlist"] is False
    assert second_body["track"]["id"] == first_track["id"]
    assert "not downloaded again" in second_body["message"]
    assert len(media_server.requests) == 1
    assert len(client.get("/api/tracks").json()) == 1
    assert len(stored_files(settings.music_dir)) == 1
    assert client.get(first_track["audio_url"]).content == mp3_bytes

    created = client.post("/api/playlists", json={"name": "Second"})
    assert created.status_code == 201
    other_id = created.json()["id"]
    third = post_import(client, base, other_id)
    assert third.status_code == 200, third.text
    assert third.json()["status"] == "existing"
    assert third.json()["added_to_playlist"] is True
    assert third.json()["track"]["id"] == first_track["id"]
    assert len(media_server.requests) == 1
    assert len(client.get("/api/tracks").json()) == 1
    assert client.get(f"/api/playlists/{other_id}").json()["track_count"] == 1
