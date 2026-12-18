from __future__ import annotations

import pytest

from batch_transcribe import build_arg_parser


def test_basic_positional_arg():
    args = build_arg_parser().parse_args(["/some/folder"])
    assert args.input_pos == "/some/folder"
    assert args.force is False
    assert args.dry_run is False
    assert args.recursive is None


def test_input_flag():
    args = build_arg_parser().parse_args(["--input", "/some/lecture.mp4"])
    assert args.input_flag == "/some/lecture.mp4"


def test_short_input_flag():
    args = build_arg_parser().parse_args(["-i", "/some/audio.mp3"])
    assert args.input_flag == "/some/audio.mp3"


def test_no_recursive_flag():
    args = build_arg_parser().parse_args(["/some/folder", "--no-recursive"])
    assert args.recursive is False


def test_force_and_dry_run_flags():
    args = build_arg_parser().parse_args(["/some/folder", "--force", "--dry-run"])
    assert args.force is True
    assert args.dry_run is True


def test_model_device_compute_type_overrides():
    args = build_arg_parser().parse_args([
        "/some/folder", "--model", "medium", "--device", "cuda", "--compute-type", "float16",
    ])
    assert args.model == "medium"
    assert args.device == "cuda"
    assert args.compute_type == "float16"


def test_chunk_and_retry_flags():
    args = build_arg_parser().parse_args([
        "/some/folder", "--chunk-minutes", "15.0", "--chunk-overlap-seconds", "8.0", "--max-retries", "5",
    ])
    assert args.chunk_minutes == 15.0
    assert args.chunk_overlap_seconds == 8.0
    assert args.max_retries == 5


def test_output_format_disable_flags():
    args = build_arg_parser().parse_args([
        "/some/folder", "--no-vtt", "--no-srt", "--no-txt", "--no-json",
    ])
    assert args.create_vtt is False
    assert args.create_srt is False
    assert args.create_txt is False
    assert args.create_json is False


def test_invalid_device_choice_rejected():
    with pytest.raises(SystemExit):
        build_arg_parser().parse_args(["/some/folder", "--device", "quantum"])


def test_help_exits_zero(capsys):
    with pytest.raises(SystemExit) as exc_info:
        build_arg_parser().parse_args(["--help"])
    assert exc_info.value.code == 0
