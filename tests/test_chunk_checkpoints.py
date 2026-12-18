from __future__ import annotations

import json
from pathlib import Path

from src.models import TranscriptionConfig, VideoFile
from src.transcriber import Transcriber, _chunk_checkpoint_path
from tests.conftest import _make_tiny_video, requires_ffmpeg


@requires_ffmpeg
def test_chunk_checkpoint_saves_and_resumes(tmp_path: Path, fake_whisper):
    vid_path = tmp_path / "long_video.mp4"
    _make_tiny_video(vid_path, duration=6, freq=440)
    video = VideoFile(vid_path, "long_video.mp4", vid_path.stat().st_size, vid_path.stat().st_mtime)

    state_dir = tmp_path / "state"
    state_dir.mkdir(parents=True)

    tconfig = TranscriptionConfig(
        model="tiny",
        chunk_minutes=0.05,
        chunk_overlap_seconds=0.0,
    )
    t = Transcriber(tconfig, device="cpu", compute_type="int8", state_dir=state_dir)
    t.load()

    progress_chunks = []
    def on_progress(c_curr, c_total, start, end):
        progress_chunks.append((c_curr, c_total, start, end))

    result = t.transcribe(video, on_chunk_progress=on_progress)
    assert len(result.segments) > 0
    assert len(progress_chunks) >= 2

    # After full successful transcription, checkpoint should be cleaned up
    ckpt_file = _chunk_checkpoint_path(state_dir, video)
    assert not ckpt_file.exists()


@requires_ffmpeg
def test_chunk_checkpoint_resumes_from_saved_state(tmp_path: Path, fake_whisper):
    vid_path = tmp_path / "video2.mp4"
    _make_tiny_video(vid_path, duration=4, freq=440)
    video = VideoFile(vid_path, "video2.mp4", vid_path.stat().st_size, vid_path.stat().st_mtime)

    state_dir = tmp_path / "state"
    state_dir.mkdir(parents=True)

    # Pre-populate chunk 0 in checkpoint file
    ckpt_file = _chunk_checkpoint_path(state_dir, video)
    payload = {
        "video_relative_path": video.relative_path,
        "size_bytes": video.size_bytes,
        "mtime": video.mtime,
        "duration": 4.0,
        "language": "en",
        "language_probability": 0.99,
        "chunks": {
            "0": {
                "start": 0.0,
                "end": 2.0,
                "segments": [
                    {"start": 0.0, "end": 1.0, "text": "pre-cached chunk 0"}
                ]
            }
        }
    }
    ckpt_file.write_text(json.dumps(payload), encoding="utf-8")

    tconfig = TranscriptionConfig(
        model="tiny",
        chunk_minutes=0.03333333333333333,
        chunk_overlap_seconds=0.0,
    )
    t = Transcriber(tconfig, device="cpu", compute_type="int8", state_dir=state_dir)
    t.load()

    result = t.transcribe(video)
    seg_texts = [s.text for s in result.segments]
    assert any("pre-cached chunk 0" in text for text in seg_texts)
