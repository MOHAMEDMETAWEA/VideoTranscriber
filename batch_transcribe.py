#!/usr/bin/env python3
"""General-purpose local batch video and audio transcription CLI.

    python batch_transcribe.py "D:\\some\\folder"
    python main.py --input "D:\\some\\lecture.mp4"

Scans a folder recursively or takes a single media file, transcribes each with
Faster-Whisper (GPU if available, CPU fallback otherwise), writes TXT/SRT/VTT/JSON
per video, tracks progress in a local SQLite database with chunk-level checkpointing
so runs can be safely interrupted and resumed, retries recoverable failures, and
rebuilds one master transcript containing every completed video's full text.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from typing import Optional

# Reconfigure stdout/stderr for Windows console UTF-8 support
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass

sys.path.insert(0, str(Path(__file__).resolve().parent))

from src.checkpoints import Plan, decide_plan, output_root_for_source, state_db_path
from src.config import ConfigError, build_transcription_config, load_raw_config
from src.database import open_state_db
from src.audio import has_video_stream
from src.hardware import detect_hardware, resolve_device_and_compute_type
from src.models import ProcessingStatus, VideoFile
from src.output import build_master_transcript, write_video_outputs
from src.scanner import ScanError, scan_media
from src.transcriber import ModelLoadError, Transcriber, TranscriptionError, _RetryOnCpu
from src.youtube import YouTubeError, is_url
from src.utils import format_duration_human, format_hms, get_logger, setup_logging

PROJECT_ROOT = Path(__file__).resolve().parent
__version__ = "2.0.0"


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="batch_transcribe.py",
        description="High-quality local video/audio transcription using Faster-Whisper with GPU acceleration.",
    )
    # Positional or --input flag
    parser.add_argument(
        "input_pos",
        nargs="?",
        default=None,
        help="Input video/audio file or folder (scanned recursively by default).",
    )
    parser.add_argument(
        "-i", "--input",
        dest="input_flag",
        default=None,
        help="Input video/audio file or folder path.",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="Whisper model size/name (e.g. turbo, medium, large-v3, small, base, tiny).",
    )
    parser.add_argument(
        "--device",
        default=None,
        choices=["auto", "cuda", "cpu"],
        help="Compute device (auto prefers CUDA if available).",
    )
    parser.add_argument(
        "--compute-type",
        dest="compute_type",
        default=None,
        help="e.g. auto, float16, int8_float16, int8, float32.",
    )
    parser.add_argument(
        "--language",
        default=None,
        help="Force a language code (e.g. en, ar, fr, de, es). Default: auto-detect.",
    )
    parser.add_argument(
        "--batch-size",
        dest="batch_size",
        type=int,
        default=None,
        help="Batch size for parallel GPU inference (default: 8).",
    )
    parser.add_argument(
        "--beam-size",
        dest="beam_size",
        type=int,
        default=None,
        help="Beam size for decoding (default: 5 for high accuracy).",
    )
    parser.add_argument(
        "--initial-prompt", "--prompt",
        dest="initial_prompt",
        default=None,
        help="Optional initial prompt / vocabulary keywords to guide transcription.",
    )
    parser.add_argument(
        "--no-recursive",
        dest="recursive",
        action="store_false",
        default=None,
        help="Only scan the top-level folder, not subfolders.",
    )
    parser.add_argument(
        "-o", "--output",
        dest="output_dir",
        default=None,
        help="Root directory for generated transcripts (default: transcripts/).",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Reprocess videos even if already completed.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would happen without transcribing.",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="(default behavior) Resume from previous state. Included for explicitness.",
    )
    parser.add_argument(
        "--config",
        default=None,
        help="Path to a config.json (default: <project>/config.json).",
    )
    parser.add_argument(
        "--chunk-minutes",
        dest="chunk_minutes",
        type=float,
        default=None,
        help="Audio chunk length in minutes for long-video processing (default: 20.0).",
    )
    parser.add_argument(
        "--chunk-overlap-seconds",
        dest="chunk_overlap_seconds",
        type=float,
        default=None,
        help="Overlap in seconds between adjacent chunks to prevent clipping (default: 10.0).",
    )
    parser.add_argument(
        "--max-retries",
        dest="max_retries",
        type=int,
        default=None,
        help="Max retry attempts per failed video (default: 3).",
    )
    parser.add_argument(
        "--no-vtt",
        dest="create_vtt",
        action="store_false",
        default=None,
        help="Disable WebVTT (.vtt) subtitle output.",
    )
    parser.add_argument(
        "--no-srt",
        dest="create_srt",
        action="store_false",
        default=None,
        help="Disable SRT (.srt) subtitle output.",
    )
    parser.add_argument(
        "--no-json",
        dest="create_json",
        action="store_false",
        default=None,
        help="Disable JSON (.json) structured output.",
    )
    parser.add_argument(
        "--no-txt",
        dest="create_txt",
        action="store_false",
        default=None,
        help="Disable readable TXT (.txt) output.",
    )
    # --- YouTube / on-screen text options ---------------------------------
    parser.add_argument(
        "--playlist-limit",
        dest="playlist_limit",
        type=int,
        default=None,
        help="For a playlist URL: only take the first N videos (default: all).",
    )
    parser.add_argument(
        "--no-ocr",
        dest="ocr",
        action="store_false",
        default=None,
        help="Do not read on-screen text from frames (speech only).",
    )
    parser.add_argument(
        "--ocr-interval",
        dest="ocr_interval",
        type=float,
        default=None,
        help="Seconds between sampled frames for on-screen text (default: 3.0).",
    )
    parser.add_argument(
        "--ocr-langs",
        dest="ocr_langs",
        default=None,
        help="Tesseract languages for on-screen text, e.g. 'eng+ara' (default: eng+ara).",
    )
    parser.add_argument(
        "--ocr-max-frames",
        dest="ocr_max_frames",
        type=int,
        default=None,
        help="Cap on frames read per video (default: 4000).",
    )
    parser.add_argument(
        "--no-captions",
        dest="captions",
        action="store_false",
        default=None,
        help="Ignore YouTube captions and transcribe locally even when they exist.",
    )
    parser.add_argument(
        "--caption-langs",
        dest="caption_langs",
        default=None,
        help="Caption languages to fetch from YouTube, comma separated (default: en,ar).",
    )
    parser.add_argument(
        "--max-height",
        dest="max_height",
        type=int,
        default=None,
        help="Download height cap in pixels for videos that need frames/transcription (default: 480).",
    )
    parser.add_argument(
        "--cookies",
        dest="cookies",
        default=None,
        help="Path to a Netscape cookies.txt for yt-dlp (only needed when YouTube asks to sign in).",
    )
    parser.add_argument(
        "--work-dir",
        dest="work_dir",
        default=None,
        help="Where downloaded media and captions are kept (default: work/).",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"VideoTranscriber {__version__}",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Verbose (DEBUG-level) console logging.",
    )
    return parser


def _print_dry_run(videos: list[VideoFile], db, force: bool) -> None:
    print(f"\nDry run: {len(videos)} media file(s) found.\n")
    for v in videos:
        plan = decide_plan(v, db, force)
        verb = {
            Plan.PROCESS: "WOULD PROCESS",
            Plan.SKIP_COMPLETE: "WOULD SKIP (already complete)",
            Plan.REPROCESS_CHANGED: "WOULD REPROCESS (source file changed)",
            Plan.FORCE_REPROCESS: "WOULD REPROCESS (--force)",
        }[plan]
        print(f"  [{verb}] {v.relative_path}")
    print()


def _draw_progress_bar(current: int, total: int, width: int = 24) -> str:
    if total <= 0:
        return "[" + " " * width + "] 0%"
    pct = min(1.0, current / total)
    filled = int(round(width * pct))
    bar = "=" * filled + "-" * (width - filled)
    return f"[{bar}] {int(pct * 100):3d}%"


def _run_url_target(url, args, raw_config, tconfig, logger, create_txt, create_srt, create_vtt, create_json):
    """Handle a YouTube video/playlist URL: captions first, Whisper second, OCR for frames."""
    from src.remote import run_remote_source

    output_dir_setting = args.output_dir or raw_config.get("output_dir", "transcripts")
    output_dir = Path(output_dir_setting)
    if not output_dir.is_absolute():
        output_dir = PROJECT_ROOT / output_dir

    state_dir_setting = raw_config.get("state_dir", "state")
    state_dir = Path(state_dir_setting)
    if not state_dir.is_absolute():
        state_dir = PROJECT_ROOT / state_dir

    work_setting = args.work_dir or raw_config.get("work_dir", "work")
    work_dir = Path(work_setting)
    if not work_dir.is_absolute():
        work_dir = PROJECT_ROOT / work_dir

    ocr_enabled = True if args.ocr is None else args.ocr
    captions_enabled = True if args.captions is None else args.captions

    transcriber_holder = {"instance": None}

    def transcriber_factory():
        if transcriber_holder["instance"] is None:
            hardware = detect_hardware()
            device, compute_type = resolve_device_and_compute_type(
                tconfig.device, tconfig.compute_type, hardware
            )
            transcriber = Transcriber(
                tconfig, device, compute_type, state_dir=state_dir,
                use_checkpoints=not args.force,
            )
            transcriber.load()
            transcriber_holder["instance"] = transcriber
        return transcriber_holder["instance"]

    try:
        return run_remote_source(
            url=url,
            transcriber_factory=transcriber_factory,
            tconfig=tconfig,
            raw_config=raw_config,
            output_dir=output_dir,
            state_dir=state_dir,
            work_dir=work_dir,
            playlist_limit=args.playlist_limit,
            captions_enabled=captions_enabled,
            caption_langs=args.caption_langs or raw_config.get("caption_langs", "en,ar"),
            ocr_enabled=ocr_enabled,
            ocr_interval=args.ocr_interval or raw_config.get("ocr_interval", 3.0),
            ocr_langs=args.ocr_langs or raw_config.get("ocr_langs", "eng+ara"),
            ocr_max_frames=args.ocr_max_frames or raw_config.get("ocr_max_frames", 4000),
            ocr_min_confidence=raw_config.get("ocr_min_confidence", 45.0),
            max_height=args.max_height or raw_config.get("max_height", 480),
            force=args.force,
            dry_run=args.dry_run,
            cookies=Path(args.cookies) if args.cookies else None,
            create_txt=create_txt,
            create_srt=create_srt,
            create_vtt=create_vtt,
            create_json=create_json,
        )
    except YouTubeError as exc:
        logger.error(str(exc))
        print(f"Error: {exc}", file=sys.stderr)
        return 2


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    input_path_str = args.input_flag or args.input_pos
    if not input_path_str:
        parser.error("An input file or directory must be specified (via positional argument or --input / -i).")

    config_path = Path(args.config) if args.config else PROJECT_ROOT / "config.json"
    try:
        raw_config = load_raw_config(config_path)
    except ConfigError as exc:
        print(f"Error in {config_path}: {exc}", file=sys.stderr)
        return 2

    log_dir = PROJECT_ROOT / raw_config.get("log_dir", "logs")
    logger = setup_logging(log_dir, verbose=args.verbose)
    logger.info("=== VideoTranscriber starting ===")
    logger.info("Input target: %s", input_path_str)

    overrides = {
        "model": args.model,
        "device": args.device,
        "compute_type": args.compute_type,
        "language": args.language,
        "batch_size": args.batch_size,
        "beam_size": args.beam_size,
        "chunk_minutes": args.chunk_minutes,
        "chunk_overlap_seconds": args.chunk_overlap_seconds,
        "max_retries": args.max_retries,
        "initial_prompt": args.initial_prompt,
    }
    tconfig = build_transcription_config(raw_config, overrides)

    recursive = raw_config.get("recursive", True) if args.recursive is None else args.recursive
    extensions = raw_config.get("media_extensions", [])
    create_txt = raw_config.get("create_txt", True) if args.create_txt is None else args.create_txt
    create_srt = raw_config.get("create_srt", True) if args.create_srt is None else args.create_srt
    create_vtt = raw_config.get("create_vtt", True) if args.create_vtt is None else args.create_vtt
    create_json = raw_config.get("create_json", True) if args.create_json is None else args.create_json
    max_retries = tconfig.max_retries

    # A URL takes the remote path: playlist expansion, captions, frame OCR.
    if is_url(input_path_str):
        return _run_url_target(
            url=input_path_str,
            args=args,
            raw_config=raw_config,
            tconfig=tconfig,
            logger=logger,
            create_txt=create_txt,
            create_srt=create_srt,
            create_vtt=create_vtt,
            create_json=create_json,
        )

    try:
        source_root, videos = scan_media(Path(input_path_str), recursive=recursive, extensions=extensions)
    except ScanError as exc:
        logger.error(str(exc))
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    if not videos:
        logger.warning("No supported media files found under %s", input_path_str)
        print("No supported media files found. Nothing to do.")
        return 0

    output_dir_setting = args.output_dir or raw_config.get("output_dir", "transcripts")
    output_dir = Path(output_dir_setting)
    if not output_dir.is_absolute():
        output_dir = PROJECT_ROOT / output_dir
    output_root = output_root_for_source(source_root, output_dir)

    state_dir_setting = raw_config.get("state_dir", "state")
    state_dir = Path(state_dir_setting)
    if not state_dir.is_absolute():
        state_dir = PROJECT_ROOT / state_dir
    db_path = state_db_path(source_root, state_dir)

    logger.info("Source root: %s", source_root)
    logger.info("Output root: %s", output_root)
    logger.info("State database: %s", db_path)
    logger.info(
        "Config: model=%s device=%s compute_type=%s language=%s batch_size=%s beam_size=%s chunk_minutes=%.1f chunk_overlap=%.1fs",
        tconfig.model, tconfig.device, tconfig.compute_type, tconfig.language,
        tconfig.batch_size, tconfig.beam_size, tconfig.chunk_minutes, tconfig.chunk_overlap_seconds,
    )

    with open_state_db(db_path) as db:
        for v in videos:
            if db.get(v.relative_path) is None:
                db.mark_pending(v)

        if args.dry_run:
            _print_dry_run(videos, db, args.force)
            return 0

        hardware = detect_hardware()
        if hardware.cuda_available:
            logger.info(
                "GPU detected: %s (VRAM: %s MB) | cuda_device_count=%d",
                hardware.gpu_name or "NVIDIA GPU",
                hardware.gpu_vram_mb if hardware.gpu_vram_mb else "unknown",
                hardware.cuda_device_count,
            )
            device_display = f"CUDA ({hardware.gpu_name or 'NVIDIA GPU'})"
        else:
            logger.info("CUDA unavailable -> using CPU. (cpu_count=%d, ram_gb=%s)",
                        hardware.cpu_count, hardware.ram_gb)
            device_display = f"CPU ({hardware.cpu_count} cores)"

        try:
            device, compute_type = resolve_device_and_compute_type(
                tconfig.device, tconfig.compute_type, hardware
            )
        except ValueError as exc:
            logger.error(str(exc))
            print(f"Error: {exc}", file=sys.stderr)
            return 2

        logger.info("Resolved device=%s compute_type=%s", device, compute_type)

        ocr_enabled = True if args.ocr is None else args.ocr
        ocr_langs_effective = ""
        ocr_missing: list[str] = []
        if ocr_enabled:
            from src.ocr import resolve_languages

            ocr_langs_effective, ocr_missing = resolve_languages(
                args.ocr_langs or raw_config.get("ocr_langs", "eng+ara")
            )
            if ocr_missing:
                logger.warning(
                    "Tesseract has no language data for: %s. On-screen text will be read "
                    "with: %s.", ", ".join(ocr_missing), ocr_langs_effective or "(none)",
                )
            if not ocr_langs_effective:
                logger.error("No usable OCR language installed; on-screen text is disabled for this run.")
                ocr_enabled = False
        ocr_interval = args.ocr_interval or raw_config.get("ocr_interval", 3.0)
        ocr_max_frames = args.ocr_max_frames or raw_config.get("ocr_max_frames", 4000)
        ocr_min_conf = raw_config.get("ocr_min_confidence", 45.0)

        plans = {v.relative_path: decide_plan(v, db, args.force) for v in videos}
        to_process = [v for v in videos if plans[v.relative_path] != Plan.SKIP_COMPLETE]
        skipped_count = len(videos) - len(to_process)
        logger.info("%d file(s) to process, %d already complete (skipped).", len(to_process), skipped_count)

        processed, failed = 0, 0
        failed_files: list[tuple[str, str]] = []
        total_chunks_processed = 0
        start_run_time = time.monotonic()

        if to_process:
            transcriber = Transcriber(
                tconfig, device, compute_type, state_dir=state_dir,
                use_checkpoints=not args.force,
            )
            try:
                transcriber.load()
            except ModelLoadError as exc:
                logger.error(str(exc))
                print(f"Error: {exc}", file=sys.stderr)
                return 3

            for i, video in enumerate(to_process, start=1):
                batch_bar = _draw_progress_bar(i - 1, len(to_process))
                print(f"\n[{i}/{len(to_process)}] Batch Progress: {batch_bar}")
                print(f"Current File: {video.relative_path}")

                db.mark_in_progress(video, tconfig.model, transcriber.device, transcriber.compute_type)

                attempt = 0
                success = False
                last_error: Optional[Exception] = None

                while attempt < max_retries and not success:
                    attempt += 1
                    t0 = time.monotonic()
                    if attempt > 1:
                        logger.warning("[%d/%d] Retry attempt %d/%d for %s", i, len(to_process), attempt, max_retries, video.relative_path)
                        print(f"  >> Retry attempt {attempt}/{max_retries}...")
                        time.sleep(1.0)

                    try:
                        def on_chunk_progress(chunk_curr: int, chunk_total: int, c_start: float, c_end: float):
                            nonlocal total_chunks_processed
                            total_chunks_processed += 1
                            chunk_bar = _draw_progress_bar(chunk_curr, chunk_total, width=20)
                            print(f"  Chunk Progress: {chunk_bar} ({chunk_curr}/{chunk_total}) [{format_hms(c_start)} - {format_hms(c_end)}]", end="\r", flush=True)

                        result = transcriber.transcribe(video, on_chunk_progress=on_chunk_progress)
                        print()  # newline after chunk progress

                        if ocr_enabled and not has_video_stream(video.absolute_path):
                            logger.info(
                                "Skipping on-screen text for %s: audio-only file.",
                                video.relative_path,
                            )
                            result.notes.append("On-screen text skipped: this file has no video track.")
                        elif ocr_enabled:
                            from src.ocr import on_screen_for_video

                            try:
                                result.on_screen = on_screen_for_video(
                                    video.absolute_path,
                                    lang=ocr_langs_effective,
                                    interval=ocr_interval,
                                    min_confidence=ocr_min_conf,
                                    max_frames=ocr_max_frames,
                                )
                                result.ocr_languages = ocr_langs_effective
                                if ocr_missing:
                                    result.notes.append(
                                        "On-screen text read without language data for: " + ", ".join(ocr_missing)
                                    )
                                logger.info("On-screen text: %d block(s) for %s", len(result.on_screen), video.relative_path)
                            except Exception as ocr_exc:
                                logger.warning("On-screen text failed for %s: %s", video.relative_path, ocr_exc)
                                result.notes.append(f"On-screen text failed: {ocr_exc}")

                        written = write_video_outputs(
                            result, output_root,
                            create_txt=create_txt,
                            create_srt=create_srt,
                            create_json=create_json,
                            create_vtt=create_vtt,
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
                        success = True
                        elapsed = time.monotonic() - t0
                        speed = f"{result.duration / elapsed:.1f}x realtime" if elapsed > 0 and result.duration > 0 else "N/A"
                        logger.info(
                            "[%d/%d] Completed: %s (duration=%s, elapsed=%.1fs, speed=%s, segments=%d, lang=%s)",
                            i, len(to_process), video.relative_path,
                            format_hms(result.duration), elapsed, speed,
                            len(result.segments), result.language,
                        )
                        print(f"  [SUCCESS] {video.relative_path} ({format_duration_human(result.duration)}, {speed}, lang={result.language})")

                    except KeyboardInterrupt:
                        logger.warning(
                            "Interrupted by user during %s. State and completed chunks are saved for resume.",
                            video.relative_path,
                        )
                        raise
                    except _RetryOnCpu as exc:
                        last_error = exc
                        logger.warning(
                            "GPU out of memory on %s; retrying on CPU.", video.relative_path
                        )
                    except TranscriptionError as exc:
                        last_error = exc
                        logger.error("[%d/%d] Transcription error on attempt %d for %s: %s", i, len(to_process), attempt, video.relative_path, exc)
                    except Exception as exc:
                        last_error = exc
                        logger.exception("[%d/%d] Unexpected error on attempt %d for %s: %s", i, len(to_process), attempt, video.relative_path, exc)

                if not success:
                    failed += 1
                    err_msg = str(last_error or "Unknown failure")
                    logger.error("[%d/%d] FAILED after %d attempts: %s -> %s", i, len(to_process), max_retries, video.relative_path, err_msg)
                    db.mark_failed(video, err_msg)
                    failed_files.append((video.relative_path, err_msg))
                    print(f"  [FAILED] {video.relative_path} -> {err_msg}")

        completed_records = db.completed_records()
        master_path = build_master_transcript(source_root, output_root, completed_records)

    total = len(videos)
    total_elapsed = time.monotonic() - start_run_time

    status_str = "SUCCESS" if failed == 0 else ("PARTIAL SUCCESS" if processed > 0 else "FAILED")

    logger.info(
        "=== Summary === Status: %s | Processed: %d | Skipped: %d | Failed: %d | Total: %d | Elapsed: %.1fs",
        status_str, processed, skipped_count, failed, total, total_elapsed,
    )

    print("\n" + "=" * 60)
    print(f"TRANSCRIPTION {status_str}")
    print("=" * 60)
    print(f"Status:            {status_str}")
    print(f"Files found:       {total}")
    print(f"Files completed:   {processed}")
    print(f"Files skipped:     {skipped_count}")
    print(f"Files failed:      {failed}")
    print(f"Total time:        {format_duration_human(total_elapsed)}")
    print(f"Device:            {device_display}")
    print(f"Model:             {tconfig.model}")
    print(f"\nOutput folder:     {output_root}")
    print(f"Master transcript: {master_path}")
    if failed_files:
        print("\nFailed files (re-run the same command to retry them):")
        for rel, reason in failed_files[:20]:
            print(f"  - {rel}: {reason}")
        if len(failed_files) > 20:
            print(f"  ... and {len(failed_files) - 20} more (see the log file)")
    print("=" * 60 + "\n")

    return 1 if failed else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        get_logger().warning("Run interrupted by user (Ctrl+C). Safe to resume by running the same command again.")
        print("\nInterrupted by user. Re-run the same command to resume from checkpoint.", file=sys.stderr)
        sys.exit(130)
