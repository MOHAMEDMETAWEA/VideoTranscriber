from __future__ import annotations

from pathlib import Path

import pytest

from src.config import DEFAULT_MEDIA_EXTENSIONS
from src.scanner import ScanError, scan_media, scan_videos, validate_source_dir, validate_source_path


def test_missing_path_raises(tmp_path: Path):
    with pytest.raises(ScanError):
        validate_source_path(tmp_path / "does_not_exist")


def test_single_file_scan(tmp_path: Path):
    single_vid = tmp_path / "lecture.mp4"
    single_vid.write_bytes(b"data")
    src_root, files = scan_media(single_vid, recursive=True, extensions=DEFAULT_MEDIA_EXTENSIONS)
    assert src_root == tmp_path
    assert len(files) == 1
    assert files[0].relative_path == "lecture.mp4"
    assert files[0].absolute_path == single_vid.resolve()


def test_single_audio_file_scan(tmp_path: Path):
    single_aud = tmp_path / "podcast.mp3"
    single_aud.write_bytes(b"audio-data")
    src_root, files = scan_media(single_aud, recursive=True, extensions=DEFAULT_MEDIA_EXTENSIONS)
    assert src_root == tmp_path
    assert len(files) == 1
    assert files[0].relative_path == "podcast.mp3"


def test_recursive_scan_and_extension_filter(video_tree: Path):
    videos = scan_videos(video_tree, recursive=True, extensions=DEFAULT_MEDIA_EXTENSIONS)
    rel_paths = {v.relative_path for v in videos}
    assert "Course A (2024)/Week 1/lesson01.mp4" in rel_paths
    assert "Course B/الأسبوع الأول/lesson (intro).mkv" in rel_paths
    assert "Course A (2024)/silent_video.mp4" in rel_paths
    # non-video file must be ignored
    assert not any(p.endswith(".txt") for p in rel_paths)
    assert len(videos) == 3


def test_non_recursive_scan_skips_subfolders(video_tree: Path):
    videos = scan_videos(video_tree, recursive=False, extensions=DEFAULT_MEDIA_EXTENSIONS)
    assert videos == []  # every fixture video lives in a subfolder


def test_case_insensitive_extension_matching(tmp_path: Path):
    root = tmp_path / "src"
    root.mkdir()
    (root / "clip.MP4").write_bytes(b"x")
    (root / "clip2.Mkv").write_bytes(b"x")
    (root / "audio.WAV").write_bytes(b"x")
    videos = scan_videos(root, recursive=True, extensions=DEFAULT_MEDIA_EXTENSIONS)
    assert len(videos) == 3


def test_deterministic_ordering(video_tree: Path):
    v1 = scan_videos(video_tree, recursive=True, extensions=DEFAULT_MEDIA_EXTENSIONS)
    v2 = scan_videos(video_tree, recursive=True, extensions=DEFAULT_MEDIA_EXTENSIONS)
    assert [v.relative_path for v in v1] == [v.relative_path for v in v2]
    # sorted order (case-insensitive)
    assert [v.relative_path for v in v1] == sorted([v.relative_path for v in v1], key=str.lower)


def test_unicode_and_special_char_filenames_readable(tmp_path: Path):
    root = tmp_path / "src"
    (root / "مجلد (خاص)").mkdir(parents=True)
    target = root / "مجلد (خاص)" / "فيديو رقم 1.mp4"
    target.write_bytes(b"x")
    videos = scan_videos(root, recursive=True, extensions=DEFAULT_MEDIA_EXTENSIONS)
    assert len(videos) == 1
    assert videos[0].relative_path == "مجلد (خاص)/فيديو رقم 1.mp4"
