#!/usr/bin/env python3
"""VideoTranscriber - Main CLI Entry Point.

Usage:
    python main.py --input "D:\\Videos\\lecture.mp4"
    python main.py --input "D:\\Videos\\CourseFolder"
    python main.py "D:\\Videos\\lecture.mp4"

Options:
    --model MODEL            Whisper model size/name (e.g. tiny, base, small, medium, large-v3)
    --device {auto,cuda,cpu} Device to run on (auto detects GPU)
    --compute-type TYPE      Precision (float16, int8_float16, int8, float32)
    --language LANG          Language code (e.g. en, ar, fr, es) or auto
    --output DIR             Output directory for transcripts
    --force                  Reprocess files even if previously completed
    --dry-run                Preview files to be processed without transcribing
    --resume                 Explicit resume flag (default behavior)
    --chunk-minutes N        Length of each chunk in minutes (default: 20)
    --chunk-overlap-seconds N Overlap between chunks in seconds (default: 10)
    --max-retries N          Retry attempts per failed file (default: 3)
    --no-vtt                 Disable VTT subtitle output
    --no-srt                 Disable SRT subtitle output
    --no-txt                 Disable plain TXT output
    --no-json                Disable JSON output
    --verbose                Show debug logs in console
"""

from __future__ import annotations

import sys
from pathlib import Path

# Ensure project root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import batch_transcribe

if __name__ == "__main__":
    sys.exit(batch_transcribe.main())
