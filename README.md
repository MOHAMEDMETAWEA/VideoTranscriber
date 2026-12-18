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
