"""End-to-end pipeline test.

Exercises the real CLI (main()) against a real ffmpeg-generated video tree,
with faster_whisper.WhisperModel swapped for FakeWhisperModel (see
conftest.py) so it runs without GPU/network/real model weights. Every other
component - scanning, ffprobe/ffmpeg chunk extraction, SQLite state,
resume/skip logic, TXT/SRT/VTT/JSON writing, and master transcript rebuilding -
is exercised for real.
"""

from __future__ import annotations

import json
from pathlib import Path

import batch_transcribe
from tests.conftest import _make_tiny_video, requires_ffmpeg


def _write_config(tmp_path: Path) -> Path:
    config = {
        "model": "tiny",
        "device": "cpu",
        "compute_type": "int8",
        "chunk_minutes": 20.0,
        "output_dir": str(tmp_path / "transcripts"),
        "state_dir": str(tmp_path / "state"),
        "log_dir": str(tmp_path / "logs"),
    }
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")
    return config_path


@requires_ffmpeg
def test_full_pipeline_first_run_processes_everything(video_tree: Path, tmp_path: Path, fake_whisper, capsys):
    config_path = _write_config(tmp_path)
    exit_code = batch_transcribe.main([str(video_tree), "--config", str(config_path)])
    out = capsys.readouterr().out

    assert exit_code == 1  # non-zero because one video genuinely failed
    assert "Files completed:   2" in out or "Processed: 2" in out
    assert "Files failed:      1" in out or "Failed:    1" in out

    transcripts_root = tmp_path / "transcripts"
    master_files = list(transcripts_root.rglob("MASTER_TRANSCRIPT.txt"))
    assert len(master_files) == 1
    master_content = master_files[0].read_text(encoding="utf-8")
    assert master_content.count("hello world") == 2
    assert "this is a fake transcript" in master_content
    assert "Total videos:\n2" in master_content

    txt_files = list(transcripts_root.rglob("*.txt"))
    assert len([f for f in txt_files if f.name != "MASTER_TRANSCRIPT.txt"]) == 2

    # Verify VTT files were generated
    vtt_files = list(transcripts_root.rglob("*.vtt"))
    assert len(vtt_files) == 2


@requires_ffmpeg
def test_single_file_input_mode(tmp_path: Path, fake_whisper, capsys):
    vid = tmp_path / "single_lecture.mp4"
    _make_tiny_video(vid, duration=2, freq=440)

    config_path = _write_config(tmp_path)
    exit_code = batch_transcribe.main(["--input", str(vid), "--config", str(config_path)])
    out = capsys.readouterr().out

    assert exit_code == 0
    assert "Files completed:   1" in out
    assert "Files failed:      0" in out

    transcripts_root = tmp_path / "transcripts"
    txt_files = list(transcripts_root.rglob("single_lecture.txt"))
    assert len(txt_files) == 1


@requires_ffmpeg
def test_second_run_skips_completed_videos_and_retries_failed_one(video_tree: Path, tmp_path: Path, fake_whisper, capsys):
    config_path = _write_config(tmp_path)
    batch_transcribe.main([str(video_tree), "--config", str(config_path)])
    capsys.readouterr()  # discard first run's output

    exit_code = batch_transcribe.main([str(video_tree), "--config", str(config_path)])
    out = capsys.readouterr().out

    assert exit_code == 1
    assert "Files completed:   0" in out
    assert "Files skipped:     2" in out
    assert "Files failed:      1" in out


@requires_ffmpeg
def test_force_reprocesses_everything(video_tree: Path, tmp_path: Path, fake_whisper, capsys):
    config_path = _write_config(tmp_path)
    batch_transcribe.main([str(video_tree), "--config", str(config_path)])
    capsys.readouterr()

    exit_code = batch_transcribe.main([str(video_tree), "--config", str(config_path), "--force"])
    out = capsys.readouterr().out

    assert exit_code == 1
    assert "Files completed:   2" in out
    assert "Files skipped:     0" in out
    assert "Files failed:      1" in out


@requires_ffmpeg
def test_changed_file_is_reprocessed_on_next_run(video_tree: Path, tmp_path: Path, fake_whisper, capsys):
    config_path = _write_config(tmp_path)
    batch_transcribe.main([str(video_tree), "--config", str(config_path)])
    capsys.readouterr()

    target = video_tree / "Course A (2024)" / "Week 1" / "lesson01.mp4"
    target.write_bytes(target.read_bytes() + b"\x00")

    exit_code = batch_transcribe.main([str(video_tree), "--config", str(config_path)])
    out = capsys.readouterr().out

    assert exit_code == 1
    assert "Files completed:   1" in out
    assert "Files skipped:     1" in out
    assert "Files failed:      1" in out


@requires_ffmpeg
def test_crash_mid_transcription_is_recovered_on_next_run(video_tree: Path, tmp_path: Path, monkeypatch, capsys):
    import faster_whisper
    from tests.conftest import FakeWhisperModel, FakeBatchedInferencePipeline

    class CrashingModel:
        def __init__(self, *a, **kw):
            pass

        def transcribe(self, audio_path, **kw):
            raise KeyboardInterrupt("simulated interruption")

    class CrashingBatchedPipeline:
        def __init__(self, model):
            self.model = model

        def transcribe(self, audio_path, **kw):
            return self.model.transcribe(audio_path, **kw)

    config_path = _write_config(tmp_path)

    monkeypatch.setattr(faster_whisper, "WhisperModel", CrashingModel)
    monkeypatch.setattr(faster_whisper, "BatchedInferencePipeline", CrashingBatchedPipeline)
    try:
        batch_transcribe.main([str(video_tree), "--config", str(config_path)])
        assert False, "expected KeyboardInterrupt to propagate"
    except KeyboardInterrupt:
        pass
    capsys.readouterr()

    from src.checkpoints import state_db_path
    from src.database import StateDB
    from src.models import ProcessingStatus

    db_path = state_db_path(video_tree.resolve(), tmp_path / "state")
    db = StateDB(db_path)
    interrupted = db.get("Course A (2024)/Week 1/lesson01.mp4")
    assert interrupted.status == ProcessingStatus.IN_PROGRESS
    assert interrupted.end_time is None
    db.close()

    monkeypatch.setattr(faster_whisper, "WhisperModel", FakeWhisperModel)
    monkeypatch.setattr(faster_whisper, "BatchedInferencePipeline", FakeBatchedInferencePipeline)
    exit_code = batch_transcribe.main([str(video_tree), "--config", str(config_path)])
    out = capsys.readouterr().out
    assert exit_code == 1
    assert "Files completed:   2" in out
    assert "Files skipped:     0" in out
    assert "Files failed:      1" in out

    db2 = StateDB(db_path)
    recovered = db2.get("Course A (2024)/Week 1/lesson01.mp4")
    assert recovered.status == ProcessingStatus.COMPLETE
    db2.close()


@requires_ffmpeg
def test_dry_run_makes_no_changes(video_tree: Path, tmp_path: Path, capsys):
    config_path = _write_config(tmp_path)
    exit_code = batch_transcribe.main([str(video_tree), "--config", str(config_path), "--dry-run"])
    out = capsys.readouterr().out

    assert exit_code == 0
    assert "WOULD PROCESS" in out
    assert not (tmp_path / "transcripts").exists() or not list((tmp_path / "transcripts").rglob("*.txt"))
