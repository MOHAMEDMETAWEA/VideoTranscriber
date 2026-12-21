# VideoTranscriber

A local, high-quality, GPU-accelerated speech-to-text video and audio transcription application. Point it at a single video/audio file or an entire directory tree containing hundreds of media files, and it will automatically extract audio, transcribe with [Faster-Whisper](https://github.com/SYSTRAN/faster-whisper), generate complete timestamped transcripts in multiple formats (**TXT**, **SRT**, **VTT**, **JSON**), and build a consolidated **Master Transcript**.

---

## Key Features

- **No Spoken Words Lost**: Full transcription without summarization, shortening, or clipping.
- **Single File or Entire Folders**: Transcribe `lecture.mp4` or a folder with hundreds of videos with one command.
- **Hardware Acceleration**: Automatic NVIDIA GPU detection (CUDA) with automatic float16/int8 precision configuration and seamless fallback to CPU.
- **Long Video Architecture**: Safely processes 1-hour, 5-hour, 10-hour, or 20+ hour videos using chunked audio processing with bounded memory usage.
- **Intelligent Overlap Merging**: Overlaps chunk boundaries (default 10s) and deduplicates matching speech segments to avoid clipping sentences at chunk boundaries.
- **Chunk-Level Checkpointing & Resumption**: If interrupted (power failure, crash, Ctrl+C), restarts from the exact uncompleted chunk without re-transcribing earlier hours.
- **Multilingual Support**: Supports English, Arabic (including Egyptian Arabic), French, German, Spanish, Italian, Portuguese, Russian, Chinese, Japanese, Hindi, and 90+ other languages supported by Whisper models.
- **Output Formats**: Generates readable TXT with timestamps, SRT subtitles, WebVTT subtitles, structured JSON with full metadata, and a unified consolidated Master Transcript.
- **Word-Level Timestamps**: Configurable per-word timing support.
- **Conservative VAD**: Voice Activity Detection tuned conservatively (`speech_pad_ms=400`, `threshold=0.35`) to avoid dropping quiet speech or word beginnings/endings.
- **Automatic Retries**: Retries recoverable errors with backoff (up to 3 attempts).
- **Windows-First**: Full support for Windows paths, spaces, Unicode, and Arabic filenames (`محاضرة.mp4`).
- **100% Local & Private**: No data leaves your machine.

---

## Requirements

1. **Windows 10 / 11** (also runs on Linux and macOS).
2. **Python 3.10+** (recommended: inside a virtual environment).
3. **FFmpeg** installed and added to your `PATH` (`ffmpeg -version` should work in your terminal).
4. **NVIDIA GPU** (optional, recommended for fast transcription; CPU works automatically otherwise).

---

## Installation

Activate your virtual environment and install dependencies:

```bash
# In the VideoTranscriber directory:
pip install -r requirements.txt
```

### GPU Setup (NVIDIA CUDA)
For NVIDIA GPU acceleration on Windows:
```bash
pip install nvidia-cublas-cu12 nvidia-cudnn-cu12
```
The application automatically locates and initializes the CUDA libraries on startup.

---

## Quick Start

### Mode 1 — Single Video or Audio File
```bash
python main.py --input "D:\Videos\lecture.mp4"
```
Or directly:
```bash
python main.py "D:\Videos\lecture.mp4"
```

### Mode 2 — Directory with Many Videos
```bash
python main.py --input "D:\Videos\CourseFolder"
```

---

## CLI Options

| Flag | Description | Default |
|---|---|---|
| `-i`, `--input PATH` | Input video/audio file or folder path | Required |
| `--model NAME` | Whisper model: `tiny`, `base`, `small`, `medium`, `large-v3` | `small` |
| `--device {auto,cuda,cpu}` | Compute device (`auto` uses GPU if present) | `auto` |
| `--compute-type TYPE` | Precision: `float16`, `int8_float16`, `int8`, `float32` | `auto` |
| `--language CODE` | Force language code (e.g. `en`, `ar`, `fr`) or auto-detect | `auto` |
| `--output DIR` | Root output directory for transcripts | `transcripts/` |
| `--chunk-minutes N` | Length of audio chunks in minutes for long videos | `20.0` |
| `--chunk-overlap-seconds N` | Overlap between adjacent chunks in seconds | `10.0` |
| `--max-retries N` | Maximum retry attempts per failed file | `3` |
| `--force` | Reprocess files even if previously marked complete | `False` |
| `--dry-run` | Preview files to process without transcribing | `False` |
| `--resume` | Resume previous progress (enabled by default) | `True` |
| `--no-vtt` | Disable WebVTT (`.vtt`) subtitle generation | `False` |
| `--no-srt` | Disable SRT (`.srt`) subtitle generation | `False` |
| `--no-txt` | Disable plain text (`.txt`) generation | `False` |
| `--no-json` | Disable structured JSON (`.json`) generation | `False` |
| `--no-recursive` | Scan top-level folder only, not subfolders | `False` |
| `--verbose` | Show DEBUG-level logging in terminal | `False` |

---

## Examples

### 1. Transcribe with Specific Model and Language
```bash
python main.py --input "D:\Lectures\ArabicCourse" --model medium --language ar
```

### 2. Force CPU Execution
```bash
python main.py --input "D:\Videos\sample.mp4" --device cpu
```

### 3. Dry Run to Inspect Files
```bash
python main.py --input "D:\Videos\Course" --dry-run
```

### 4. Resume an Interrupted Run
Simply re-run the same command. Completed files are skipped, and multi-chunk videos resume from the latest saved chunk:
```bash
python main.py --input "D:\Videos\Course"
```

---

## Supported Formats

- **Video**: `.mp4`, `.mkv`, `.avi`, `.mov`, `.webm`, `.m4v`, `.mpeg`, `.mpg`, `.wmv`, `.flv`, `.3gp`, `.ts`, `.m2ts`
- **Audio**: `.mp3`, `.wav`, `.m4a`, `.flac`, `.aac`, `.ogg`, `.wma`

---

## Output Structure

Transcripts mirror your source directory structure under `transcripts/<folder>_<hash>/`:

```text
transcripts/
└── Course_a1b2c3d4e5/
    ├── Module 1/
    │   ├── lecture01.txt      # Readable transcript with timestamps
    │   ├── lecture01.srt      # SubRip subtitle format
    │   ├── lecture01.vtt      # WebVTT subtitle format
    │   └── lecture01.json     # Structured JSON with timing and words
    ├── Module 2/
    │   └── lecture02.txt
    └── MASTER_TRANSCRIPT.txt  # Consolidated full transcript of all videos
```

### Master Transcript Format
```text
============================================================
MASTER VIDEO TRANSCRIPT
============================================================

Source folder:
D:\Videos\Course

Total videos:
2

============================================================
VIDEO 1
============================================================

Filename:
lecture01.mp4

Relative path:
Module 1/lecture01.mp4

Duration:
01:15:30

Detected language:
en

------------------------------------------------------------
COMPLETE TRANSCRIPT
------------------------------------------------------------

[00:00:00] Welcome to the first lecture.
[00:00:05] Today we cover machine learning fundamentals.
```

---

## Configuration File (`config.json`)

You can set project-wide defaults in `config.json`:

```json
{
  "model": "small",
  "device": "auto",
  "compute_type": "auto",
  "language": null,
  "beam_size": 5,
  "vad_filter": true,
  "vad_parameters": {
    "min_silence_duration_ms": 500,
    "speech_pad_ms": 400,
    "threshold": 0.35
  },
  "temperature": 0.0,
  "task": "transcribe",
  "word_timestamps": false,
  "chunk_minutes": 20.0,
  "chunk_overlap_seconds": 10.0,
  "max_retries": 3,
  "recursive": true,
  "create_txt": true,
  "create_srt": true,
  "create_vtt": true,
  "create_json": true,
  "output_dir": "transcripts",
  "state_dir": "state",
  "log_dir": "logs"
}
```

---

## Running Automated Tests

Run the full test suite with pytest:

```bash
pytest tests/ -v
```

All 53 unit and integration tests exercise scanning, chunk extraction, chunk checkpointing, overlap deduplication, SQLite state tracking, output formats, and CLI flags.

---

## YouTube links, playlists, and the text on screen

`batch_transcribe.py` now takes a link as well as a folder:

```bat
python batch_transcribe.py "https://www.youtube.com/playlist?list=PLxxxxxxxx"
python batch_transcribe.py "https://youtu.be/VIDEOID" --no-ocr
python batch_transcribe.py "D:\Courses\ENCOR"            REM local folders work exactly as before
```

The studio UI takes a link too: paste it into the same path box. Scan shows the
playlist and its video count, and Start runs it exactly like a folder.

What happens for a link:

1. The playlist is expanded (one request) and each video is processed in order.
2. If the video has captions, those are used - the channel's own captions when
   they exist, YouTube's auto-captions otherwise. Captions cost seconds per
   video instead of minutes of compute.
3. If it has no captions, the audio is downloaded and transcribed locally with
   faster-whisper, exactly like a local file.
4. If on-screen text is enabled (default), the video is downloaded at
   `--max-height` (default 480p), frames are sampled every `--ocr-interval`
   seconds (default 3), and Tesseract reads them. Identical frames are skipped,
   so a slide that stays up for two minutes is read once.

Every video in the output says where its words came from - `YouTube captions
(written by the channel)`, `YouTube auto-captions (machine-generated)` or
`Local transcription (faster-whisper)` - and any file containing auto-captions
carries a warning at the top that the text is machine-made.

On-screen text is merged into the same timestamp order as the speech and
marked `[SCREEN]`, so it is never mistaken for something a person said:

```text
[00:00:00] [SCREEN] CCNP ENCOR 350-401
[00:00:01] welcome back to the course
[00:00:10] [SCREEN] switchport mode trunk
```

Options for links:

| flag | meaning |
|---|---|
| `--playlist-limit N` | only the first N videos |
| `--no-ocr` | speech only, no frame reading (and no video download if captions exist) |
| `--ocr-interval 3` | seconds between sampled frames |
| `--ocr-langs eng+ara` | Tesseract languages (Arabic needs `tesseract-ocr-ara` installed) |
| `--no-captions` | ignore YouTube captions, always transcribe locally |
| `--caption-langs en,ar` | which caption languages to look for |
| `--max-height 480` | download height cap for videos that need frames |
| `--cookies FILE` | Netscape cookies.txt, only needed when YouTube asks to sign in |

Requirements for links: `yt-dlp` (`pip install yt-dlp`). For on-screen text:
Tesseract with the language data you ask for. Without `yt-dlp`, local files
still work; without Tesseract, `--no-ocr` still works.

Downloads and captions are cached under `work/<video-id>/`, so re-running a
playlist does not re-download anything it already has.

## Running the studio

- Windows: double-click `run_app.bat`. The first run creates `.venv` beside the
  project, installs everything from `requirements.txt`, builds the interface if
  npm is available, and only then starts the app. It prints what it is doing in
  Arabic and English because the install takes a few minutes; later runs start
  immediately. If Python is missing it says so and stops instead of crashing.
- Linux / macOS: `./run_app.sh` does the same.
- The built interface is included in this folder as `frontend/dist`, so it opens
  immediately; `npm install && npm run build` inside `frontend/` rebuilds it after
  a source change.
- Command line only, after the first setup: `.venv/bin/python batch_transcribe.py "<folder or link>"`
  (Windows: `.venv\Scripts\python.exe batch_transcribe.py "<folder or link>"`).
- Nothing is installed system-wide: every package lives in `.venv`, and
  `requirements.txt` lists all of them, including `yt-dlp` for links.

## Recent changes

Fixed:

- A completed video whose state row was missing was never recorded as complete
  (the update matched no row), so it was re-transcribed on every run with no
  error. Completion is now an upsert.
- `--force` still resumed saved chunk checkpoints, handing back the result the
  user asked to discard. Forced runs now ignore checkpoints.
- Correcting a transcript in the studio left the old `MASTER_TRANSCRIPT.txt` in
  place. The master is now rebuilt after every edit.
- Audio-only files (mp3, m4a, wav) were sent through frame OCR, which fails on a
  file with no video track. They are now skipped with a note.
- A file with no detectable speech produced an empty transcript that looked
  finished. It now carries an explicit "no speech detected" note.
- A GPU out-of-memory error used to fail the video after N retries on the same
  GPU. The run now downgrades to CPU once and continues.
- A malformed `config.json` crashed with a traceback; it now prints the exact
  JSON error and exits.
- The studio showed a bare 404 when the interface had not been built yet; it now
  explains how to build it.

Improved:

- `--version`, a failures list at the end of a run, and OCR progress every 25
  frames instead of silence during frame reading.
- The studio path box takes a YouTube link and shows the playlist title, video
  count and total duration after scanning.
- `run_app.sh` for Linux/macOS, and `run_app.bat` builds the UI when it is missing.
