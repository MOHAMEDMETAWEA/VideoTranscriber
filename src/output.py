"""Writes per-video TXT/SRT/VTT/JSON, and rebuilds the master transcript.

Output layout mirrors the source folder's relative directory structure
under the run's output root, so 'Course A/lesson01.mp4' and
'Course B/lesson01.mp4' each get their own subfolder and never collide:

    transcripts/<source>_<hash>/Course A/lesson01.txt
    transcripts/<source>_<hash>/Course A/lesson01.srt
    transcripts/<source>_<hash>/Course A/lesson01.vtt
    transcripts/<source>_<hash>/Course A/lesson01.json
    transcripts/<source>_<hash>/Course B/lesson01.txt
    ...
    transcripts/<source>_<hash>/MASTER_TRANSCRIPT.txt

The master transcript is always REBUILT FROM SCRATCH from each video's own
JSON file (the source of truth) rather than incrementally appended to, so
re-running after a resume can never duplicate or corrupt it.
"""

from __future__ import annotations

import json
from pathlib import Path

from .models import ProcessingRecord, TranscriptResult, VideoFile
from .utils import atomic_write_text, format_hms, format_srt_timestamp, format_vtt_timestamp, get_logger

_SEP = "=" * 60
_SUBSEP = "-" * 60


def video_output_paths(output_root: Path, video: VideoFile) -> dict[str, Path]:
    rel = Path(video.relative_path)
    base = output_root / rel.parent / rel.stem
    return {
        "txt": base.with_suffix(".txt"),
        "srt": base.with_suffix(".srt"),
        "vtt": base.with_suffix(".vtt"),
        "json": base.with_suffix(".json"),
    }


def render_txt(result: TranscriptResult) -> str:
    lines = [f"[{format_hms(seg.start)}] {seg.text.strip()}" for seg in result.segments]
    return "\n\n".join(lines) + ("\n" if lines else "")


def render_srt(result: TranscriptResult) -> str:
    blocks = []
    for i, seg in enumerate(result.segments, start=1):
        blocks.append(
            f"{i}\n"
            f"{format_srt_timestamp(seg.start)} --> {format_srt_timestamp(seg.end)}\n"
            f"{seg.text.strip()}\n"
        )
    return "\n".join(blocks)


def render_vtt(result: TranscriptResult) -> str:
    """Render WebVTT subtitle format."""
    lines = ["WEBVTT", ""]
    for i, seg in enumerate(result.segments, start=1):
        lines.append(str(i))
        lines.append(
            f"{format_vtt_timestamp(seg.start)} --> {format_vtt_timestamp(seg.end)}"
        )
        lines.append(seg.text.strip())
        lines.append("")
    return "\n".join(lines)


def render_json(result: TranscriptResult) -> str:
    payload = {
        "video": result.video.relative_path,
        "absolute_path": str(result.video.absolute_path),
        "duration": result.duration,
        "language": result.language,
        "language_probability": result.language_probability,
        "model": result.model,
        "device": result.device,
        "compute_type": result.compute_type,
        "task": result.task,
        "segment_count": len(result.segments),
        "segments": [
            {
                "start": seg.start,
                "end": seg.end,
                "text": seg.text.strip(),
                **({
                    "words": seg.words
                } if seg.words else {}),
            }
            for seg in result.segments
        ],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def write_video_outputs(
    result: TranscriptResult,
    output_root: Path,
    create_txt: bool,
    create_srt: bool,
    create_json: bool,
    create_vtt: bool = True,
) -> dict[str, Path]:
    """Write requested formats atomically. Returns the paths actually written."""
    paths = video_output_paths(output_root, result.video)
    written: dict[str, Path] = {}

    if create_txt:
        atomic_write_text(paths["txt"], render_txt(result))
        written["txt"] = paths["txt"]
    if create_srt:
        atomic_write_text(paths["srt"], render_srt(result))
        written["srt"] = paths["srt"]
    if create_vtt:
        atomic_write_text(paths["vtt"], render_vtt(result))
        written["vtt"] = paths["vtt"]
    if create_json:
        atomic_write_text(paths["json"], render_json(result))
        written["json"] = paths["json"]

    return written


def build_master_transcript(
    source_root: Path,
    output_root: Path,
    completed: list[ProcessingRecord],
    master_filename: str = "MASTER_TRANSCRIPT.txt",
) -> Path:
    """Rebuild the master transcript from scratch from completed videos' JSON.

    ``completed`` should already be sorted by relative_path (database.py's
    completed_records() does this). Videos whose JSON file is missing (e.g.
    deleted by hand) are skipped with a warning rather than aborting the
    whole master rebuild.
    """
    logger = get_logger()
    parts = [
        _SEP,
        "MASTER VIDEO TRANSCRIPT",
        _SEP,
        "",
        "Source folder:",
        str(source_root),
        "",
        "Total videos:",
        str(len(completed)),
        "",
    ]

    included = 0
    for idx, record in enumerate(completed, start=1):
        if not record.output_json or not Path(record.output_json).exists():
            logger.warning(
                "Skipping %s in master transcript rebuild: JSON output missing.",
                record.relative_path,
            )
            continue
        try:
            with open(record.output_json, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning(
                "Skipping %s in master transcript rebuild: could not read JSON (%s).",
                record.relative_path, exc,
            )
            continue

        included += 1
        rel = Path(record.relative_path)
        parts += [
            _SEP,
            f"VIDEO {idx}",
            _SEP,
            "",
            "Filename:",
            rel.name,
            "",
            "Relative path:",
            record.relative_path,
            "",
            "Duration:",
            format_hms(data.get("duration") or 0.0),
            "",
            "Detected language:",
            str(data.get("language") or "unknown"),
            "",
            _SUBSEP,
            "COMPLETE TRANSCRIPT",
            _SUBSEP,
            "",
        ]
        for seg in data.get("segments", []):
            text = str(seg.get("text", "")).strip()
            if text:
                parts.append(f"[{format_hms(seg.get('start', 0.0))}] {text}")
        parts.append("")

    master_path = output_root / master_filename
    atomic_write_text(master_path, "\n".join(parts))
    logger.info(
        "Master transcript rebuilt: %d/%d completed video(s) included -> %s",
        included, len(completed), master_path,
    )
    return master_path
