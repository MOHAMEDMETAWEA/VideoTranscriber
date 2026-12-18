# VideoTranscriber — Project Reference Guide

> **Read this file first** before making any changes to the project.
> It covers everything: what the project does, how it's structured, how data flows, and what each module is responsible for.

---

## What This Project Does

VideoTranscriber is a **local, GPU-accelerated speech-to-text** tool. You give it a video/audio file (or a folder full of them), and it:

1. **Extracts audio** from each file using FFmpeg (chunked, bounded memory)
2. **Transcribes** each audio chunk using [Faster-Whisper](https://github.com/SYSTRAN/faster-whisper) (GPU batched inference or CPU fallback)
3. **Merges** overlapping chunks intelligently (deduplicates boundary speech)
4. **Writes outputs** in 4 formats: TXT, SRT, VTT, JSON
5. **Builds a Master Transcript** combining all completed videos into one file
6. **Tracks state** in SQLite so runs can be interrupted and resumed safely

Everything runs **100% locally** — no data leaves the machine.

---

## Architecture Overview

```
                         CLI Entry Point
                    main.py -> batch_transcribe.py
                              |
                              v
  +----------------------------------------------------------------+
  |                        src/ Package                             |
  |                                                                 |
  |  +----------+  +-----------+  +------------+  +--------------+ |
  |  | scanner  |  |  config   |  |  hardware  |  |   models     | |
  |  |          |  |           |  |            |  |              | |
  |  | Find     |  | Load      |  | Detect GPU |  | VideoFile    | |
  |  | media    |  | config    |  | /CPU/RAM   |  | Transcript   | |
  |  | files    |  | .json     |  | + compute  |  | Segment      | |
  |  |          |  | + CLI     |  | types      |  | Result       | |
  |  +----+-----+  +-----+----+  +------+-----+  | Config       | |
  |       |              |              |         | Record       | |
  |       v              v              v         +--------------+ |
  |  +------------------------------------------------------+     |
  |  |                    transcriber.py                     |     |
  |  |                                                       |     |
  |  |  1. Load WhisperModel (once per run)                 |     |
  |  |  2. For each video:                                  |     |
  |  |     a. Probe duration (ffprobe)                      |     |
  |  |     b. Extract audio chunks (audio.py -> ffmpeg)     |     |
  |  |     c. Transcribe each chunk (batched or sequential) |     |
  |  |     d. Save chunk checkpoint after each chunk        |     |
  |  |     e. Merge overlapping segments (merging.py)       |     |
  |  |     f. Return TranscriptResult                       |     |
  |  +----------------------------+-------------------------+     |
  |                               |                                |
  |       +-----------------------+------------------------+       |
  |       v                       v                        v       |
  |  +----------+  +--------------+  +--------------------+       |
  |  | audio.py |  | merging.py   |  | checkpoints.py     |       |
  |  |          |  |              |  |                    |       |
  |  | ffprobe  |  | Jaccard text |  | decide_plan()      |       |
  |  | duration |  | similarity   |  | PROCESS/SKIP/      |       |
  |  |          |  | + timing     |  | REPROCESS/FORCE    |       |
  |  | ffmpeg   |  | dedup across |  |                    |       |
  |  | chunked  |  | chunk bounds |  | state_db_path()    |       |
  |  | WAV      |  |              |  | output_root_for_   |       |
  |  | extract  |  |              |  | source()           |       |
  |  +----------+  +--------------+  +--------------------+       |
  |                                                                 |
  |  +--------------+  +------------------+  +------------------+  |
  |  | database.py  |  |   output.py      |  |   utils.py       |  |
  |  |              |  |                  |  |                  |  |
  |  | StateDB      |  | render_txt()     |  | setup_logging()  |  |
  |  | (SQLite WAL) |  | render_srt()     |  | format_hms()     |  |
  |  |              |  | render_vtt()     |  | format_srt/vtt() |  |
  |  | mark_pending |  | render_json()    |  | atomic_write()   |  |
  |  | mark_in_prog |  | write_outputs()  |  | safe_component() |  |
  |  | mark_complete|  | build_master_    |  | to_safe_path()   |  |
  |  | mark_failed  |  | transcript()     |  |                  |  |
  |  +--------------+  +------------------+  +------------------+  |
  +----------------------------------------------------------------+
```

---

## Module-by-Module Breakdown

### `main.py`
**Role**: Thin CLI entry point. Adds project root to `sys.path` and calls `batch_transcribe.main()`.

### `batch_transcribe.py`
**Role**: The main orchestrator. This is where the entire pipeline runs.

**Key flow** (inside `main()`):
1. Parse CLI args (`build_arg_parser()`)
2. Load config: `load_raw_config()` + `build_transcription_config()`
3. Scan media: `scan_media()` -> returns `(source_root, [VideoFile])`
4. Open SQLite state DB: `open_state_db()`
5. Detect hardware: `detect_hardware()` -> `resolve_device_and_compute_type()`
6. Decide plan per video: `decide_plan()` -> PROCESS / SKIP / REPROCESS / FORCE
7. Load Whisper model: `Transcriber.load()`
8. For each video to process:
   - `transcriber.transcribe(video)` -> `TranscriptResult`
   - `write_video_outputs(result)` -> writes TXT/SRT/VTT/JSON
   - `db.mark_complete(video)`
9. Rebuild master transcript: `build_master_transcript()`
10. Print summary

**Important**: Returns exit code 0 (success), 1 (some failures), 2 (config/scan error), 3 (model load error).

### `src/models.py`
**Role**: All shared data structures. No logic, just dataclasses and enums.

| Class | Purpose |
|-------|---------|
| `ProcessingStatus` | Enum: `PENDING`, `IN_PROGRESS`, `COMPLETE`, `FAILED` |
| `VideoFile` | One discovered file: `absolute_path`, `relative_path`, `size_bytes`, `mtime` |
| `TranscriptSegment` | One timed speech chunk: `start`, `end`, `text`, optional `words` |
| `TranscriptResult` | Complete output for one video: `video`, `duration`, `language`, `segments[]`, model info |
| `HardwareInfo` | GPU/CPU detection results |
| `TranscriptionConfig` | All user-controllable settings (model, device, VAD params, chunk size, etc.) |
| `ProcessingRecord` | SQLite row: extends VideoFile with status, timestamps, output paths, errors |

### `src/scanner.py`
**Role**: Discovers media files. Handles both single-file and directory modes.

**Key function**: `scan_media(source, recursive, extensions)` -> `(source_root, [VideoFile])`
- Single file -> `source_root = file.parent`, returns list with one VideoFile
- Directory -> recursively finds all matching extensions, sorts by relative path

### `src/config.py`
**Role**: Loads `config.json`, merges with defaults, applies CLI overrides.

**Key functions**:
- `load_raw_config(path)` -> dict (defaults + JSON file)
- `build_transcription_config(raw, overrides)` -> `TranscriptionConfig`

### `src/hardware.py`
**Role**: Detects CUDA GPUs, CPU cores, RAM. Sets up Windows CUDA DLL paths.

**Key functions**:
- `detect_hardware()` -> `HardwareInfo` (never raises)
- `resolve_device_and_compute_type(device, compute_type, hardware)` -> `(device, compute_type)` concrete pair
- Automatic fallback: `auto` -> prefers CUDA if available, falls back to CPU
- Compute type preference: GPU: `float16 > int8_float16 > int8 > float32`, CPU: `int8 > int8_float32 > float32`

### `src/audio.py`
**Role**: FFmpeg-backed audio probing and chunked extraction.

**Key functions**:
- `probe_duration_seconds(path)` -> float (via ffprobe, no decoding)
- `has_audio_stream(path)` -> bool
- `iter_audio_chunks(path, chunk_seconds, work_dir, overlap)` -> yields `(start, end, wav_path)`
  - Extracts mono 16kHz WAV chunks (what Whisper expects)
  - Adjacent chunks overlap by `overlap_seconds` to avoid clipping sentences at boundaries

### `src/transcriber.py`
**Role**: Core transcription engine. Loads Whisper model once, transcribes all videos.

**Key class**: `Transcriber`
- `__init__(config, device, compute_type, state_dir)` — stores settings
- `load()` — loads `WhisperModel` + optional `BatchedInferencePipeline`. Falls back to CPU if CUDA fails.
- `transcribe(video, on_chunk_progress)` -> `TranscriptResult`
  - Chunk-level checkpointing: saves progress to `state/chunks/<name>_<hash>.json` after each chunk
  - On resume: skips already-checkpointed chunks
  - Anti-hallucination: VAD filter + `repetition_penalty=1.2` + `no_repeat_ngram_size=3`
  - OOM detection: if CUDA OOM, raises clear error suggesting smaller model/compute type

**Error classes**: `TranscriptionError`, `ModelLoadError`

### `src/merging.py`
**Role**: Deduplicates speech in overlapping chunk boundaries.

**Algorithm**: For segments in the overlap region, compares Jaccard text similarity + timing overlap. Similarity > 0.5 = duplicate -> keeps the version from the earlier chunk (more left context = more accurate).

### `src/database.py`
**Role**: SQLite state tracking. One DB per source folder. WAL mode for crash safety.

**Key class**: `StateDB`
- `mark_pending(video)` — initial state
- `mark_in_progress(video, model, device, compute_type)` — started processing
- `mark_complete(video, language, duration, output paths)` — done
- `mark_failed(video, error)` — failed after all retries
- `get(relative_path)` -> `ProcessingRecord` or None
- `all_records()` / `completed_records()` -> list of records

**Schema** (table `videos`): `relative_path` (PK), `absolute_path`, `size_bytes`, `mtime`, `status`, timestamps, model info, output paths, errors.

### `src/checkpoints.py`
**Role**: Resume/skip decisions at the video level.

**Key function**: `decide_plan(video, db, force)` -> `Plan`
- `PROCESS` — not started, or previously failed -> (re)try
- `SKIP_COMPLETE` — already done and file unchanged -> skip
- `REPROCESS_CHANGED` — was complete but file changed (size/mtime differ) -> redo
- `FORCE_REPROCESS` — user passed `--force`

Also: `state_db_path()` and `output_root_for_source()` — deterministic path generation using SHA1 hash of source path.

### `src/output.py`
**Role**: Renders and writes all output formats.

**Renderers**: `render_txt()`, `render_srt()`, `render_vtt()`, `render_json()` — each takes a `TranscriptResult` and returns a string.

**Key functions**:
- `write_video_outputs(result, output_root, create_*)` -> dict of written paths
- `build_master_transcript(source_root, output_root, completed)` — rebuilds from JSON files (source of truth), never appends

### `src/utils.py`
**Role**: Dependency-free helpers.

| Function | Purpose |
|----------|---------|
| `setup_logging()` | Console (INFO+) + file (DEBUG+) with UTF-8 |
| `get_logger()` | Returns the app-wide logger |
| `format_hms(seconds)` | `seconds -> "01:15:30"` |
| `format_srt_timestamp()` | `seconds -> "01:15:30,500"` |
| `format_vtt_timestamp()` | `seconds -> "01:15:30.500"` |
| `format_duration_human()` | `seconds -> "1h 15m 30s"` |
| `atomic_write_text()` | Write-to-temp-then-rename (crash-safe) |
| `safe_component()` | Strip Windows-invalid chars from path components |
| `to_safe_path()` | Add `\\?\` prefix for long Windows paths |

---

## Data Flow

```
Input (file/folder)
    |
    v
scan_media() --> [VideoFile, VideoFile, ...]
    |
    v
For each VideoFile:
    |
    +--> decide_plan() --> SKIP? --> skip
    |
    +--> db.mark_in_progress()
    |
    +--> transcriber.transcribe(video)
    |       |
    |       +--> probe_duration_seconds() --> duration
    |       |
    |       +--> iter_audio_chunks() --> yields (start, end, wav_path)
    |       |       |
    |       |       +--> For each chunk:
    |       |               +--> Check checkpoint cache (resume?)
    |       |               +--> model.transcribe(wav) --> segments
    |       |               +--> Save chunk checkpoint
    |       |               +--> on_chunk_progress callback
    |       |
    |       +--> merge_overlapping_segments() --> [TranscriptSegment]
    |       |
    |       +--> return TranscriptResult
    |
    +--> write_video_outputs() --> TXT, SRT, VTT, JSON files
    |
    +--> db.mark_complete()

After all videos:
    +--> build_master_transcript() --> MASTER_TRANSCRIPT.txt
```

---

## Directory Structure

```
VideoTranscriber/
+-- main.py                  # CLI entry point
+-- batch_transcribe.py      # Main orchestrator (449 lines)
+-- config.json              # User-editable defaults
+-- requirements.txt         # Python dependencies
+-- README.md                # User documentation
|
+-- src/                     # Core library
|   +-- __init__.py
|   +-- models.py            # Data structures (VideoFile, TranscriptResult, etc.)
|   +-- scanner.py           # Media file discovery
|   +-- config.py            # Config loading + merging
|   +-- hardware.py          # GPU/CPU detection
|   +-- audio.py             # FFmpeg audio extraction
|   +-- transcriber.py       # Whisper transcription engine
|   +-- merging.py           # Overlap deduplication
|   +-- checkpoints.py       # Resume/skip decisions
|   +-- database.py          # SQLite state tracking
|   +-- output.py            # Output format renderers
|   +-- utils.py             # Logging, formatting, atomic writes
|
+-- state/                   # SQLite DBs + chunk checkpoints
|   +-- <source>_<hash>.db   # One DB per source folder
|   +-- chunks/              # In-progress chunk JSONs
|
+-- transcripts/             # Generated outputs
|   +-- <source>_<hash>/
|       +-- <subfolders mirroring source>/
|       |   +-- video.txt
|       |   +-- video.srt
|       |   +-- video.vtt
|       |   +-- video.json
|       +-- MASTER_TRANSCRIPT.txt
|
+-- logs/                    # Run logs (run_YYYYMMDD_HHMMSS.log)
+-- work/                    # Temporary scratch (cleaned up)
+-- tests/                   # 53 unit + integration tests
```

---

## Configuration Reference (config.json)

| Key | Type | Default | Description |
|-----|------|---------|-------------|
| `model` | string | `"turbo"` | Whisper model: tiny, base, small, medium, large-v3, turbo |
| `device` | string | `"auto"` | `auto` (prefer GPU), `cuda`, or `cpu` |
| `compute_type` | string | `"auto"` | `auto`, `float16`, `int8_float16`, `int8`, `float32` |
| `language` | string/null | `null` | Force language code (e.g. `"en"`, `"ar"`) or null for auto-detect |
| `beam_size` | int | `1` | Beam search width (1 = greedy/fast) |
| `batch_size` | int | `8` | GPU batched inference batch size |
| `vad_filter` | bool | `true` | Enable Voice Activity Detection |
| `vad_parameters` | object | see below | VAD tuning parameters |
| `temperature` | float | `0.0` | Sampling temperature (0 = deterministic) |
| `word_timestamps` | bool | `false` | Per-word timing |
| `chunk_minutes` | float | `20.0` | Audio chunk length for long videos |
| `chunk_overlap_seconds` | float | `10.0` | Overlap between chunks |
| `max_retries` | int | `3` | Retry attempts per failed file |
| `recursive` | bool | `true` | Scan subfolders |
| `create_txt/srt/vtt/json` | bool | `true` | Enable/disable output formats |
| `media_extensions` | array | (20 formats) | Recognized file extensions |
| `output_dir` | string | `"transcripts"` | Output root directory |
| `state_dir` | string | `"state"` | State DB directory |
| `log_dir` | string | `"logs"` | Log file directory |

**VAD parameters** (conservative to avoid dropping quiet speech):
```json
{
  "min_silence_duration_ms": 500,
  "speech_pad_ms": 400,
  "threshold": 0.5
}
```

**Anti-hallucination settings**:
- `repetition_penalty`: `1.2` — penalizes repeated tokens
- `no_repeat_ngram_size`: `3` — prevents 3-gram repetition loops
- `no_speech_threshold`: `0.6` — ignores low-confidence non-speech
- `condition_on_previous_text`: `false` — prevents error propagation between chunks

---

## Key Design Decisions

1. **Chunked Processing**: Audio is split into 20-min chunks (configurable) to bound memory. Each chunk is extracted as mono 16kHz WAV, transcribed, then deleted.

2. **Overlap Merging**: Adjacent chunks overlap by 10 seconds. The merging algorithm uses Jaccard text similarity + timing overlap to deduplicate boundary speech.

3. **Chunk-Level Checkpointing**: After each chunk is transcribed, results are saved to `state/chunks/`. On resume, completed chunks are skipped. The checkpoint file is deleted only on full success.

4. **Atomic Writes**: All output files are written via temp-file + `os.replace()`. A file is either "not there" or "fully written" — never half-written.

5. **One DB Per Source**: Each source folder gets its own SQLite database. WAL mode + FULL synchronous ensures crash safety.

6. **Never Translate**: The `task` is always `"transcribe"` — never `"translate"`. The tool preserves the original spoken language.

7. **GPU Fallback**: If CUDA model loading fails, automatically retries on CPU with `int8`. If `device="auto"`, silently uses CPU when no GPU is found.

---

## Dependencies

| Package | Version | Purpose |
|---------|---------|---------|
| `faster-whisper` | >=1.1.0 | Core transcription engine |
| `ctranslate2` | >=4.5.0 | Optimized transformer inference |
| `tqdm` | >=4.66 | Progress bars |
| `psutil` | >=5.9 | Optional: RAM reporting |
| `pytest` | >=7.4 | Testing |

**External**: `ffmpeg` + `ffprobe` must be on PATH.

**Optional GPU**: `nvidia-cublas-cu12` + `nvidia-cudnn-cu12` for CUDA acceleration.

---

## Supported Media Formats

**Video**: `.mp4`, `.mkv`, `.avi`, `.mov`, `.webm`, `.m4v`, `.mpeg`, `.mpg`, `.wmv`, `.flv`, `.3gp`, `.ts`, `.m2ts`

**Audio**: `.mp3`, `.wav`, `.m4a`, `.flac`, `.aac`, `.ogg`, `.wma`

---

## How to Extend

- **Add new output format**: Add `render_xxx()` in `output.py`, wire it in `write_video_outputs()`
- **Add new CLI flag**: Add to `build_arg_parser()` in `batch_transcribe.py`, pass to config
- **Change transcription engine**: Replace `Transcriber` class in `transcriber.py`

---

## Web Architecture & Modern Studio Features

VideoTranscriber includes a full-featured web app running locally:
- **Backend**: `server.py` on FastAPI + Uvicorn (port 8000) with a multi-threaded `JobManager` and SSE progress stream at `/api/progress`.
- **Frontend**: React 18 + Vite workbench with custom TailwindCSS glassmorphism theme (`index.css`) supporting Arabic (RTL) and English (LTR).

### Key Frontend & Pipeline Capabilities:
1. **TranscribeHub**:
   - Drag-and-drop file/folder path input.
   - Initial Prompt with 1-click domain preset chips (Networking/Cisco, Programming, Arabic Lectures, Medical).
   - Real-time ETA, elapsed time, speed telemetry (e.g. `12.5x Realtime`), and file progress.
   - Collapsible performance tips guide.
2. **TranscriptStudio**:
   - Split playlist with Master Transcript and per-video JSON transcripts.
   - Synchronized media player with timestamp jump button.
   - Interactive Find & Replace All tool for instant batch correction of misrecognized jargon.
   - Click-to-toggle export menu for TXT, SRT, VTT, JSON, and Master files.
   - Real-time search keyword highlighting.
3. **Speed & Accuracy Engine Enhancements**:
   - `beam_size: 1` greedy decoding for `turbo` model providing 3x–4x speedup (up to 15x realtime on NVIDIA T1200 GPU).
   - `clean_transcript_segment()` purges Cyrillic artifacts, repeated token loops, and punctuation bursts.
   - `hallucination_silence_threshold: 2.0` prevents phantom text during silence.
   - `repetition_penalty: 1.15` and `no_repeat_ngram_size: 3` prevent infinite repetitive hallucination loops.

