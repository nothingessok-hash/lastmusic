"""Tests for the universal link importer: preview recognition, formats and discovery."""

from __future__ import annotations

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.services.importer.formats import extract_page_media, identify_header
from audio_fixtures import TINY_PNG, make_mp3_bytes, make_mp4_bytes
from test_importer import (
    YOUTUBE_EMBED,
    archive_payload,
    install_archive_importer,
    install_embed_importer,
    post_import,
    start_import_job,
    wait_for_job,
)


def post_preview(client: TestClient, url: str):
    return client.post("/api/import/preview", json={"url": url})


def stored_files(directory) -> list:
    return [path for path in directory.rglob("*") if path.is_file()]


# ---------------------------------------------------------------------------
# Format recognition helpers
# ---------------------------------------------------------------------------


def test_identify_header_handles_more_formats_and_odd_content_types() -> None:
    mp3 = make_mp3_bytes(tagged=False)
    assert identify_header(mp3[:32], "application/x-made-up").key == "mp3"
    assert identify_header(mp3[:32], "application/x-made-up").handling == "store"

    aiff = b"FORM\x00\x00\x00\x20AIFF" + b"\x00" * 20
    info = identify_header(aiff, "application/octet-stream")
    assert (info.key, info.kind, info.handling) == ("aiff", "audio", "convert")

    asf = bytes.fromhex("3026b2758e66cf11") + b"\x00" * 24
    wma = identify_header(asf, "application/octet-stream", "song.wma")
    assert (wma.key, wma.kind, wma.handling) == ("wma", "audio", "convert")
    wmv = identify_header(asf, "application/octet-stream", "clip.wmv")
    assert (wmv.key, wmv.kind, wmv.handling) == ("wmv", "video", "convert")

    midi = identify_header(b"MThd\x00\x00\x00\x06" + b"\x00" * 10, "audio/midi")
    assert midi.kind == "unsupported" and midi.handling == "unsupported"
    assert "MIDI" in midi.label

    ogg_video = identify_header(b"OggS" + b"\x00" * 24, "video/ogg", "clip.ogv")
    assert (ogg_video.key, ogg_video.kind, ogg_video.handling) == ("ogv", "video", "convert")

    hls = identify_header(b"#EXTM3U\n#EXTINF:1,\n", "text/plain")
    assert hls.code == "streaming_not_supported"


def test_extract_page_media_finds_plain_media_urls_only() -> None:
    meta = extract_page_media(
        '<html><head><meta property="og:title" content="Page Song">'
        '<meta property="og:audio" content="/media/song.mp3"></head></html>',
        "https://example.com/listen",
    )
    assert meta is not None
    assert meta.url == "https://example.com/media/song.mp3"
    assert meta.title == "Page Song"

    audio = extract_page_media(
        '<audio controls src="https://cdn.example.com/track.ogg"></audio>',
        "https://example.com/page",
    )
    assert audio is not None and audio.url == "https://cdn.example.com/track.ogg"

    video = extract_page_media(
        '<video><source src="movie.mp4" type="video/mp4"></video>',
        "https://example.com/watch",
    )
    assert video is not None and video.url == "https://example.com/movie.mp4"

    assert extract_page_media('<audio src="javascript:alert(1)"></audio>', "https://example.com") is None
    assert extract_page_media("<html><body>No media here</body></html>", "https://example.com") is None


# ---------------------------------------------------------------------------
# Preview and import workflow
# ---------------------------------------------------------------------------


