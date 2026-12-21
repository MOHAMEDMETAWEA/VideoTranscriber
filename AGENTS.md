# AGENTS.md — VideoTranscriber Architecture & Developer Context

> **Note for AI Assistants & Agents**:
> Read this file first. It contains the complete architectural map, current code state, pipeline mechanics, and execution conventions for VideoTranscriber. You do **not** need to scan or inspect all repository files to understand the project structure.

---

## 1. Project Mission & Technology Stack

**VideoTranscriber** is a high-speed, 100% private, local batch audio/video transcription and subtitling suite with state resumption, chunk-level checkpointing, and an interactive studio UI.

- **Transcription Core**: `faster-whisper` (CTranslate2) with GPU acceleration via CUDA 12 (`int8_float16` or `float16`).
- **Audio Processing**: `ffmpeg` / `ffprobe` chunked streaming extraction at 16kHz mono.
- **Backend API**: Python 3.10+ `FastAPI`, `Uvicorn`, Server-Sent Events (SSE), SQLite (WAL mode).
- **Frontend App**: React 18, Vite, TailwindCSS, Lucide-React, Glassmorphism dark workbench theme with full RTL/LTR (Arabic & English) support.
- **Virtual Environment**: `.venv` in project root (`.venv\Scripts\python.exe`).

---

## 2. Directory Layout & File Responsibilities

```text
VideoTranscriber/
├── AGENTS.md                   # THIS FILE — Architectural source of truth for agents
├── PROJECT_STRUCTURE.md        # Comprehensive file-by-file reference
├── README.md                   # User guide and quick start
├── config.json                 # Active system configuration & defaults
├── requirements.txt            # Python dependencies (faster-whisper, fastapi, uvicorn, etc.)
├── run_app.bat                 # One-click Windows launcher (backend + frontend)
├── batch_transcribe.py         # Full-featured CLI batch transcription runner
├── main.py                     # CLI alias entry point
├── server.py                   # FastAPI backend server & JobManager (Port 8000)
│
├── src/                        # Core Python Engine
│   ├── __init__.py             # Package marker
│   ├── models.py               # Shared Dataclasses (VideoFile, TranscriptSegment, etc.)
│   ├── config.py               # Config loader, JSON merger & CLI overrides
│   ├── hardware.py             # Hardware telemetry & CUDA DLL path registration
│   ├── audio.py                # FFprobe duration/audio check & FFmpeg chunking
│   ├── transcriber.py          # Faster-Whisper & BatchedInferencePipeline engine
│   ├── merging.py              # Overlapping segment deduplication algorithm
│   ├── database.py             # SQLite WAL database for file lifecycle tracking
│   ├── checkpoints.py          # State DB resolution and Skip/Resume decision planner
│   ├── output.py               # Exporters: TXT, SRT, VTT, JSON, and MASTER_TRANSCRIPT
│   ├── scanner.py              # Recursive media file discovery
│   ├── youtube.py              # yt-dlp: playlist expansion, captions, media download
│   ├── ocr.py                  # Frame sampling + Tesseract for on-screen text
│   ├── remote.py               # YouTube run orchestration (captions -> whisper -> OCR)
│   └── utils.py                # Timestamp formatters, atomic writers, clean_transcript_segment
│
├── frontend/                   # Modern React Workbench UI
│   ├── package.json            # Node dependencies
│   ├── vite.config.js          # Vite config with backend proxy (/api -> localhost:8000)
│   ├── tailwind.config.js      # Custom theme colors and layout tokens
│   ├── index.html              # HTML entry point with Cairo / Inter fonts
│   └── src/
│       ├── main.jsx            # React root mount
│       ├── App.jsx             # Top-level state, SSE subscription, tabs & shortcuts
│       ├── index.css           # Glassmorphism tokens, progress animations, scrollbars
│       └── components/
│           ├── TranscribeHub.jsx    # Queue, dropzone, domain prompt presets, live monitor
│           ├── TranscriptStudio.jsx # Editor, find & replace, click export, audio sync
│           ├── Dashboard.jsx        # Telemetry cards, hardware stats, recent runs
│           ├── MediaPlayerBar.jsx   # Audio player synced with transcript timestamps
│           ├── SettingsModal.jsx    # Advanced engine parameters dialog
│           └── SidebarRail.jsx      # Compact docked navigation rail
│
├── state/                      # SQLite DBs (*.db) tracking processing state per source
├── transcripts/                # Generated output folders (<source_folder>_<hash>/)
├── logs/                       # Rotating run logs (run_YYYYMMDD_HHMMSS.log)
└── tests/                      # Pytest test suite covering the entire pipeline
```

---

## 3. Core Execution Pipeline

