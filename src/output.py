"""Writes per-video TXT/SRT/VTT/JSON, and rebuilds the master transcript.

Output layout mirrors the source folder's relative directory structure
under the run's output root, so 'Course A/lesson01.mp4' and
'Course B/lesson01.mp4' each get their own subfolder and never collide:

    transcripts/<source>_<hash>/Course A/lesson01.txt
    transcripts/<source>_<hash>/Course A/lesson01.srt
    transcripts/<source>_<hash>/Course A/lesson01.vtt
    transcripts/<source>_<hash>/Course A/lesson01.json
    transcripts/<source>_<hash>/Course B/lesson01.mp4
    ...
    transcripts/<source>_<hash>/MASTER_TRANSCRIPT.txt

The master transcript is always REBUILT FROM SCRATCH from each video's own
JSON file (the source of truth) rather than incrementally appended to, so
re-running after a resume can never duplicate or corrupt it.

Two things beyond speech live in the document: where each video's text came
from (channel captions, YouTube auto-captions, or local transcription), and
the text that was visible on screen, merged into the same timestamp order and
marked [SCREEN] so it is never confused with something a person said.
"""

from __future__ import annotations

import json
from pathlib import Path

from .models import ProcessingRecord, ProcessingStatus, TranscriptResult, VideoFile
from .utils import atomic_write_text, format_hms, format_srt_timestamp, format_vtt_timestamp, get_logger

_SEP = "=" * 60
_SUBSEP = "-" * 60

SOURCE_LABELS = {
    "whisper-local": "Local transcription (faster-whisper)",
    "youtube-captions-manual": "YouTube captions (written by the channel)",
    "youtube-captions-auto": "YouTube auto-captions (machine-generated)",
    "youtube-captions": "YouTube captions",
}

AUTO_CAPTION_WARNING = (
    "تنبيه: النص المكتوب في هذا الملف جزء منه مأخوذ من الكابشن التلقائي بتاع يوتيوب،\n"
    "وهو نص آلي مش مكتوب بيد حد: الكلام اتعرّف عليه بموديل، فالمصطلحات التقنية\n"
    "والأسماء والأكواد الإنجليزي وارد جدًا تكون غلط. اعتبر السطور دي مسودة تراجعها\n"
    "على الفيديو، ومش نص حرفي."
)

AUTO_CAPTION_WARNING_EN = (
    "Warning: part of this text comes from YouTube automatic captions, which are\n"
    "machine-generated. Technical terms and names may be wrong. Treat those lines\n"
    "as a draft, not as verbatim."
)


def source_label(source: str | None) -> str:
    if not source:
        return "unknown"
    return SOURCE_LABELS.get(source, source)


def video_output_paths(output_root: Path, video: VideoFile) -> dict[str, Path]:
    rel = Path(video.relative_path)
    base = output_root / rel.parent / rel.stem
    return {
        "txt": base.with_suffix(".txt"),
        "srt": base.with_suffix(".srt"),
        "vtt": base.with_suffix(".vtt"),
        "json": base.with_suffix(".json"),
        "onscreen": base.with_name(base.name + ".onscreen.txt"),
    }


def _timeline_lines(result: TranscriptResult) -> list[str]:
    """Speech and screen lines in order.

    Accepts anything with ``segments`` (and optionally ``on_screen``): the
    studio's edit endpoint renders from a bare container, so this must not
    require a full TranscriptResult.
    """
    lines: list[str] = []
    timeline = getattr(result, "timeline", None)
    if callable(timeline):
        for start, kind, text in timeline():
            prefix = "[SCREEN] " if kind == "screen" else ""
            lines.append(f"[{format_hms(start)}] {prefix}{text}")
        return lines

    for seg in getattr(result, "segments", []) or []:
        text = str(getattr(seg, "text", "")).strip()
        if text:
            lines.append(f"[{format_hms(getattr(seg, 'start', 0.0))}] {text}")
    return lines


def render_txt(result: TranscriptResult) -> str:
    """Readable transcript: spoken lines and on-screen text in timestamp order.

    Files whose speech came from YouTube auto-captions open with a warning, so
    machine text is never mistaken for a verbatim transcript.
    """
    lines = _timeline_lines(result)
    body = "\n\n".join(lines) + ("\n" if lines else "")
    if str(getattr(result, "transcript_source", None) or "").endswith("auto"):
        header = AUTO_CAPTION_WARNING + "\n\n" + AUTO_CAPTION_WARNING_EN + "\n\n"
        return header + body
    return body


def render_speech_txt(result: TranscriptResult) -> str:
    """Spoken words only, for anyone who wants the speech without the screen."""
    lines = [f"[{format_hms(seg.start)}] {seg.text.strip()}" for seg in result.segments if seg.text.strip()]
    return "\n\n".join(lines) + ("\n" if lines else "")


