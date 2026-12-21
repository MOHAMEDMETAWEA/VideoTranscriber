#!/usr/bin/env python3
"""VideoTranscriber Modern Studio - FastAPI Server.

Provides RESTful endpoints, SSE real-time streaming for progress,
and serves the React SPA frontend.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
import threading
import time

# Windows consoles default to the system code page (cp1256 on an Arabic
# install). Arabic log lines and tracebacks would raise UnicodeEncodeError
# there, so switch the streams to UTF-8 up front.
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Request, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sse_starlette.sse import EventSourceResponse

# Ensure project root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.hardware import detect_hardware, resolve_device_and_compute_type, _setup_cuda_dll_directory
_setup_cuda_dll_directory()
from src.config import load_raw_config, build_transcription_config
from src.scanner import scan_media
from src.database import open_state_db
from src.checkpoints import decide_plan, output_root_for_source, state_db_path, Plan
from src.transcriber import Transcriber, ModelLoadError, TranscriptionError
from src.output import write_video_outputs, build_master_transcript
from src.models import TranscriptionConfig, VideoFile
from src.utils import format_hms, format_duration_human
from src.youtube import YouTubeError, is_url, probe_source

CONFIG_FILE = PROJECT_ROOT / "config.json"

def get_app_config() -> Dict[str, Any]:
    return load_raw_config(CONFIG_FILE)

# Setup basic logging

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("server")

app = FastAPI(title="VideoTranscriber Studio API", version="2.0.0")

# Allow CORS for development (Vite runs on 5173)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# Global In-Memory Job Manager
# ---------------------------------------------------------------------------
class JobManager:
    def __init__(self):
        self.lock = threading.Lock()
        self.active = False
        self.cancel_requested = False
        self.worker_thread: Optional[threading.Thread] = None

        self.status = "idle"  # idle | scanning | loading_model | transcribing | complete | error | cancelled
        self.source_path = ""
        self.current_file = ""
        self.file_index = 0
        self.total_files = 0
        self.chunk_curr = 0
        self.chunk_total = 0
        self.chunk_start = 0.0
        self.chunk_end = 0.0
        self.speed = ""
        self.file_percent = 0.0
        self.total_percent = 0.0
        self.logs: List[str] = []
        self.error: Optional[str] = None
        self.last_update = time.time()
        # ETA & timing
        self.job_start_time: float = 0.0
        self.elapsed_seconds: float = 0.0
        self.eta_seconds: float = 0.0
        self.files_completed: int = 0
        self.files_failed: int = 0
        self.total_audio_duration: float = 0.0
        self.processed_audio_duration: float = 0.0

    def add_log(self, msg: str):
        with self.lock:
            ts = time.strftime("%H:%M:%S")
            self.logs.append(f"[{ts}] {msg}")
            if len(self.logs) > 500:
                self.logs = self.logs[-400:]
            self.last_update = time.time()
            logger.info("[JOB] %s", msg)

    def _calc_eta(self):
        """Calculate estimated time remaining based on progress so far."""
        if self.job_start_time <= 0 or self.total_percent <= 0:
            return 0.0
        elapsed = time.time() - self.job_start_time
        if self.total_percent >= 100:
            return 0.0
        rate = elapsed / self.total_percent
        remaining = (100.0 - self.total_percent) * rate
        return remaining

    def snapshot(self) -> Dict[str, Any]:
        with self.lock:
            now = time.time()
            elapsed = now - self.job_start_time if self.job_start_time > 0 and self.active else self.elapsed_seconds
            eta = self._calc_eta() if self.active else 0.0
            return {
                "active": self.active,
                "status": self.status,
                "source_path": self.source_path,
                "current_file": self.current_file,
                "file_index": self.file_index,
                "total_files": self.total_files,
                "chunk_curr": self.chunk_curr,
                "chunk_total": self.chunk_total,
                "chunk_start": format_hms(self.chunk_start),
                "chunk_end": format_hms(self.chunk_end),
                "speed": self.speed,
                "file_percent": round(self.file_percent, 1),
                "total_percent": round(self.total_percent, 1),
                "logs": self.logs[-50:],
                "error": self.error,
                "timestamp": self.last_update,
                "elapsed_seconds": round(elapsed, 1),
                "eta_seconds": round(eta, 1),
                "files_completed": self.files_completed,
                "files_failed": self.files_failed,
            }

    def reset(self):
        with self.lock:
            self.active = False
            self.cancel_requested = False
            self.status = "idle"
            self.source_path = ""
            self.current_file = ""
            self.file_index = 0
            self.total_files = 0
            self.chunk_curr = 0
            self.chunk_total = 0
            self.chunk_start = 0.0
            self.chunk_end = 0.0
            self.speed = ""
            self.file_percent = 0.0
            self.total_percent = 0.0
            self.error = None
            self.last_update = time.time()
            self.job_start_time = 0.0
            self.elapsed_seconds = 0.0
            self.eta_seconds = 0.0
            self.files_completed = 0
            self.files_failed = 0
            self.total_audio_duration = 0.0
            self.processed_audio_duration = 0.0

manager = JobManager()

# ---------------------------------------------------------------------------
# Background Worker Function
# ---------------------------------------------------------------------------
def run_transcription_worker(source_path_str: str, config_overrides: Dict[str, Any], force: bool = False):
    try:
        manager.active = True
        manager.status = "scanning"
        manager.source_path = source_path_str
        manager.job_start_time = time.time()
        manager.add_log(f"🔍 Scanning: {source_path_str}")

        raw_cfg = get_app_config()
        tconfig = build_transcription_config(raw_cfg, config_overrides)

        source_path = Path(source_path_str)
        if not source_path.exists():
            raise FileNotFoundError(f"Path does not exist: {source_path}")

        recursive = raw_cfg.get("recursive", True)
        media_extensions = raw_cfg.get("media_extensions", [])
        create_txt = raw_cfg.get("create_txt", True)
        create_srt = raw_cfg.get("create_srt", True)
        create_json = raw_cfg.get("create_json", True)
        create_vtt = raw_cfg.get("create_vtt", True)

        source_root, videos = scan_media(
            source_path,
            recursive=recursive,
            extensions=list(media_extensions)
        )

        if not videos:
            manager.status = "complete"
            manager.active = False
            manager.add_log("No media files found matching configured extensions.")
            return

        manager.total_files = len(videos)
        manager.add_log(f"📂 Found {len(videos)} media file(s). Detecting hardware...")

        hardware = detect_hardware()
        device, compute_type = resolve_device_and_compute_type(tconfig.device, tconfig.compute_type, hardware)
        manager.add_log(f"Using device={device}, compute_type={compute_type}")

        state_dir = Path(raw_cfg.get("state_dir", "state"))
        output_dir = Path(raw_cfg.get("output_dir", "transcripts"))
        if not state_dir.is_absolute():
            state_dir = PROJECT_ROOT / state_dir
        if not output_dir.is_absolute():
            output_dir = PROJECT_ROOT / output_dir
        state_dir.mkdir(parents=True, exist_ok=True)
        output_dir.mkdir(parents=True, exist_ok=True)

        db_path = state_db_path(source_root, state_dir)
        output_root = output_root_for_source(source_root, output_dir=output_dir)

        with open_state_db(db_path) as db:
            plans = {v.relative_path: decide_plan(v, db, force=force) for v in videos}
            to_process = [v for v in videos if plans[v.relative_path] != Plan.SKIP_COMPLETE]

            manager.add_log(f"{len(to_process)} file(s) to process, {len(videos) - len(to_process)} skipped (already completed).")

            if not to_process:
                manager.status = "complete"
                manager.total_percent = 100.0
                manager.active = False
                manager.add_log("All files already completed!")
                completed_records = db.completed_records()
                build_master_transcript(source_root, output_root, completed_records)
                return

            manager.status = "loading_model"
            manager.add_log(f"⏳ Loading Whisper model '{tconfig.model}' — this may take a moment on first run...")
            t_model_start = time.monotonic()
            transcriber = Transcriber(tconfig, device, compute_type, state_dir=state_dir)
            transcriber.load()
            model_load_time = time.monotonic() - t_model_start
            manager.add_log(f"✅ Model loaded in {model_load_time:.1f}s (device={transcriber.device}, compute={transcriber.compute_type})")

            manager.status = "transcribing"
            processed = 0

            for i, video in enumerate(to_process, start=1):
                if manager.cancel_requested:
                    manager.status = "cancelled"
                    manager.add_log("Transcription cancelled by user.")
                    break

                manager.file_index = i
                manager.current_file = video.relative_path
                manager.chunk_curr = 0
                manager.chunk_total = 1
                manager.file_percent = 0.0
                manager.total_percent = ((i - 1) / len(to_process)) * 100.0
                manager.add_log(f"🎬 [{i}/{len(to_process)}] Processing: {video.relative_path}")

                db.mark_in_progress(video, tconfig.model, transcriber.device, transcriber.compute_type)

                attempt = 0
                success = False
                t0 = time.monotonic()

                while attempt < tconfig.max_retries and not success:
                    if manager.cancel_requested:
                        break
                    attempt += 1

                    def on_chunk_progress(chunk_curr: int, chunk_total: int, c_start: float, c_end: float):
                        with manager.lock:
                            manager.chunk_curr = chunk_curr
                            manager.chunk_total = chunk_total
                            manager.chunk_start = c_start
                            manager.chunk_end = c_end
                            manager.file_percent = (chunk_curr / max(chunk_total, 1)) * 100.0
                            manager.total_percent = (((i - 1) + (chunk_curr / max(chunk_total, 1))) / len(to_process)) * 100.0
                            manager.last_update = time.time()

                    try:
                        result = transcriber.transcribe(video, on_chunk_progress=on_chunk_progress)

                        # On-screen text: a studio run must produce the same
                        # document as the command line, which it did not before.
                        if raw_cfg.get("ocr_enabled", True):
                            from src.audio import has_video_stream
                            from src.ocr import OCRError, on_screen_for_video, resolve_languages

                            if has_video_stream(video.absolute_path):
                                langs, missing = resolve_languages(raw_cfg.get("ocr_langs", "eng+ara"))
                                if langs:
                                    manager.add_log(f"Reading on-screen text from {video.relative_path}")
                                    try:
                                        result.on_screen = on_screen_for_video(
                                            video.absolute_path,
                                            lang=langs,
                                            interval=float(raw_cfg.get("ocr_interval", 3.0)),
                                            min_confidence=float(raw_cfg.get("ocr_min_confidence", 45.0)),
                                            max_frames=int(raw_cfg.get("ocr_max_frames", 4000)),
                                        )
                                        result.ocr_languages = langs
                                        manager.add_log(f"   on-screen: {len(result.on_screen)} block(s)")
                                    except OCRError as ocr_exc:
                                        manager.add_log(f"   on-screen text skipped: {ocr_exc}")
                                else:
                                    manager.add_log("   on-screen text skipped: Tesseract has no data for " + ", ".join(missing))
                            else:
                                result.notes.append("On-screen text skipped: this file has no video track.")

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
                        speed = f"{result.duration / elapsed:.1f}x" if elapsed > 0 and result.duration > 0 else "N/A"
                        manager.speed = speed
                        manager.files_completed = processed
                        manager.processed_audio_duration += result.duration
                        manager.add_log(f"✅ Finished {video.relative_path} ({format_duration_human(result.duration)}, {speed} realtime, lang={result.language})")

                    except Exception as exc:
                        manager.add_log(f"❌ Error on {video.relative_path} (attempt {attempt}/{tconfig.max_retries}): {exc}")
                        if attempt >= tconfig.max_retries:
                            db.mark_failed(video, error=str(exc))
                            manager.files_failed += 1
                            manager.add_log(f"⚠️ Failed {video.relative_path} after {tconfig.max_retries} attempts.")

            # Finalize Master Transcript
            completed_records = db.completed_records()
            build_master_transcript(source_root, output_root, completed_records)

            if not manager.cancel_requested:
                manager.status = "complete"
                manager.total_percent = 100.0
                manager.file_percent = 100.0
                total_elapsed = time.time() - manager.job_start_time
                manager.elapsed_seconds = total_elapsed
                manager.add_log(f"🎉 All processing finished! {processed}/{len(to_process)} completed in {format_duration_human(total_elapsed)}.")
                if manager.files_failed > 0:
                    manager.add_log(f"⚠️ {manager.files_failed} file(s) had errors.")

    except Exception as e:
        manager.status = "error"
        manager.error = str(e)
        manager.add_log(f"Fatal error during run: {e}")
        logger.exception("Fatal error in transcription worker")
    finally:
        manager.active = False


# ---------------------------------------------------------------------------
# API Endpoints
# ---------------------------------------------------------------------------

@app.get("/api/hardware")
def get_hardware():
    """Detects and returns GPU/CPU specs and available compute types."""
    info = detect_hardware()
    vram_gb = round(info.gpu_vram_mb / 1024, 2) if info.gpu_vram_mb else None

    return {
        "cuda_available": info.cuda_available,
        "device_name": info.gpu_name or ("CUDA GPU" if info.cuda_available else "CPU"),
        "cuda_version": f"CUDA Devices: {info.cuda_device_count}" if info.cuda_available else "N/A",
        "vram_gb": vram_gb,
        "compute_capability": "Available",
        "cpu_count": info.cpu_count,
        "ram_gb": round(info.ram_gb, 1) if info.ram_gb else None,
        "supported_compute_types": {
            "cuda": info.supported_compute_types_cuda,
            "cpu": info.supported_compute_types_cpu,
        },
        "available_models": ["tiny", "base", "small", "medium", "large-v3", "turbo"]
    }



@app.get("/api/config")
def get_config():
    """Returns the current config.json contents."""
    return get_app_config()


@app.post("/api/config")
def update_config(new_config: Dict[str, Any]):
    """Updates config.json with new settings."""
    cfg_file = PROJECT_ROOT / "config.json"
    current = get_app_config()
    current.update(new_config)
    with open(cfg_file, "w", encoding="utf-8") as f:
        # ensure_ascii=False keeps the Arabic vocabulary prompts readable in the
        # file instead of turning them into escape sequences.
        json.dump(current, f, indent=2, ensure_ascii=False)
    return {"status": "ok", "config": current}


class ScanRequest(BaseModel):
    path: str
    recursive: bool = True


def _scan_url(url: str, limit: Optional[int] = None) -> Dict[str, Any]:
    """Describe a YouTube video/playlist the same way a folder scan is described."""
    source = probe_source(url, limit=limit)
    return {
        "source_root": source.source_url,
        "count": len(source.entries),
        "total_size_mb": 0,
        "is_url": True,
        "title": source.title,
        "total_duration": format_duration_human(source.total_duration),
        "files": [
            {
                "relative_path": f"{e.index:03d}. {e.title}",
                "size_mb": 0,
                "absolute_path": e.url,
                "duration": format_duration_human(e.duration or 0),
            }
            for e in source.entries[:100]
        ],
    }


@app.post("/api/scan")
def scan_path(req: ScanRequest):
    """Scans a local path or a YouTube link and returns what would be processed."""
    if not req.path or not req.path.strip().strip('"').strip("'"):
        # Path("") is the current directory, so an empty box used to "scan" the
        # whole project folder and report success.
        raise HTTPException(status_code=400, detail="Enter a folder, a file, or a YouTube link first.")
    if is_url(req.path.strip().strip('"').strip("'")):
        try:
            return _scan_url(req.path.strip().strip('"').strip("'"))
        except YouTubeError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    p = Path(req.path.strip('"').strip("'"))
    if not p.exists():
        raise HTTPException(status_code=404, detail="Path does not exist on disk")

    raw_cfg = get_app_config()
    exts = list(raw_cfg.get("media_extensions", []))
    source_root, videos = scan_media(p, recursive=req.recursive, extensions=exts)

    total_bytes = sum(v.size_bytes for v in videos)
    return {
        "source_root": str(source_root),
        "count": len(videos),
        "total_size_mb": round(total_bytes / (1024 * 1024), 2),
        "files": [
            {
                "relative_path": v.relative_path,
                "size_mb": round(v.size_bytes / (1024 * 1024), 2),
                "absolute_path": str(v.absolute_path),
            }
            for v in videos[:100]  # first 100 for preview
        ]
    }


class TranscribeRequest(BaseModel):
    path: str
    model: Optional[str] = None
    device: Optional[str] = None
    compute_type: Optional[str] = None
    language: Optional[str] = None
    force: bool = False
    beam_size: Optional[int] = None
    batch_size: Optional[int] = None
    chunk_minutes: Optional[float] = None
    vad_filter: Optional[bool] = None
    initial_prompt: Optional[str] = None


class _ManagerLogHandler(logging.Handler):
    """Send pipeline log lines to the live UI log stream."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            manager.add_log(self.format(record))
        except Exception:
            pass


