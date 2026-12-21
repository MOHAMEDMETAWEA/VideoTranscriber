from __future__ import annotations

import json
from pathlib import Path

from src.database import StateDB
from src.models import ProcessingStatus, TranscriptSegment, VideoFile
from src.output import rebuild_master_from_folder, render_txt


def test_mark_complete_inserts_when_row_is_missing(tmp_path: Path):
    """A completion for a video with no prior row must be recorded, not lost.

    It used to run an UPDATE that matched zero rows, so the video stayed
    'pending' and was reprocessed on every single run, with no error shown.
    """
    db = StateDB(tmp_path / "state.db")
    video = VideoFile(Path("/src/new.mp4"), "new.mp4", 10, 1.0)
    db.mark_complete(
        video, language="en", duration=5.0,
        output_txt="a.txt", output_srt="a.srt", output_json="a.json",
    )
    record = db.get("new.mp4")
    assert record is not None
    assert record.status == ProcessingStatus.COMPLETE
    assert record.output_json == "a.json"


def test_edit_path_renders_without_full_result_object(tmp_path: Path):
    """The studio's edit endpoint renders from a bare {segments} object.

    render_txt grew a transcript_source check, which made that path raise
    AttributeError - a real break found in the audit.
    """

    class Bare:
        segments = [TranscriptSegment(start=0.0, end=1.0, text="hello")]

    assert "[00:00:00] hello" in render_txt(Bare())


def test_rebuild_master_from_folder_picks_up_every_json(tmp_path: Path):
    out = tmp_path / "out"
    (out / "Course").mkdir(parents=True)
    payload = {
        "video": "Course/a.mp4",
        "duration": 60.0,
        "language": "en",
        "transcript_source": "whisper-local",
        "segments": [{"start": 0.0, "end": 2.0, "text": "first line"}],
        "on_screen": [],
    }
    (out / "Course" / "a.json").write_text(json.dumps(payload), encoding="utf-8")

    master = rebuild_master_from_folder(out)
    assert master is not None
    text = master.read_text(encoding="utf-8")
    assert "Total videos:\n1" in text
    assert "[00:00:00] first line" in text