def test_preview_recognises_unfamiliar_extension_and_reports_metadata(
    client: TestClient, settings, default_playlist, media_server, mp3_bytes, wav_bytes
) -> None:
    media_server.add(
        "/download",
        mp3_bytes,
        "application/octet-stream",
        headers={"Content-Disposition": 'attachment; filename="Mystery Blob.weird"'},
    )
    media_server.add("/odd-type", wav_bytes, "application/x-custom-type")
    url = media_server.base_url + "/download?id=42"

    response = post_preview(client, url)
    assert response.status_code == 200, response.text
    preview = response.json()
    assert preview["url"] == url
    assert preview["provider"] == "direct"
    assert preview["provider_label"] == "Direct file link"
    assert preview["source_host"] == "127.0.0.1"
    assert preview["filename"] == "Mystery Blob.weird"
    assert preview["content_type"] == "application/octet-stream"
    assert preview["format"] == "mp3"
    assert preview["format_label"] == "MP3 audio"
    assert preview["kind"] == "audio"
    assert preview["compatibility"] == "direct"
    assert preview["compatible"] is True
    assert preview["size_bytes"] == len(mp3_bytes)
    assert preview["title"] == "Test Song"
    assert preview["artist"] == "Test Artist"
    assert preview["album"] == "Test Album"
    assert preview["already_in_library"] is False
    assert preview["redirected"] is False

    odd = post_preview(client, media_server.base_url + "/odd-type")
    assert odd.status_code == 200, odd.text
    odd_body = odd.json()
    assert odd_body["format"] == "wav"
    assert odd_body["format_label"] == "WAV audio"
    assert odd_body["compatibility"] == "direct"
    assert odd_body["compatible"] is True

    # A preview does not download anything or change the library.
    assert client.get("/api/tracks").json() == []
    assert stored_files(settings.music_dir) == []

    job_id = start_import_job(client, url, default_playlist["id"])
    job = wait_for_job(client, job_id)
    assert job["status"] == "completed", job
    track = job["result"]["track"]
    assert track["title"] == "Test Song"
    assert track["artist"] == "Test Artist"
    assert track["mime_type"] == "audio/mpeg"
    assert track["original_url"] == url
    assert stored_files(settings.music_dir)[0].suffix == ".mp3"

    duplicate = post_preview(client, url)
    assert duplicate.status_code == 200
    duplicate_body = duplicate.json()
    assert duplicate_body["already_in_library"] is True
    assert duplicate_body["existing_track_id"] == track["id"]


def test_preview_handles_redirects_and_shows_resolved_link(
    client: TestClient, default_playlist, media_server, mp3_bytes
) -> None:
    media_server.add("/go", b"", "text/plain", status=302, headers={"Location": "/final/clip.mp3"})
    media_server.add("/final/clip.mp3", mp3_bytes, "audio/mpeg")

    response = post_preview(client, media_server.base_url + "/go")
    assert response.status_code == 200, response.text
    preview = response.json()
    assert preview["compatible"] is True
    assert preview["redirected"] is True
    assert preview["final_url"] == media_server.base_url + "/final/clip.mp3"
    assert preview["source_url"] == media_server.base_url + "/go"
    assert preview["filename"] == "clip.mp3"
    assert preview["format"] == "mp3"
    assert preview["compatibility"] == "direct"

    imported = post_import(client, media_server.base_url + "/go", default_playlist["id"])
    assert imported.status_code == 200, imported.text
    assert imported.json()["track"]["title"] == "Test Song"


def test_preview_video_with_unfamiliar_extension_converts_to_mp3(
    client: TestClient, settings, default_playlist, media_server
) -> None:
    mp4 = make_mp4_bytes(with_audio=True, title="Video Song", artist="Video Artist")
    media_server.add(
        "/media/Movie.weird",
        mp4,
        "application/octet-stream",
        headers={"Content-Disposition": 'attachment; filename="Movie Clip.weird"'},
    )
    url = media_server.base_url + "/media/Movie.weird"

    response = post_preview(client, url)
    assert response.status_code == 200, response.text
    preview = response.json()
    assert preview["filename"] == "Movie Clip.weird"
    assert preview["format"] == "mp4"
    assert preview["format_label"] == "MP4/MOV video"
    assert preview["kind"] == "video"
    assert preview["compatibility"] == "convert_to_mp3"
    assert preview["compatible"] is True
    assert "MP3" in preview["action_label"]
    assert preview["title"] == "Movie Clip"

    job_id = start_import_job(client, url, default_playlist["id"])
    job = wait_for_job(client, job_id)
    assert job["status"] == "completed", job
    stage_keys = [stage["key"] for stage in job["stages"]]
    assert "extracting" in stage_keys and "converting" in stage_keys
    track = job["result"]["track"]
    assert track["title"] == "Video Song"
    assert track["artist"] == "Video Artist"
    assert track["mime_type"] == "audio/mpeg"
    assert stored_files(settings.music_dir)[0].suffix == ".mp3"
    assert stored_files(settings.tmp_dir) == []

    duplicate = post_preview(client, url)
    assert duplicate.json()["already_in_library"] is True