def run_url_worker(url: str, config_overrides: Dict[str, Any], force: bool = False) -> None:
    """Background worker for a YouTube link: captions first, Whisper second, OCR for frames."""
    from src.remote import run_remote_source
    from src.transcriber import Transcriber

    raw_cfg = get_app_config()
    tconfig = build_transcription_config(raw_cfg, config_overrides)
    handler = _ManagerLogHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger = logging.getLogger("video_transcriber")
    logger.addHandler(handler)

    holder: Dict[str, Any] = {}

    def transcriber_factory():
        if "t" not in holder:
            hardware = detect_hardware()
            device, compute_type = resolve_device_and_compute_type(
                tconfig.device, tconfig.compute_type, hardware
            )
            t = Transcriber(tconfig, device, compute_type, state_dir=_abs(raw_cfg.get("state_dir", "state")))
            t.load()
            holder["t"] = t
        return holder["t"]

    def on_progress(update: Dict[str, Any]) -> None:
        with manager.lock:
            for key, value in update.items():
                setattr(manager, key, value)

    try:
        manager.active = True
        manager.status = "scanning"
        manager.source_path = url
        manager.job_start_time = time.time()
        exit_code = run_remote_source(
            url=url,
            transcriber_factory=transcriber_factory,
            tconfig=tconfig,
            raw_config=raw_cfg,
            output_dir=_abs(raw_cfg.get("output_dir", "transcripts")),
            state_dir=_abs(raw_cfg.get("state_dir", "state")),
            work_dir=_abs(raw_cfg.get("work_dir", "work")),
            captions_enabled=bool(raw_cfg.get("captions_enabled", True)),
            caption_langs=str(raw_cfg.get("caption_langs", "en,ar")),
            ocr_enabled=bool(raw_cfg.get("ocr_enabled", True)),
            ocr_interval=float(raw_cfg.get("ocr_interval", 3.0)),
            ocr_langs=str(raw_cfg.get("ocr_langs", "eng+ara")),
            ocr_max_frames=int(raw_cfg.get("ocr_max_frames", 4000)),
            ocr_min_confidence=float(raw_cfg.get("ocr_min_confidence", 45.0)),
            max_height=int(raw_cfg.get("max_height", 480)),
            create_txt=bool(raw_cfg.get("create_txt", True)),
            create_srt=bool(raw_cfg.get("create_srt", True)),
            create_vtt=bool(raw_cfg.get("create_vtt", True)),
            create_json=bool(raw_cfg.get("create_json", True)),
            force=force,
            should_cancel=lambda: manager.cancel_requested,
            progress_cb=on_progress,
        )
        if manager.cancel_requested:
            manager.status = "cancelled"
            manager.add_log("⏹ Transcription cancelled by user.")
        elif exit_code == 0:
            manager.status = "complete"
            manager.total_percent = 100.0
            manager.file_percent = 100.0
            manager.add_log("✅ Finished.")
        else:
            manager.status = "error"
            manager.error = f"Playlist finished with errors (exit code {exit_code})."
            manager.add_log(f"⚠️ {manager.error}")
    except Exception as exc:  # surface the reason in the UI instead of a silent dead job
        manager.status = "error"
        manager.error = str(exc)
        manager.add_log(f"❌ {exc}")
    finally:
        manager.active = False
        logger.removeHandler(handler)


