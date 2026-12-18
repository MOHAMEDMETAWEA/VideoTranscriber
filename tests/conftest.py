"""Shared fixtures.

Real (tiny) videos are generated with ffmpeg so scanner/audio/ffprobe code
paths are exercised for real. Actual Whisper inference is faked (see
FakeWhisperModel) since no real model can be downloaded in CI/offline
environments - this still exercises 100% of our own pipeline code
(chunking, timestamp offsetting, output writing, database, master
transcript), just not faster-whisper's internal ML weights.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest


def _ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


requires_ffmpeg = pytest.mark.skipif(not _ffmpeg_available(), reason="ffmpeg/ffprobe not on PATH")


@pytest.fixture
def video_tree(tmp_path: Path) -> Path:
    """A realistic source tree: nested folders, spaces, parens, Arabic, a
    silent video, and a non-video file that must be ignored."""
    root = tmp_path / "source"
    (root / "Course A (2024)" / "Week 1").mkdir(parents=True)
    (root / "Course B" / "الأسبوع الأول").mkdir(parents=True)
    (root / "random_docs").mkdir(parents=True)

    if _ffmpeg_available():
        _make_tiny_video(root / "Course A (2024)" / "Week 1" / "lesson01.mp4", duration=2, freq=440)
        _make_tiny_video(root / "Course B" / "الأسبوع الأول" / "lesson (intro).mkv", duration=2, freq=220)
        _make_silent_video(root / "Course A (2024)" / "silent_video.mp4", duration=1)
    else:  # pragma: no cover - CI without ffmpeg
        for p in [
            root / "Course A (2024)" / "Week 1" / "lesson01.mp4",
            root / "Course B" / "الأسبوع الأول" / "lesson (intro).mkv",
        ]:
            p.write_bytes(b"not a real video")

    (root / "random_docs" / "notes.txt").write_text("not a video", encoding="utf-8")
    return root


def _make_tiny_video(path: Path, duration: int, freq: int) -> None:
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "lavfi", "-i", f"color=c=blue:s=64x64:d={duration}:r=5",
            "-f", "lavfi", "-i", f"sine=frequency={freq}:duration={duration}",
            "-c:v", "libx264", "-c:a", "aac", "-shortest", str(path),
        ],
        check=True,
    )


def _make_silent_video(path: Path, duration: int) -> None:
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "lavfi", "-i", f"color=c=green:s=64x64:d={duration}:r=5",
            "-an", str(path),
        ],
        check=True,
    )


class _FakeInfo:
    def __init__(self, language="en", language_probability=0.99):
        self.language = language
        self.language_probability = language_probability


class _FakeSegment:
    def __init__(self, start, end, text):
        self.start = start
        self.end = end
        self.text = text
        self.words = None


class FakeWhisperModel:
    """Stand-in for faster_whisper.WhisperModel with the same call shape."""

    def __init__(self, model_name, device="cpu", compute_type="int8"):
        self.model_name = model_name
        self.device = device
        self.compute_type = compute_type

    def transcribe(self, audio_path, **kwargs):
        segments = [
            _FakeSegment(0.0, 1.0, "hello world"),
            _FakeSegment(1.0, 2.0, "this is a fake transcript"),
        ]
        return iter(segments), _FakeInfo()


class FakeBatchedInferencePipeline:
    """Stand-in for faster_whisper.BatchedInferencePipeline."""

    def __init__(self, model):
        self.model = model

    def transcribe(self, audio_path, **kwargs):
        return self.model.transcribe(audio_path, **kwargs)


@pytest.fixture
def fake_whisper(monkeypatch):
    """Patch faster_whisper.WhisperModel and BatchedInferencePipeline globally for test."""
    import faster_whisper

    monkeypatch.setattr(faster_whisper, "WhisperModel", FakeWhisperModel)
    monkeypatch.setattr(faster_whisper, "BatchedInferencePipeline", FakeBatchedInferencePipeline)
    return FakeWhisperModel