def test_preview_explains_unsupported_formats(
    client: TestClient, settings, default_playlist, media_server
) -> None:
    media_server.add("/file.pdf", b"%PDF-1.4 fake", "application/pdf")
    media_server.add("/pic.png", TINY_PNG, "image/png")
    media_server.add("/archive.zip", b"PK\x03\x04" + b"\x00" * 50, "application/zip")
    media_server.add("/note.txt", b"just some text", "text/plain")
    media_server.add("/midi.mid", b"MThd\x00\x00\x00\x06" + b"\x00" * 10, "audio/midi")
    media_server.add("/page", b"<html><body>Hello</body></html>", "text/html; charset=utf-8")
    media_server.add("/fake.mp3", b"<html><body>not audio</body></html>", "audio/mpeg")
    media_server.add(
        "/stream.m3u8", b"#EXTM3U\n#EXTINF:1,\n", "application/vnd.apple.mpegurl"
    )

    cases = [
        ("/file.pdf", "PDF"),
        ("/pic.png", "PNG image"),
        ("/archive.zip", "ZIP"),
        ("/note.txt", "Text"),
        ("/midi.mid", "MIDI"),
        ("/page", "web page"),
        ("/fake.mp3", "did not return a supported audio or video file"),
        ("/stream.m3u8", "streaming playlist"),
    ]
    for path, text in cases:
        response = post_preview(client, media_server.base_url + path)
        assert response.status_code == 200, (path, response.text)
        body = response.json()
        assert body["compatible"] is False, (path, body)
        assert body["compatibility"] == "unsupported", (path, body)
        assert body["action_label"] == "Cannot import", (path, body)
        assert body["reason"], (path, body)
        assert text.lower() in body["reason"].lower(), (path, body)

    pdf = post_import(client, media_server.base_url + "/file.pdf", default_playlist["id"])
    assert pdf.status_code == 422
    assert pdf.json()["code"] == "not_audio"
    assert "PDF" in pdf.json()["detail"]

    midi = post_import(client, media_server.base_url + "/midi.mid", default_playlist["id"])
    assert midi.status_code == 422
    assert midi.json()["code"] == "not_audio"
    assert "MIDI" in midi.json()["detail"]

    stream = post_import(client, media_server.base_url + "/stream.m3u8", default_playlist["id"])
    assert stream.status_code == 422
    assert stream.json()["code"] == "streaming_not_supported"

    assert client.get("/api/tracks").json() == []
    assert stored_files(settings.music_dir) == []
    assert stored_files(settings.tmp_dir) == []


def test_preview_finds_media_on_web_page_and_imports_it(
    client: TestClient, default_playlist, media_server, wav_bytes
) -> None:
    media_server.add("/song.wav", wav_bytes, "audio/wav")
    page = (
        "<html><head><title>Fallback Title</title>"
        '<meta property="og:title" content="Page Song">'
        '<meta property="og:audio" content="/song.wav">'
        "</head><body><p>Listen to this track.</p></body></html>"
    )
    media_server.add("/listen", page.encode("utf-8"), "text/html; charset=utf-8")
    page_url = media_server.base_url + "/listen"

    response = post_preview(client, page_url)
    assert response.status_code == 200, response.text
    preview = response.json()
    assert preview["compatible"] is True
    assert preview["compatibility"] == "direct"
    assert preview["format"] == "wav"
    assert preview["filename"] == "song.wav"
    assert preview["title"] == "Page Song"
    assert preview["source_url"] == media_server.base_url + "/song.wav"
    assert preview["kind"] == "audio"

    job_id = start_import_job(client, page_url, default_playlist["id"])
    job = wait_for_job(client, job_id)
    assert job["status"] == "completed", job
    track = job["result"]["track"]
    assert track["title"] == "Page Song"
    assert track["original_url"] == media_server.base_url + "/song.wav"
    assert track["mime_type"] == "audio/wav"

    again = post_preview(client, page_url)
    assert again.status_code == 200
    assert again.json()["already_in_library"] is True
    assert again.json()["existing_track_id"] == track["id"]


def test_preview_file_too_large_is_explained_and_import_still_fails(
    settings, media_server, wav_bytes
) -> None:
    media_server.add("/big.wav", wav_bytes, "audio/wav")
    small_settings = replace(
        settings,
        data_dir=settings.data_dir / "preview-too-large",
        max_import_bytes=1000,
    )
    with TestClient(create_app(small_settings)) as small_client:
        playlist_id = small_client.get("/api/playlists").json()[0]["id"]
        url = media_server.base_url + "/big.wav"
        preview = post_preview(small_client, url)
        assert preview.status_code == 200, preview.text
        body = preview.json()
        assert body["compatible"] is False
        assert body["compatibility"] == "unsupported"
        assert "larger than" in body["reason"]
        assert body["size_bytes"] == len(wav_bytes)

        imported = post_import(small_client, url, playlist_id)
        assert imported.status_code == 413
        assert imported.json()["code"] == "file_too_large"
        assert small_client.get("/api/tracks").json() == []
        assert stored_files(small_settings.tmp_dir) == []