def _abs(value: Any) -> Path:
    p = Path(value)
    return p if p.is_absolute() else PROJECT_ROOT / p


@app.post("/api/transcribe")
def start_transcribe(req: TranscribeRequest):
    """Starts a transcription job in a background thread."""
    if manager.active:
        raise HTTPException(status_code=409, detail="A transcription job is already running")

    raw_target = req.path.strip().strip('"').strip("'")
    if not raw_target:
        raise HTTPException(status_code=400, detail="Enter a folder, a file, or a YouTube link first.")
    if is_url(raw_target):
        overrides = {
            "model": req.model, "device": req.device, "compute_type": req.compute_type,
            "language": req.language if req.language and req.language != "auto" else None,
            "beam_size": req.beam_size, "batch_size": req.batch_size,
            "chunk_minutes": req.chunk_minutes, "vad_filter": req.vad_filter,
            "initial_prompt": req.initial_prompt,
        }
        overrides = {k: v for k, v in overrides.items() if v is not None}
        manager.reset()
        worker = threading.Thread(
            target=run_url_worker, args=(raw_target, overrides, req.force), daemon=True
        )
        manager.worker_thread = worker
        worker.start()
        return {"status": "started", "path": raw_target, "is_url": True}

    p = Path(req.path.strip('"').strip("'"))
    if not p.exists():
        raise HTTPException(status_code=404, detail="Target path not found")

    overrides = {
        "model": req.model,
        "device": req.device,
        "compute_type": req.compute_type,
        "language": req.language if req.language and req.language != "auto" else None,
        "beam_size": req.beam_size,
        "batch_size": req.batch_size,
        "chunk_minutes": req.chunk_minutes,
        "vad_filter": req.vad_filter,
        "initial_prompt": req.initial_prompt,
    }
    # filter out None
    overrides = {k: v for k, v in overrides.items() if v is not None}

    manager.reset()
    worker = threading.Thread(
        target=run_transcription_worker,
        args=(str(p), overrides, req.force),
        daemon=True,
    )
    manager.worker_thread = worker
    worker.start()

    return {"status": "started", "path": str(p)}


