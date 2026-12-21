from __future__ import annotations

from pathlib import Path

import pytest

from src.models import TranscriptionConfig, VideoFile
from src.transcriber import Transcriber, TranscriptionError, _RetryOnCpu
from tests.conftest import requires_ffmpeg


@requires_ffmpeg
def test_missing_audio_stream_raises_clear_error(tmp_path: Path, monkeypatch):
    import subprocess
    silent = tmp_path / "silent.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=black:s=32x32:d=1:r=2",
         "-an", str(silent)],
        check=True,
    )
    video = VideoFile(silent, "silent.mp4", 1, 1.0)
    t = Transcriber(TranscriptionConfig(model="tiny"), device="cpu", compute_type="int8")
    t._model = object()  # bypass real model load; error happens before model is used

    with pytest.raises(TranscriptionError, match="No audio stream"):
        t.transcribe(video)


@requires_ffmpeg
def test_corrupted_file_raises_clear_error(tmp_path: Path):
    fake = tmp_path / "corrupted.mp4"
    fake.write_bytes(b"this is definitely not a real video file, just garbage bytes")
    video = VideoFile(fake, "corrupted.mp4", fake.stat().st_size, 1.0)
    t = Transcriber(TranscriptionConfig(model="tiny"), device="cpu", compute_type="int8")
    t._model = object()

    with pytest.raises(TranscriptionError):
        t.transcribe(video)


def test_oom_like_error_produces_clear_gpu_message(monkeypatch, tmp_path: Path):
    """Simulates a CUDA OOM during transcription: must raise a clear,
    actionable TranscriptionError rather than crash uncontrolled or
    silently produce partial/bad output."""
    import subprocess
    import shutil
    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg not available")

    clip = tmp_path / "clip.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=blue:s=32x32:d=1:r=2",
         "-f", "lavfi", "-i", "sine=frequency=440:duration=1", "-c:v", "libx264", "-c:a", "aac",
         "-shortest", str(clip)],
        check=True,
    )

    class OOMModel:
        def transcribe(self, audio_path, **kw):
            raise RuntimeError("CUDA out of memory. Tried to allocate 2.00 GiB")

    video = VideoFile(clip, "clip.mp4", clip.stat().st_size, 1.0)
    t = Transcriber(TranscriptionConfig(model="small"), device="cuda", compute_type="float16")
    t._model = OOMModel()

    # The first OOM no longer fails the video: it downgrades the run to CPU and
    # asks to be retried, which is what the CLI does. Reloading is stubbed so
    # the test does not need a real model.
    def fake_reload():
        t.device, t.compute_type = "cpu", "int8"

    monkeypatch.setattr(t, "_reload_on_cpu", fake_reload)

    with pytest.raises(_RetryOnCpu):
        t.transcribe(video)
    assert t.device == "cpu"


def test_second_oom_after_cpu_fallback_raises_clear_error(monkeypatch, tmp_path: Path):
    """If it still runs out of memory after the CPU downgrade, the error must
    be explicit rather than a silent partial transcript."""
    import subprocess
    import shutil
    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg not available")

    clip = tmp_path / "clip.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=blue:s=32x32:d=1:r=2",
         "-f", "lavfi", "-i", "sine=frequency=440:duration=1", "-c:v", "libx264", "-c:a", "aac",
         "-shortest", str(clip)],
        check=True,
    )

    class OOMModel:
        def transcribe(self, audio_path, **kw):
            raise RuntimeError("CUDA out of memory. Tried to allocate 2.00 GiB")

    video = VideoFile(clip, "clip.mp4", clip.stat().st_size, 1.0)
    t = Transcriber(TranscriptionConfig(model="small"), device="cuda", compute_type="float16")
    t._model = OOMModel()
    t._cpu_fallback_done = True

    with pytest.raises(TranscriptionError, match="out of memory|GPU"):
        t.transcribe(video)


def test_no_segments_result_does_not_crash(monkeypatch, tmp_path: Path):
    """A video with audio but no detected speech (e.g. music-only) should
    complete successfully with zero segments, not error out."""
    import subprocess
    import shutil
    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg not available")

    clip = tmp_path / "clip.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=blue:s=32x32:d=1:r=2",
         "-f", "lavfi", "-i", "sine=frequency=440:duration=1", "-c:v", "libx264", "-c:a", "aac",
         "-shortest", str(clip)],
        check=True,
    )

    class EmptyInfo:
        language = "en"
        language_probability = 0.5

    class EmptyModel:
        def transcribe(self, audio_path, **kw):
            return iter([]), EmptyInfo()

    video = VideoFile(clip, "clip.mp4", clip.stat().st_size, 1.0)
    t = Transcriber(TranscriptionConfig(model="small"), device="cpu", compute_type="int8")
    t._model = EmptyModel()

    result = t.transcribe(video)
    assert result.segments == []
    assert result.language == "en"