def render_onscreen_txt(result: TranscriptResult) -> str:
    """On-screen text only, one block per line range."""
    lines = [
        f"[{format_hms(b.start)} - {format_hms(b.end)}] {b.text.strip()}"
        for b in result.on_screen
        if b.text.strip()
    ]
    return "\n".join(lines) + ("\n" if lines else "")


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
        "transcript_source": result.transcript_source,
        "source_url": result.source_url,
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
        "ocr_languages": result.ocr_languages,
        "on_screen": [
            {
                "start": b.start,
                "end": b.end,
                "text": b.text.strip(),
                **({"confidence": b.confidence} if b.confidence is not None else {}),
            }
            for b in result.on_screen
        ],
        "notes": list(result.notes),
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
    if result.on_screen:
        atomic_write_text(paths["onscreen"], render_onscreen_text(result))
        written["onscreen"] = paths["onscreen"]

    return written


def render_onscreen_text(result: TranscriptResult) -> str:
    return render_onscreen_txt(result)


def rebuild_master_from_folder(output_root: Path, master_filename: str = "MASTER_TRANSCRIPT.txt") -> Path | None:
    """Rebuild the master from whatever per-video JSON files exist in a folder.

    Used after an edit in the studio: correcting a transcript must not leave a
    stale master file next to it, which is what happened before.
    """
    output_root = Path(output_root)
    records: list[ProcessingRecord] = []
    for json_path in sorted(output_root.rglob("*.json")):
        try:
            rel = json_path.relative_to(output_root).with_suffix("").as_posix()
        except ValueError:
            continue
        records.append(
            ProcessingRecord(
                relative_path=rel + ".mp4",
                absolute_path="",
                size_bytes=0,
                mtime=0.0,
                status=ProcessingStatus.COMPLETE,
                output_json=str(json_path),
            )
        )
    if not records:
        return None
    records.sort(key=lambda r: r.relative_path.lower())
    return build_master_transcript(output_root, output_root, records, master_filename=master_filename)


def build_master_transcript(
    source_root: Path,
    output_root: Path,
    completed: list[ProcessingRecord],
    master_filename: str = "MASTER_TRANSCRIPT.txt",
    source_label_text: str | None = None,
    source_url: str | None = None,
) -> Path:
    """Rebuild the master transcript from scratch from completed videos' JSON.

    ``completed`` should already be sorted by relative_path (database.py's
    completed_records() does this). Videos whose JSON file is missing (e.g.
    deleted by hand) are skipped with a warning rather than aborting the
    whole master rebuild.
    """
    logger = get_logger()
    loaded: list[tuple[ProcessingRecord, dict]] = []
    for record in completed:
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
        loaded.append((record, data))

    auto_caption_videos = sum(
        1 for _, data in loaded if str(data.get("transcript_source", "")).endswith("auto")
    )
    screen_videos = sum(1 for _, data in loaded if data.get("on_screen"))

    parts = [
        _SEP,
        "MASTER VIDEO TRANSCRIPT",
        _SEP,
        "",
        "Source:",
        source_url or str(source_root),
        "",
        "Source folder:",
        str(source_root),
        "",
        "Total videos:",
        str(len(completed)),
        "",
    ]
    if source_label_text:
        parts += ["Collection:", source_label_text, ""]
    if auto_caption_videos:
        parts += [
            _SUBSEP,
            "NOTICE",
            _SUBSEP,
            "",
            AUTO_CAPTION_WARNING,
            "",
            AUTO_CAPTION_WARNING_EN,
            "",
            f"Videos in this file using auto-captions: {auto_caption_videos} of {len(completed)}.",
            "",
        ]
    if screen_videos:
        parts += [
            f"On-screen text (marked [SCREEN]) was read from the video frames of {screen_videos} video(s).",
            "",
        ]

    included = 0
    for idx, (record, data) in enumerate(loaded, start=1):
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
            "Transcript source:",
            source_label(data.get("transcript_source")),
            "",
        ]
        if data.get("source_url"):
            parts += ["Source URL:", str(data["source_url"]), ""]
        on_screen = data.get("on_screen") or []
        if on_screen:
            parts += [
                "On-screen text:",
                f"{len(on_screen)} block(s), OCR languages: {data.get('ocr_languages') or 'unknown'}",
                "",
            ]
        for note in data.get("notes") or []:
            parts += ["Note:", str(note), ""]

        parts += [
            _SUBSEP,
            "COMPLETE TRANSCRIPT",
            _SUBSEP,
            "",
        ]

        rows: list[tuple[float, str, str]] = []
        for seg in data.get("segments", []):
            text = str(seg.get("text", "")).strip()
            if text:
                rows.append((float(seg.get("start", 0.0)), "speech", text))
        for block in on_screen:
            text = str(block.get("text", "")).strip()
            if text:
                rows.append((float(block.get("start", 0.0)), "screen", text))
        rows.sort(key=lambda r: (r[0], 0 if r[1] == "speech" else 1))
        for start, kind, text in rows:
            prefix = "[SCREEN] " if kind == "screen" else ""
            parts.append(f"[{format_hms(start)}] {prefix}{text}")
        parts.append("")

    master_path = output_root / master_filename
    atomic_write_text(master_path, "\n".join(parts))
    logger.info(
        "Master transcript rebuilt: %d/%d completed video(s) included -> %s",
        included, len(completed), master_path,
    )
    return master_path