@app.post("/api/transcribe/cancel")
def cancel_transcribe():
    """Cancels the current running transcription job."""
    if not manager.active:
        return {"status": "idle"}
    manager.cancel_requested = True
    manager.add_log("Cancel requested. Halting worker after current step...")
    return {"status": "cancelling"}


@app.get("/api/progress")
async def stream_progress(request: Request):
    """SSE endpoint streaming live progress to the frontend."""
    async def event_generator():
        while True:
            if await request.is_disconnected():
                break

            data = manager.snapshot()
            yield {
                "event": "progress",
                "data": json.dumps(data),
            }
            await asyncio.sleep(0.4)

    return EventSourceResponse(event_generator())


@app.get("/api/stats")
def get_stats():
    """Returns general metrics and stats about transcripts."""
    transcripts_dir = PROJECT_ROOT / "transcripts"
    state_dir = PROJECT_ROOT / "state"

    total_runs = 0
    total_files = 0
    total_duration_sec = 0.0
    runs = []

    if transcripts_dir.exists():
        for item in transcripts_dir.iterdir():
            if item.is_dir():
                total_runs += 1
                txt_files = list(item.rglob("*.txt"))
                json_files = list(item.rglob("*.json"))
                runs.append({
                    "name": item.name,
                    "txt_count": len(txt_files),
                    "json_count": len(json_files),
                    "path": str(item),
                })

    return {
        "total_runs": total_runs,
        "runs": runs,
    }