# ---------------------------------------------------------------------------
# Internet Archive and external embeds
# ---------------------------------------------------------------------------


def test_preview_internet_archive_audio_and_video_without_downloading(
    client: TestClient, app, default_playlist, wav_bytes
) -> None:
    mp4 = make_mp4_bytes(with_audio=True)
    audio_payload = archive_payload(
        "audio-item",
        title="Preview Album",
        licenseurl="https://creativecommons.org/licenses/by/4.0/",
    )
    audio_payload["files"] = [
        {
            "name": "preview.wav",
            "format": "WAVE",
            "size": str(len(wav_bytes)),
            "length": "0.3",
        }
    ]
    video_payload = archive_payload(
        "video-item",
        title="Video Item",
        creator="Video Creator",
        licenseurl="https://creativecommons.org/licenses/by/4.0/",
    )
    video_payload["files"] = [
        {
            "name": "clip.mp4",
            "format": "MPEG4",
            "size": str(len(mp4)),
            "length": "1.0",
        }
    ]
    calls: list[str] = []
    install_archive_importer(
        app, {"audio-item": audio_payload, "video-item": video_payload}, mp4, calls
    )

    audio = post_preview(client, "https://archive.org/details/audio-item")
    assert audio.status_code == 200, audio.text
    audio_body = audio.json()
    assert audio_body["provider"] == "internet_archive"
    assert audio_body["provider_label"] == "Internet Archive"
    assert audio_body["filename"] == "preview.wav"
    assert audio_body["format"] == "wav"
    assert audio_body["kind"] == "audio"
    assert audio_body["compatibility"] == "direct"
    assert audio_body["compatible"] is True
    assert audio_body["title"] == "Preview Album"
    assert audio_body["artist"] == "Archive Artist"
    assert audio_body["license_url"] == "https://creativecommons.org/licenses/by/4.0/"
    assert audio_body["size_bytes"] == len(wav_bytes)

    video = post_preview(client, "https://archive.org/details/video-item")
    assert video.status_code == 200, video.text
    video_body = video.json()
    assert video_body["filename"] == "clip.mp4"
    assert video_body["format"] == "mp4"
    assert video_body["kind"] == "video"
    assert video_body["compatibility"] == "convert_to_mp3"
    assert video_body["title"] == "Video Item"
    assert video_body["artist"] == "Video Creator"
    assert calls == []

    imported = post_import(
        client, "https://archive.org/details/video-item", default_playlist["id"]
    )
    assert imported.status_code == 200, imported.text
    track = imported.json()["track"]
    assert track["provider"] == "internet_archive"
    assert track["title"] == "Video Item"
    assert track["artist"] == "Video Creator"
    assert track["mime_type"] == "audio/mpeg"
    assert track["duration"] == pytest.approx(1.0, abs=0.35)
    assert calls == ["https://archive.org/download/video-item/clip.mp4"]

    after = post_preview(client, "https://archive.org/details/video-item")
    assert after.json()["already_in_library"] is True
    assert after.json()["existing_track_id"] == track["id"]


def test_preview_external_embed_offers_embed_without_downloading(
    client: TestClient, app, default_playlist
) -> None:
    install_embed_importer(app)
    youtube_url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=42"

    response = post_preview(client, youtube_url)
    assert response.status_code == 200, response.text
    preview = response.json()
    assert preview["provider"] == "youtube"
    assert preview["provider_label"] == "YouTube"
    assert preview["kind"] == "external"
    assert preview["compatibility"] == "external_embed"
    assert preview["compatible"] is True
    assert preview["action_label"] == "Add as external playlist entry"
    assert preview["title"] == "Embed Song"
    assert preview["artist"] == "Embed Artist"
    assert preview["artwork_url"].startswith("https://i.ytimg.com/")
    assert "does not permit audio downloads" in preview["reason"]
    offer = preview["external_offer"]
    assert offer is not None
    assert offer["embed_url"] == YOUTUBE_EMBED
    assert offer["title"] == "Embed Song"
    assert client.get("/api/tracks").json() == []

    confirmed = client.post(
        "/api/import/external",
        json={"url": youtube_url, "playlist_id": default_playlist["id"]},
    )
    assert confirmed.status_code == 200, confirmed.text
    track = confirmed.json()["track"]
    assert track["is_external"] is True

    again = post_preview(client, youtube_url)
    assert again.status_code == 200
    again_body = again.json()
    assert again_body["already_in_library"] is True
    assert again_body["existing_track_id"] == track["id"]
