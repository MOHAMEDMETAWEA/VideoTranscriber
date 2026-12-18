from __future__ import annotations

from pathlib import Path

from src.checkpoints import Plan, decide_plan, state_db_path
from src.database import StateDB
from src.models import VideoFile


def _video(rel="a.mp4", size=100, mtime=1000.0) -> VideoFile:
    return VideoFile(absolute_path=Path(f"/src/{rel}"), relative_path=rel, size_bytes=size, mtime=mtime)


def test_new_video_plan_is_process(tmp_path: Path):
    db = StateDB(tmp_path / "state.db")
    v = _video()
    assert decide_plan(v, db, force=False) == Plan.PROCESS


def test_complete_unchanged_video_is_skipped(tmp_path: Path):
    db = StateDB(tmp_path / "state.db")
    v = _video()
    db.mark_pending(v)
    db.mark_in_progress(v, model="small", device="cpu", compute_type="int8")
    db.mark_complete(v, language="en", duration=10.0, output_txt="a.txt", output_srt="a.srt", output_json="a.json")

    assert decide_plan(v, db, force=False) == Plan.SKIP_COMPLETE


def test_changed_file_triggers_reprocess(tmp_path: Path):
    db = StateDB(tmp_path / "state.db")
    v = _video(size=100, mtime=1000.0)
    db.mark_pending(v)
    db.mark_in_progress(v, model="small", device="cpu", compute_type="int8")
    db.mark_complete(v, language="en", duration=10.0, output_txt="a.txt", output_srt="a.srt", output_json="a.json")

    changed = _video(size=999, mtime=1000.0)  # same path, different size
    assert decide_plan(changed, db, force=False) == Plan.REPROCESS_CHANGED

    changed_mtime = _video(size=100, mtime=2000.0)
    assert decide_plan(changed_mtime, db, force=False) == Plan.REPROCESS_CHANGED


def test_force_always_reprocesses(tmp_path: Path):
    db = StateDB(tmp_path / "state.db")
    v = _video()
    db.mark_pending(v)
    db.mark_in_progress(v, model="small", device="cpu", compute_type="int8")
    db.mark_complete(v, language="en", duration=10.0, output_txt="a.txt", output_srt="a.srt", output_json="a.json")

    assert decide_plan(v, db, force=True) == Plan.FORCE_REPROCESS


def test_failed_video_is_retried(tmp_path: Path):
    db = StateDB(tmp_path / "state.db")
    v = _video()
    db.mark_pending(v)
    db.mark_failed(v, "boom")
    assert decide_plan(v, db, force=False) == Plan.PROCESS


def test_interrupted_in_progress_video_is_retried_next_run(tmp_path: Path):
    """Simulates a crash: mark_in_progress was called but mark_complete never was."""
    db = StateDB(tmp_path / "state.db")
    v = _video()
    db.mark_pending(v)
    db.mark_in_progress(v, model="small", device="cpu", compute_type="int8")
    # ... crash happens here, no mark_complete ...
    assert decide_plan(v, db, force=False) == Plan.PROCESS


def test_state_db_path_differs_per_source_and_is_stable(tmp_path: Path):
    p1 = state_db_path(Path("/videos/foo"), tmp_path)
    p2 = state_db_path(Path("/videos/bar"), tmp_path)
    p1_again = state_db_path(Path("/videos/foo"), tmp_path)
    assert p1 != p2
    assert p1 == p1_again
