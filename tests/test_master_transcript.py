from __future__ import annotations

from pathlib import Path

from src.models import TranscriptResult, TranscriptSegment, VideoFile
from src.output import build_master_transcript, write_video_outputs
from src.database import StateDB


def _make_completed_video(db: StateDB, output_root: Path, rel: str, text_a: str, text_b: str) -> None:
    video = VideoFile(Path(f"/src/{rel}"), rel, 100, 1000.0)
    segments = [
        TranscriptSegment(start=0.0, end=3.0, text=text_a),
        TranscriptSegment(start=3.0, end=6.0, text=text_b),
    ]
    result = TranscriptResult(
        video=video, duration=6.0, language="en", language_probability=0.9,
        segments=segments, model="small", device="cpu", compute_type="int8",
    )
    written = write_video_outputs(result, output_root, True, True, True)
    db.mark_pending(video)
    db.mark_in_progress(video, "small", "cpu", "int8")
    db.mark_complete(
        video, language="en", duration=6.0,
        output_txt=str(written["txt"]), output_srt=str(written["srt"]), output_json=str(written["json"]),
    )


def test_master_transcript_contains_all_videos_in_order(tmp_path: Path):
    db = StateDB(tmp_path / "state.db")
    output_root = tmp_path / "out"
    _make_completed_video(db, output_root, "Course A/lesson01.mp4", "alpha one", "alpha two")
    _make_completed_video(db, output_root, "Course B/lesson01.mp4", "beta one", "beta two")

    master_path = build_master_transcript(Path("/source"), output_root, db.completed_records())
    content = master_path.read_text(encoding="utf-8")

    assert "MASTER VIDEO TRANSCRIPT" in content
    assert "Total videos:\n2" in content
    assert "alpha one" in content and "alpha two" in content
    assert "beta one" in content and "beta two" in content
    # Course A must appear before Course B (deterministic relative-path order)
    assert content.index("alpha one") < content.index("beta one")


def test_master_transcript_no_duplication_on_rebuild(tmp_path: Path):
    """Rebuilding twice (simulating a resumed run) must not duplicate content."""
    db = StateDB(tmp_path / "state.db")
    output_root = tmp_path / "out"
    _make_completed_video(db, output_root, "only.mp4", "hello", "world")

    build_master_transcript(Path("/source"), output_root, db.completed_records())
    master_path = build_master_transcript(Path("/source"), output_root, db.completed_records())
    content = master_path.read_text(encoding="utf-8")

    assert content.count("hello") == 1
    assert content.count("world") == 1
    assert content.count("VIDEO 1") == 1


def test_master_transcript_preserves_timestamps(tmp_path: Path):
    db = StateDB(tmp_path / "state.db")
    output_root = tmp_path / "out"
    _make_completed_video(db, output_root, "clip.mp4", "first line", "second line")
    master_path = build_master_transcript(Path("/source"), output_root, db.completed_records())
    content = master_path.read_text(encoding="utf-8")
    assert "[00:00:00] first line" in content
    assert "[00:00:03] second line" in content


def test_master_transcript_skips_missing_json_without_crashing(tmp_path: Path):
    db = StateDB(tmp_path / "state.db")
    output_root = tmp_path / "out"
    video = VideoFile(Path("/src/gone.mp4"), "gone.mp4", 1, 1.0)
    db.mark_pending(video)
    db.mark_in_progress(video, "small", "cpu", "int8")
    db.mark_complete(
        video, language="en", duration=1.0,
        output_txt="does/not/exist.txt", output_srt="does/not/exist.srt", output_json="does/not/exist.json",
    )
    master_path = build_master_transcript(Path("/source"), output_root, db.completed_records())
    content = master_path.read_text(encoding="utf-8")
    assert "Total videos:\n1" in content  # counted, but body correctly omitted
    assert "VIDEO 1" not in content
