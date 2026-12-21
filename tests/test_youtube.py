from __future__ import annotations

from pathlib import Path

from src.youtube import (
    captions_to_segments,
    detect_caption_kind,
    is_youtube_url,
    playlist_id_from_url,
    video_id_from_url,
)

AUTO_VTT = """WEBVTT
Kind: captions
Language: ar

00:00:00.160 --> 00:00:03.359 align:start position:0%
 
بسم الله<00:00:00.719><c> الرحمن</c><00:00:01.040><c> الرحيم</c>

00:00:03.359 --> 00:00:03.369 align:start position:0%
بسم الله الرحمن الرحيم
 

00:00:03.369 --> 00:00:06.880 align:start position:0%
بسم الله الرحمن الرحيم
 نبدأ<00:00:03.880><c> الدرس</c><00:00:04.400><c> الأول</c>

00:00:06.880 --> 00:00:06.890 align:start position:0%
نبدأ الدرس الأول
 

00:00:06.890 --> 00:00:09.120 align:start position:0%
نبدأ الدرس الأول
 عن<00:00:07.100><c> الشبكات</c>
"""

MANUAL_VTT = """WEBVTT

00:00:01.000 --> 00:00:04.000
The router forwards packets.

00:00:04.000 --> 00:00:07.500
A switch keeps a MAC table.
"""


def _write(tmp_path: Path, name: str, body: str) -> Path:
    p = tmp_path / name
    p.write_text(body, encoding="utf-8")
    return p


def test_url_detection():
    assert is_youtube_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    assert is_youtube_url("https://youtu.be/dQw4w9WgXcQ")
    assert is_youtube_url("https://www.youtube.com/playlist?list=PL123")
    assert not is_youtube_url("https://vimeo.com/12345")
    assert not is_youtube_url("C:/videos/lesson.mp4")


def test_id_extraction():
    assert video_id_from_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PLx") == "dQw4w9WgXcQ"
    assert video_id_from_url("https://youtu.be/dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert video_id_from_url("https://www.youtube.com/shorts/abcdefghijk") == "abcdefghijk"
    assert playlist_id_from_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PLx_-1") == "PLx_-1"
    assert playlist_id_from_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ") is None


def test_auto_captions_are_deduplicated_not_repeated(tmp_path: Path):
    path = _write(tmp_path, "vid.ar-orig.vtt", AUTO_VTT)
    segments = captions_to_segments(path)
    text = " ".join(s.text for s in segments)

    # Each sentence appears exactly once, even though the source repeats the
    # rolling line at the head of every following cue.
    assert text.count("الرحمن الرحيم") == 1
    assert text.count("الدرس الأول") == 1
    assert "الشبكات" in text


def test_auto_captions_keep_every_word_in_order(tmp_path: Path):
    path = _write(tmp_path, "vid.ar-orig.vtt", AUTO_VTT)
    segments = captions_to_segments(path)
    words = " ".join(s.text for s in segments).split()
    assert words[:4] == ["بسم", "الله", "الرحمن", "الرحيم"]
    assert words[-2:] == ["عن", "الشبكات"]


def test_manual_captions_become_sentence_segments(tmp_path: Path):
    path = _write(tmp_path, "vid.en.vtt", MANUAL_VTT)
    segments = captions_to_segments(path)
    assert len(segments) == 2
    assert segments[0].text == "The router forwards packets."
    assert segments[0].start == 1.0
    assert segments[1].start == 4.0


def test_caption_kind_detection_from_filename():
    assert detect_caption_kind(Path("abc.en-orig.vtt")) == "auto"


def test_caption_kind_detection_from_content(tmp_path: Path):
    # yt-dlp names manual and automatic tracks the same way, so the decision
    # has to come from the file body: inline word timings only appear in
    # machine-made captions.
    auto = _write(tmp_path, "same-name.en.vtt", AUTO_VTT)
    manual = _write(tmp_path, "other.en.vtt", MANUAL_VTT)
    assert detect_caption_kind(auto) == "auto"
    assert detect_caption_kind(manual) == "manual"


def test_tags_and_entities_are_stripped(tmp_path: Path):
    body = """WEBVTT

00:00:00.000 --> 00:00:02.000
<c>R&amp;D</c> <00:00:01.000>team
"""
    path = _write(tmp_path, "x.en.vtt", body)
    segments = captions_to_segments(path)
    assert segments[0].text == "R&D team"