```mermaid
graph TD
    A[Input Path: Folder or File] --> B[src/scanner.py: scan_media]
    B --> C[src/database.py: State SQLite WAL DB]
    C --> D{Already Complete?}
    D -- Yes --> E[Skip Video]
    D -- No --> F[src/audio.py: FFmpeg 15-min Chunks with 5s Overlap]
    F --> G[src/transcriber.py: Transcriber.load]
    G --> H[faster_whisper: BatchedInferencePipeline GPU]
    H --> I[src/utils.py: clean_transcript_segment]
    I --> J[Save Chunk Checkpoint to state/chunks/]
    J --> K[src/merging.py: merge_overlapping_segments]
    K --> L[src/output.py: Write TXT, SRT, VTT, JSON]
    L --> M[src/database.py: Mark Complete]
    M --> N[src/output.py: Rebuild MASTER_TRANSCRIPT.txt]
```

---

## 4. Transcription Accuracy & Speed Optimization Guidelines

### Why did transcription take long before?
1. **Beam Search vs Greedy**: Setting `beam_size: 5` forces 5 decoding passes per token. On the `turbo` model, setting `beam_size: 1` increases speed by **3x to 4x** (achieving 10x–15x realtime speed on NVIDIA T1200 GPU) without losing accuracy.
2. **Batch Size**: `batch_size: 16` allows GPU tensor cores to run saturated batches rather than idle sequential inferences.
3. **Chunk Overlap**: Overlap reduced to `5.0s` avoids re-transcribing unnecessary audio across boundaries.

### Why were there "errors in what said"?
1. **Code-switching (Arabic lectures with English IT/Networking terms)**:
   - Whisper transcribing Arabic without vocabulary priming writes English acronyms phonetically in Arabic (e.g., *الطبيب* instead of *Topic*, or *تسبهيد* instead of *TCP Header*).
   - **Fix**: The `initial_prompt` passed into Whisper decoder guides it with standard terminology (`Huawei HCIA, Cisco CCNA, Router, Switch, IP, VLAN, OSPF, TCP, UDP, Encapsulation`).
   - Quick preset chips are exposed directly on the `TranscribeHub` UI.
2. **Whisper Cyrillic Glitches & Repetition Loops**:
   - `clean_transcript_segment` automatically purges stray Cyrillic hallucinations (like `компьютers` -> `computers`) and eliminates repeat token loops.
   - `repetition_penalty: 1.15` and `no_repeat_ngram_size: 3` block hallucination loops.
   - `hallucination_silence_threshold: 2.0` prevents phantom text during pauses.
3. **Find & Replace Tool**:
   - `TranscriptStudio.jsx` includes a built-in "Find & Replace All" tool, allowing users to fix any misrecognized words across the entire video transcript in 1 click and save directly to disk.

---

## 5. API Reference (`server.py`)

- `GET /api/hardware`: Probed GPU name, VRAM (GB), CUDA status, RAM, CPU threads, models list.
- `GET /api/config` & `POST /api/config`: Read or update `config.json`.
- `POST /api/scan`: Request `{ path: string, recursive: bool }`. Returns file count, total size MB, preview list.
- `POST /api/transcribe`: Starts background worker thread. Body: `{ path, model, device, compute_type, language, force, beam_size, batch_size, chunk_minutes, vad_filter, initial_prompt }`.
- `POST /api/transcribe/cancel`: Signals running job to safely pause and save chunk progress.
- `GET /api/progress`: SSE endpoint streaming `{ active, status, total_percent, file_percent, speed, elapsed_seconds, eta_seconds, logs, current_file, chunk_curr, chunk_total }`.
- `GET /api/transcripts`: Lists all processed folders under `transcripts/`.
- `GET /api/transcripts/{folder}/view`: Returns JSON payload with segments, duration, video path.
- `PUT /api/transcripts/{folder}/edit`: Saves user edits from TranscriptStudio to JSON, TXT, SRT, VTT.
- `GET /api/transcripts/{folder}/file/{format}`: Streams or downloads specific export file (`txt`, `srt`, `vtt`, `json`, `master`).
- `GET /api/stats`: Aggregated database statistics (total hours transcribed, files complete, storage).

---

## 6. How to Run & Validate

- **Start App**: Run `run_app.bat` or run backend (`.venv\Scripts\python server.py`) and frontend (`cd frontend && npm run dev`).
- **Build Frontend**: `cd frontend && npm run build` (outputs to `frontend/dist`).
- **Run Tests**: `.venv\Scripts\pytest -q` (runs test suite in `tests/`).
- **CLI Transcription**: `.venv\Scripts\python batch_transcribe.py "D:\Path\To\Videos"`