@app.get("/api/transcripts")
def list_transcripts():
    """Lists all completed transcript directories and their details."""
    transcripts_dir = PROJECT_ROOT / "transcripts"
    if not transcripts_dir.exists():
        return []

    result = []
    for d in sorted(transcripts_dir.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True):
        if not d.is_dir():
            continue

        master = d / "MASTER_TRANSCRIPT.txt"
        files = []
        for f in d.rglob("*"):
            if f.is_file() and f.suffix in {".txt", ".srt", ".vtt", ".json"} and f.name != "MASTER_TRANSCRIPT.txt":
                files.append({
                    "name": f.name,
                    "rel_path": str(f.relative_to(d)),
                    "format": f.suffix.lstrip("."),
                    "size_kb": round(f.stat().st_size / 1024, 1),
                })

        result.append({
            "folder_name": d.name,
            "has_master": master.exists(),
            "file_count": len(files),
            "files": files,
            "modified": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(d.stat().st_mtime)),
        })

    return result


@app.get("/api/transcripts/{folder_name}/view")
def view_transcript_data(folder_name: str, rel_path: Optional[str] = None):
    """Returns parsed segments and transcript content for the interactive studio viewer."""
    folder = PROJECT_ROOT / "transcripts" / folder_name
    if not folder.exists():
        raise HTTPException(status_code=404, detail="Transcript folder not found")

    target_json = None
    if rel_path:
        candidate = folder / rel_path
        if candidate.suffix == ".json" and candidate.exists():
            target_json = candidate
        else:
            # Look for matching json
            base_cand = candidate.with_suffix(".json")
            if base_cand.exists():
                target_json = base_cand

    if not target_json:
        # Find first available JSON file in the folder
        jsons = list(folder.rglob("*.json"))
        if jsons:
            target_json = jsons[0]

    if not target_json or not target_json.exists():
        # Fallback to TXT or master
        master = folder / "MASTER_TRANSCRIPT.txt"
        if master.exists():
            return {
                "title": folder_name,
                "is_master": True,
                "text": master.read_text(encoding="utf-8", errors="replace"),
                "segments": [],
            }
        raise HTTPException(status_code=404, detail="No transcript data found")

    try:
        data = json.loads(target_json.read_text(encoding="utf-8"))
        video_val = data.get("video")
        video_path = data.get("absolute_path")
        if not video_path:
            if isinstance(video_val, dict):
                video_path = video_val.get("absolute_path")
            elif isinstance(video_val, str):
                video_path = video_val

        return {
            "title": target_json.stem,
            "video_path": video_path,
            "duration": data.get("duration", 0),
            "language": data.get("language", "unknown"),
            "model": data.get("model", ""),
            "segments": data.get("segments", []),
            "raw_text": " ".join(s.get("text", "").strip() for s in data.get("segments", [])),
        }
    except Exception as e:
        logger.exception("Failed to read transcript json")
        raise HTTPException(status_code=500, detail=f"Failed to read transcript: {e}")



