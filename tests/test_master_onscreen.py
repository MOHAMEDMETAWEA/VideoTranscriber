from __future__ import annotations

from pathlib import Path

from src.database import StateDB
from src.models import OnScreenBlock, TranscriptResult, TranscriptSegment, VideoFile
from src.output import build_master_transcript, render_onscreen_txt, render_txt, write_video_outputs


def _write_video(
    db: StateDB,
    output_root: Path,
    rel: str,
    *,
    source: str = "youtube-captions-manual",
    on_screen: list[OnScreenBlock] | None = None,
    duration: float = 60.0,
) -> None:
    video = VideoFile(Path("/src") / rel, rel, 10, 1.0)
    segments = [
        TranscriptSegment(start=0.0, end=3.0, text="Welcome to ENCOR"),
        TranscriptSegment(start=30.0, end=33.0, text="Now open the CLI"),
    ]
    result = TranscriptResult(
        video=video, duration=duration, language="en", language_probability=0.9,
        segments=segments, model="captions", device="n/a", compute_type="n/a",
        transcript_source=source, on_screen=on_screen or [],
        ocr_languages="eng+ara" if on_screen else None,
        source_url="https://youtu.be/xyz",
    )
    written = write_video_outputs(result, output_root, True, True, True)
    db.mark_pending(video)
    db.mark_in_progress(video, "captions", "n/a", "n/a")
    db.mark_complete(
        video, language="en", duration=duration,
        output_txt=str(written["txt"]), output_srt=str(written["srt"]),
        output_json=str(written["json"]),
    )


def test_txt_merges_speech_and_screen_in_timestamp_order(tmp_path: Path):
    db = StateDB(tmp_path / "s.db")
    out = tmp_path / "out"
    _write_video(db, out, "course/a.mp4", on_screen=[
        OnScreenBlock(start=10.0, end=25.0, text="R1# show ip route", confidence=91.0),
    ])
    text = (out / "course" / "a.txt").read_text(encoding="utf-8")
    lines = [ln for ln in text.splitlines() if ln.strip()]
    assert lines[0].startswith("[00:00:00] Welcome to ENCOR")
    assert lines[1].startswith("[00:00:10] [SCREEN] R1# show ip route")
    assert lines[2].startswith("[00:00:30] Now open the CLI")


def test_onscreen_sidecar_file(tmp_path: Path):
    db = StateDB(tmp_path / "s.db")
    out = tmp_path / "out"
    _write_video(db, out, "a.mp4", on_screen=[
        OnScreenBlock(start=5.0, end=9.0, text="OSPF areas"),
    ])
    sidecar = (out / "a.onscreen.txt").read_text(encoding="utf-8")
    assert "[00:00:05 - 00:00:09] OSPF areas" in sidecar


def test_master_records_transcript_source_and_screen_blocks(tmp_path: Path):
    db = StateDB(tmp_path / "s.db")
    out = tmp_path / "out"
    _write_video(db, out, "course/a.mp4", on_screen=[
        OnScreenBlock(start=10.0, end=25.0, text="R1# show ip route"),
    ])
    master = build_master_transcript(
        source_root=out, output_root=out, completed=db.completed_records(),
        source_label_text="CCNP ENCOR", source_url="https://www.youtube.com/playlist?list=PL1",
    ).read_text(encoding="utf-8")

    assert "Transcript source:\nYouTube captions (written by the channel)" in master
    assert "Source URL:\nhttps://youtu.be/xyz" in master
    assert "On-screen text:\n1 block(s), OCR languages: eng+ara" in master
    assert "[00:00:10] [SCREEN] R1# show ip route" in master
    assert "https://www.youtube.com/playlist?list=PL1" in master


def test_master_warns_when_auto_captions_are_used(tmp_path: Path):
    db = StateDB(tmp_path / "s.db")
    out = tmp_path / "out"
    _write_video(db, out, "course/a.mp4", source="youtube-captions-auto")
    master = build_master_transcript(out, out, db.completed_records()).read_text(encoding="utf-8")

    assert "NOTICE" in master
    assert "machine-generated" in master
    assert "Videos in this file using auto-captions: 1 of 1" in master
    assert "YouTube auto-captions (machine-generated)" in master


def test_master_has_no_warning_when_every_source_is_manual(tmp_path: Path):
    db = StateDB(tmp_path / "s.db")
    out = tmp_path / "out"
    _write_video(db, out, "course/a.mp4", source="youtube-captions-manual")
    master = build_master_transcript(out, out, db.completed_records()).read_text(encoding="utf-8")
    assert "NOTICE" not in master


def test_render_onscreen_txt_empty_is_empty_string():
    video = VideoFile(Path("/src/a.mp4"), "a.mp4", 1, 1.0)
    result = TranscriptResult(
        video=video, duration=1.0, language="en", language_probability=None,
        segments=[], model="m", device="cpu", compute_type="int8",
    )
    assert render_onscreen_txt(result) == ""
    assert render_txt(result) == ""
