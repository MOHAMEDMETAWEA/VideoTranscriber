from __future__ import annotations

import json
import re
from pathlib import Path

from src.models import TranscriptResult, TranscriptSegment, VideoFile
from src.output import render_json, render_srt, render_txt, render_vtt, video_output_paths, write_video_outputs


def _result(rel="a.mp4") -> TranscriptResult:
    video = VideoFile(absolute_path=Path(f"/src/{rel}"), relative_path=rel, size_bytes=1, mtime=1.0)
    segments = [
        TranscriptSegment(start=0.0, end=5.2, text="Welcome everyone"),
        TranscriptSegment(start=5.2, end=12.75, text="Today we are going to learn something"),
    ]
    return TranscriptResult(
        video=video, duration=12.75, language="en", language_probability=0.98,
        segments=segments, model="small", device="cpu", compute_type="int8",
    )


def test_render_txt_format():
    txt = render_txt(_result())
    assert "[00:00:00] Welcome everyone" in txt
    assert "[00:00:05] Today we are going to learn something" in txt


def test_render_srt_format_valid():
    srt = render_srt(_result())
    assert srt.startswith("1\n")
    assert re.search(r"\d{2}:\d{2}:\d{2},\d{3} --> \d{2}:\d{2}:\d{2},\d{3}", srt)
    assert "2\n" in srt


def test_render_vtt_format_valid():
    vtt = render_vtt(_result())
    assert vtt.startswith("WEBVTT")
    assert re.search(r"\d{2}:\d{2}:\d{2}\.\d{3} --> \d{2}:\d{2}:\d{2}\.\d{3}", vtt)
    assert "Welcome everyone" in vtt


def test_render_json_structure_and_content():
    payload = json.loads(render_json(_result()))
    assert payload["video"] == "a.mp4"
    assert payload["language"] == "en"
    assert payload["duration"] == 12.75
    assert len(payload["segments"]) == 2
    assert payload["segments"][0]["text"] == "Welcome everyone"
    assert payload["segments"][0]["start"] == 0.0
    assert payload["segments"][0]["end"] == 5.2


def test_no_content_loss_full_text_present_in_all_formats():
    result = _result()
    full_text_words = "Welcome everyone Today we are going to learn something".split()
    txt = render_txt(result)
    srt = render_srt(result)
    vtt = render_vtt(result)
    payload = json.loads(render_json(result))
    json_text = " ".join(s["text"] for s in payload["segments"])
    for word in full_text_words:
        assert word in txt
        assert word in srt
        assert word in vtt
        assert word in json_text


def test_output_paths_avoid_collisions_across_same_named_files(tmp_path: Path):
    output_root = tmp_path / "out"
    va = VideoFile(Path("/src/A/lesson01.mp4"), "Course A/lesson01.mp4", 1, 1.0)
    vb = VideoFile(Path("/src/B/lesson01.mp4"), "Course B/lesson01.mp4", 1, 1.0)
    pa = video_output_paths(output_root, va)
    pb = video_output_paths(output_root, vb)
    assert pa["txt"] != pb["txt"]
    assert pa["txt"] == output_root / "Course A" / "lesson01.txt"
    assert pb["txt"] == output_root / "Course B" / "lesson01.txt"
    assert pa["vtt"] == output_root / "Course A" / "lesson01.vtt"


def test_write_video_outputs_writes_requested_formats_only(tmp_path: Path):
    result = _result("nested/clip.mp4")
    written = write_video_outputs(
        result, tmp_path / "out",
        create_txt=True, create_srt=False, create_json=True, create_vtt=True
    )
    assert "txt" in written and written["txt"].exists()
    assert "srt" not in written
    assert not (tmp_path / "out" / "nested" / "clip.srt").exists()
    assert "vtt" in written and written["vtt"].exists()
    assert "json" in written and written["json"].exists()
