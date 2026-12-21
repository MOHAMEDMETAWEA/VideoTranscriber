"""Remote (YouTube) runs: playlist in, master transcript out.

This is the counterpart of batch_transcribe.py for links instead of folders.
It exists as its own module so the local-file path keeps working exactly as
before, while a URL gets the extra steps it needs: playlist expansion,
caption download, and (optionally) a media download so frames can be read.

Per video the order of preference is:

1. The channel's own captions, when the video has them - they are the closest
   thing to verbatim that exists and cost seconds.
2. Local faster-whisper transcription, when it has none.

Either way the document records which one was used, because a machine
transcript and a written caption are not the same evidence.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Optional

from .checkpoints import Plan, decide_plan
from .database import open_state_db
from .models import ProcessingRecord, ProcessingStatus, TranscriptResult, VideoFile
from .ocr import OCRError, resolve_languages, on_screen_for_video
from .output import build_master_transcript, write_video_outputs
from .utils import format_duration_human, format_hms, get_logger, safe_component
from .youtube import (
    YouTubeError,
    YouTubeSource,
    captions_to_segments,
    detect_caption_kind,
    download_captions,
    download_media,
    probe_source,
)


def _digest(value: str) -> str:
    return hashlib.sha1(value.encode("utf-8")).hexdigest()[:10]


def output_root_for_remote(source: YouTubeSource, output_dir: Path) -> Path:
    name = safe_component(source.title)[:60] or "youtube"
    return output_dir / f"{name}_{_digest(source.source_url)}"


def state_db_for_remote(source: YouTubeSource, state_dir: Path) -> Path:
    name = safe_component(source.title)[:40] or "youtube"
    return state_dir / f"{name}_{_digest(source.source_url)}.db"


def relative_path_for(entry, playlist_title: str) -> str:
    folder = safe_component(playlist_title)[:60] or "playlist"
    stem = f"{entry.index:03d} - {safe_component(entry.title)[:120]}"
    return f"{folder}/{stem}.mp4"


def language_from_caption(path: Path, default: str = "unknown") -> str:
    """Caption files are named '<id>.<lang>[-orig].vtt' - read the language out."""
    parts = Path(path).name.split(".")
    if len(parts) >= 3:
        code = parts[-2]
        code = re.sub(r"-(orig|en|asr)$", "", code)
        return code or default
    return default


def transcribe_from_captions(entry, caption_path: Path, video: VideoFile) -> TranscriptResult:
    segments = captions_to_segments(caption_path)
    kind = detect_caption_kind(caption_path)
    language = language_from_caption(caption_path)
    duration = entry.duration or (segments[-1].end if segments else 0.0)
    return TranscriptResult(
        video=video,
        duration=duration,
        language=language,
        language_probability=None,
        segments=segments,
        model="youtube-captions",
        device="n/a",
        compute_type="n/a",
        transcript_source=f"youtube-captions-{kind}",
        source_url=entry.url,
    )


def run_remote_source(
    url: str,
    transcriber_factory,
    tconfig,
    raw_config: dict,
    *,
    output_dir: Path,
    state_dir: Path,
    work_dir: Path,
    playlist_limit: Optional[int] = None,
    captions_enabled: bool = True,
    caption_langs: str = "en,ar",
    ocr_enabled: bool = True,
    ocr_interval: float = 3.0,
    ocr_langs: str = "eng+ara",
    ocr_max_frames: int = 4000,
    ocr_min_confidence: float = 45.0,
    max_height: int = 480,
    force: bool = False,
    dry_run: bool = False,
    cookies: Optional[Path] = None,
    create_txt: bool = True,
    create_srt: bool = True,
    create_vtt: bool = True,
    create_json: bool = True,
    should_cancel=None,
    progress_cb=None,
) -> int:
    logger = get_logger()
    if progress_cb:
        progress_cb({"status": "scanning"})
    source = probe_source(url, limit=playlist_limit, cookies=cookies)
    if not source.entries:
        logger.error("No videos found at %s", url)
        return 2

    logger.info(
        "Resolved %s: %d video(s), %s total (%s)",
        source.title, len(source.entries),
        format_duration_human(source.total_duration),
        "playlist" if source.is_playlist else "single video",
    )
    if progress_cb:
        progress_cb({
            "status": "transcribing",
            "total_files": len(source.entries),
            "files_completed": 0,
            "total_percent": 0.0,
        })

    out_root = output_root_for_remote(source, output_dir)
    db_path = state_db_for_remote(source, state_dir)
    logger.info("Output root: %s", out_root)
    logger.info("State database: %s", db_path)

    effective_ocr_langs = ""
    missing_ocr_langs: list[str] = []
    if ocr_enabled:
        effective_ocr_langs, missing_ocr_langs = resolve_languages(ocr_langs)
        if missing_ocr_langs:
            logger.warning(
                "Tesseract is missing language data for: %s. On-screen text will be read "
                "with: %s. Install the missing language packs (e.g. tesseract-ocr-ara) to fix.",
                ", ".join(missing_ocr_langs), effective_ocr_langs or "(none)",
            )
        if not effective_ocr_langs:
            logger.error("No usable OCR language installed; disabling on-screen text for this run.")
            ocr_enabled = False
        else:
            logger.info("On-screen text (OCR) enabled with languages: %s", effective_ocr_langs)

    processed = skipped = failed = 0
    failures: list[tuple[str, str]] = []
    total_entries = len(source.entries)

    with open_state_db(db_path) as db:
        for entry in source.entries:
            if should_cancel and should_cancel():
                logger.info("Remote run cancelled by user.")
                break

            rel = relative_path_for(entry, source.title)
            video = VideoFile(
                absolute_path=work_dir / entry.video_id,
                relative_path=rel,
                size_bytes=0,
                mtime=0.0,
            )
            if db.get(rel) is None:
                db.mark_pending(video)

            if not force:
                record = db.get(rel)
                if record is not None and record.status == ProcessingStatus.COMPLETE:
                    skipped += 1
                    logger.info("Skip (already complete): %s", rel)
                    if progress_cb:
                        done = processed + skipped
                        progress_cb({
                            "files_completed": done,
                            "total_percent": round(100.0 * done / total_entries, 1),
                        })
                    continue

            if dry_run:
                print(f"  [WOULD PROCESS] {entry.index:03d}. {entry.title} ({format_duration_human(entry.duration or 0)})")
                continue

            logger.info("[%d/%d] %s", entry.index, total_entries, entry.title)
            if progress_cb:
                progress_cb({
                    "status": "transcribing",
                    "file_index": entry.index,
                    "current_file": rel,
                    "file_percent": 0.0,
                })
            db.mark_in_progress(video, "captions" if captions_enabled else "whisper", "n/a", "n/a")
            try:
                result = _process_entry(
                    entry=entry,
                    video=video,
                    transcriber_factory=transcriber_factory,
                    work_dir=work_dir / entry.video_id,
                    captions_enabled=captions_enabled,
                    caption_langs=caption_langs,
                    ocr_enabled=ocr_enabled,
                    ocr_interval=ocr_interval,
                    ocr_langs=effective_ocr_langs,
                    ocr_max_frames=ocr_max_frames,
                    ocr_min_confidence=ocr_min_confidence,
                    max_height=max_height,
                    cookies=cookies,
                )
                if missing_ocr_langs and ocr_enabled:
                    result.notes.append(
                        "On-screen text read without language data for: " + ", ".join(missing_ocr_langs)
                    )
                written = write_video_outputs(
                    result, out_root,
                    create_txt=create_txt, create_srt=create_srt,
                    create_json=create_json, create_vtt=create_vtt,
                )
                db.mark_complete(
                    video,
                    language=result.language,
                    duration=result.duration,
                    output_txt=str(written.get("txt")) if "txt" in written else None,
                    output_srt=str(written.get("srt")) if "srt" in written else None,
                    output_json=str(written.get("json")) if "json" in written else None,
                    output_vtt=str(written.get("vtt")) if "vtt" in written else None,
                )
                processed += 1
                if progress_cb:
                    done = processed + skipped
                    progress_cb({
                        "files_completed": done,
                        "file_percent": 100.0,
                        "total_percent": round(100.0 * done / total_entries, 1),
                    })
                logger.info(
                    "  [OK] %03d. %s - %d spoken line(s), %d screen block(s), source=%s",
                    entry.index, entry.title[:70],
                    len(result.segments), len(result.on_screen),
                    result.transcript_source,
                )
            except (YouTubeError, OCRError) as exc:
                failed += 1
                failures.append((rel, str(exc)))
                db.mark_failed(video, str(exc))
                logger.error("  [FAILED] %03d. %s - %s", entry.index, entry.title[:70], exc)
            except Exception as exc:  # keep one bad video from killing the run
                failed += 1
                failures.append((rel, repr(exc)))
                db.mark_failed(video, repr(exc))
                logger.exception("Unexpected failure on %s", rel)
                logger.error("  [FAILED] %03d. %s - %r", entry.index, entry.title[:70], exc)

        if dry_run:
            return 0

        master = build_master_transcript(
            source_root=out_root,
            output_root=out_root,
            completed=db.completed_records(),
            source_label_text=source.title,
            source_url=source.source_url,
        )

    print()
    print(f"Playlist: {source.title}")
    print(f"Videos: {len(source.entries)} | processed: {processed} | skipped: {skipped} | failed: {failed}")
    print(f"Master transcript: {master}")
    if failures:
        print("Failures:")
        for rel, reason in failures[:20]:
            print(f"  - {Path(rel).name}: {reason}")
    return 0 if failed == 0 else 1


def _process_entry(
    entry,
    video: VideoFile,
    transcriber_factory,
    work_dir: Path,
    captions_enabled: bool,
    caption_langs: str,
    ocr_enabled: bool,
    ocr_interval: float,
    ocr_langs: str,
    ocr_max_frames: int,
    ocr_min_confidence: float,
    max_height: int,
    cookies: Optional[Path],
) -> TranscriptResult:
    """Produce one video's TranscriptResult, captions first, Whisper second."""
    logger = get_logger()
    work_dir.mkdir(parents=True, exist_ok=True)

    caption_path = None
    caption_kind = None
    if captions_enabled:
        got = download_captions(entry, work_dir, langs=caption_langs, cookies=cookies)
        if got is not None:
            caption_path, caption_kind = got
            logger.info("  captions: %s (%s)", caption_path.name, caption_kind)

    media_path: Optional[Path] = None
    need_media = ocr_enabled or caption_path is None
    if need_media:
        media_path = download_media(
            entry, work_dir,
            max_height=max_height,
            audio_only=not ocr_enabled,
            cookies=cookies,
        )
        logger.info("  media: %s", media_path.name)

    if caption_path is not None:
        result = transcribe_from_captions(entry, caption_path, video)
    else:
        if media_path is None:
            raise YouTubeError(f"No captions or downloaded media available for {entry.title}")
        stat = media_path.stat()
        media_video = VideoFile(
            absolute_path=media_path,
            relative_path=video.relative_path,
            size_bytes=stat.st_size,
            mtime=stat.st_mtime,
        )
        transcriber = transcriber_factory()
        result = transcriber.transcribe(media_video)
        result.video = video
        result.transcript_source = "whisper-local"
        result.source_url = entry.url

    if ocr_enabled and media_path is not None:
        blocks = on_screen_for_video(
            media_path,
            lang=ocr_langs,
            interval=ocr_interval,
            min_confidence=ocr_min_confidence,
            max_frames=ocr_max_frames,
        )
        result.on_screen = blocks
        result.ocr_languages = ocr_langs
        logger.info("  on-screen: %d block(s)", len(blocks))

    if result.duration <= 0 and entry.duration:
        result.duration = entry.duration
    return result