@app.get("/api/transcripts/{folder_name}/file/{format_type}")
def get_transcript_raw_file(folder_name: str, format_type: str, rel_path: Optional[str] = None):
    """Downloads or reads raw file by format (txt, srt, vtt, json, master)."""
    folder = PROJECT_ROOT / "transcripts" / folder_name
    if not folder.exists():
        raise HTTPException(status_code=404, detail="Folder not found")

    if format_type == "master":
        target = folder / "MASTER_TRANSCRIPT.txt"
    else:
        ext = f".{format_type}"
        if rel_path:
            target = (folder / rel_path).with_suffix(ext)
        else:
            matches = list(folder.rglob(f"*{ext}"))
            target = matches[0] if matches else None

    if not target or not target.exists():
        raise HTTPException(status_code=404, detail="File not found")

    return FileResponse(path=target, filename=target.name)


@app.get("/api/media/stream")
def stream_media_file(path: str):
    """Streams a local video or audio file with HTTP Range support for in-browser playback."""
    clean_path = path.strip('"').strip("'")
    p = Path(clean_path)
    if not p.exists() or not p.is_file():
        raise HTTPException(status_code=404, detail=f"Media file not found on disk: {clean_path}")

    import mimetypes
    mime, _ = mimetypes.guess_type(str(p))
    if not mime:
        ext = p.suffix.lower()
        if ext in {".mp4", ".m4v", ".mov", ".mkv", ".webm"}:
            mime = "video/mp4"
        elif ext in {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"}:
            mime = "audio/mpeg"
        else:
            mime = "application/octet-stream"

    return FileResponse(path=p, media_type=mime)


class EditTranscriptRequest(BaseModel):
    rel_path: Optional[str] = None
    segments: List[Dict[str, Any]]


@app.put("/api/transcripts/{folder_name}/edit")
def edit_transcript_data(folder_name: str, req: EditTranscriptRequest):
    """Saves modified segments and regenerates outputs (JSON, TXT, SRT, VTT)."""
    folder = PROJECT_ROOT / "transcripts" / folder_name
    if not folder.exists():
        raise HTTPException(status_code=404, detail="Transcript folder not found")

    target_json = None
    if req.rel_path:
        cand = folder / req.rel_path
        if cand.suffix == ".json" and cand.exists():
            target_json = cand
        elif cand.with_suffix(".json").exists():
            target_json = cand.with_suffix(".json")

    if not target_json:
        jsons = list(folder.rglob("*.json"))
        if jsons:
            target_json = jsons[0]

    if not target_json or not target_json.exists():
        raise HTTPException(status_code=404, detail="Target JSON not found to update")

    data = json.loads(target_json.read_text(encoding="utf-8"))
    data["segments"] = req.segments
    target_json.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    from src.output import rebuild_master_from_folder, render_txt, render_srt, render_vtt
    from src.models import TranscriptSegment

    seg_objs = [
        TranscriptSegment(start=float(s.get("start", 0.0)), end=float(s.get("end", 0.0)), text=str(s.get("text", "")))
        for s in req.segments
    ]

    class RenderContainer:
        def __init__(self, segments):
            self.segments = segments

    container = RenderContainer(seg_objs)
    target_json.with_suffix(".txt").write_text(render_txt(container), encoding="utf-8")
    target_json.with_suffix(".srt").write_text(render_srt(container), encoding="utf-8")
    target_json.with_suffix(".vtt").write_text(render_vtt(container), encoding="utf-8")

    # The master is built from the JSON files; without this an edit left a
    # stale MASTER_TRANSCRIPT next to the corrected transcript.
    master = rebuild_master_from_folder(folder)

    return {
        "status": "saved",
        "file": target_json.name,
        "segments_count": len(seg_objs),
        "master_rebuilt": bool(master),
    }




# ---------------------------------------------------------------------------
# Mount React Production Build if available
# ---------------------------------------------------------------------------
frontend_dist = PROJECT_ROOT / "frontend" / "dist"
if frontend_dist.exists():
    app.mount("/", StaticFiles(directory=str(frontend_dist), html=True), name="static")
else:
    # The API works without the built UI, but opening http://127.0.0.1:8000 used
    # to show a bare 404 with no explanation. Say what is missing and how to fix it.
    @app.get("/", response_class=HTMLResponse)
    def frontend_not_built():
        return HTMLResponse(
            """<!doctype html><html><head><meta charset="utf-8"><title>VideoTranscriber</title>
            <style>body{font-family:system-ui,sans-serif;max-width:640px;margin:60px auto;line-height:1.6;color:#111}
            code{background:#f3f3f3;padding:2px 6px;border-radius:4px}</style></head><body>
            <h1>VideoTranscriber API is running</h1>
            <p>The studio interface has not been built yet, so there is no page to show.
            The transcription API is live at <code>/api/*</code>.</p>
            <p>To build the interface once:</p>
            <pre><code>cd frontend
npm install
npm run build</code></pre>
            <p>Then reload this page. On Windows, <code>run_app.bat</code> does this for you.</p>
            </body></html>"""
        )


def main():
    import uvicorn
    import webbrowser

    port = 8000
    host = "127.0.0.1"
    url = f"http://{host}:{port}"
    logger.info("Starting VideoTranscriber Studio on %s", url)

    # Automatically open in default browser
    def open_browser():
        time.sleep(1.2)
        webbrowser.open(url)

    threading.Thread(target=open_browser, daemon=True).start()
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    main()
