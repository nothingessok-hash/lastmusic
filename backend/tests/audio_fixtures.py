"""Small generated audio fixtures for tests and local smoke checks."""

from __future__ import annotations

import base64
import io
import math
import struct
import subprocess
import tempfile
import wave
from pathlib import Path

from mutagen.id3 import APIC, ID3, TALB, TIT2, TPE1

# A valid 1x1 PNG used as embedded cover art.
TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)

# MPEG-1 Layer III, 128 kbps, 44.1 kHz, stereo frame (417 bytes, silent payload).
_MP3_FRAME = b"\xff\xfb\x90\x00" + b"\x00" * 413


def make_wav_bytes(
    seconds: float = 1.0, frequency: float = 440.0, sample_rate: int = 22050
) -> bytes:
    """Return a mono 16-bit PCM WAV with a quiet sine tone."""
    frame_count = max(1, int(seconds * sample_rate))
    samples = bytearray()
    for index in range(frame_count):
        value = int(9000 * math.sin(2 * math.pi * frequency * index / sample_rate))
        samples.extend(struct.pack("<h", value))
    output = io.BytesIO()
    with wave.open(output, "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(bytes(samples))
    return output.getvalue()


def make_mp3_bytes(
    *,
    tagged: bool = True,
    frame_count: int = 120,
    title: str = "Test Song",
    artist: str = "Test Artist",
    album: str = "Test Album",
    with_artwork: bool = True,
) -> bytes:
    """Return a small silent MP3, optionally with ID3 tags and cover artwork."""
    audio = _MP3_FRAME * frame_count
    if not tagged:
        return audio
    tags = ID3()
    tags.add(TIT2(encoding=3, text=title))
    tags.add(TPE1(encoding=3, text=artist))
    tags.add(TALB(encoding=3, text=album))
    if with_artwork:
        tags.add(APIC(encoding=3, mime="image/png", type=3, desc="Cover", data=TINY_PNG))
    buffer = io.BytesIO()
    tags.save(buffer, v2_version=3)
    return buffer.getvalue() + audio


def make_mp4_bytes(
    *,
    with_audio: bool = True,
    duration: float = 1.0,
    title: str | None = None,
    artist: str | None = None,
    with_artwork: bool = False,
) -> bytes:
    """Generate a small real MP4 video, with or without audio and metadata tags."""
    import imageio_ffmpeg

    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    with tempfile.TemporaryDirectory() as temp_dir:
        output = Path(temp_dir) / "clip.mp4"
        command = [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c=blue:s=160x120:r=10:d={duration}",
        ]
        if with_audio:
            command += [
                "-f",
                "lavfi",
                "-i",
                f"sine=frequency=440:sample_rate=44100:duration={duration}",
            ]
        command += ["-shortest", "-c:v", "mpeg4"]
        if with_audio:
            command += ["-c:a", "aac", "-b:a", "128k"]
        else:
            command += ["-an"]
        command += ["-movflags", "+faststart", str(output)]
        subprocess.run(
            command,
            check=True,
            capture_output=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if title or artist or with_artwork:
            from mutagen.mp4 import MP4, MP4Cover

            tagged = MP4(output)
            if title:
                tagged["\xa9nam"] = [title]
            if artist:
                tagged["\xa9ART"] = [artist]
            if with_artwork:
                tagged["covr"] = [
                    MP4Cover(TINY_PNG, imageformat=MP4Cover.FORMAT_PNG)
                ]
            tagged.save()
        return output.read_bytes()
