"""FFmpeg-backed audio probing and chunked extraction with overlap.

Why chunking: faster-whisper's normal API decodes a full audio track into
one in-memory array before transcribing it. For a several-hours-long video
that is a lot of RAM, and it means nothing gets flushed to disk until the
*entire* file is done - a crash 9 hours into a 10-hour video would lose
everything. Instead we:

  1. Probe duration with ffprobe (metadata only - instant, no decoding).
  2. Extract fixed-length audio chunks (mono 16kHz WAV, what Whisper wants)
     one at a time with ffmpeg, transcribe each chunk, delete its temp WAV,
     and move on. Only one chunk's audio is ever resident in memory/disk.
  3. Offset each chunk's segment timestamps by the chunk's start time so
     the final segment list reads as one continuous transcript.
  4. Adjacent chunks overlap by a configurable number of seconds (default
     10s) so sentences that straddle a boundary are captured in full by
     at least one chunk. A merging step deduplicates the overlap region.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Iterator

from .utils import get_logger

WHISPER_SAMPLE_RATE = 16000


class AudioError(RuntimeError):
    """Raised when ffmpeg/ffprobe fail or produce unusable output."""


def check_ffmpeg_available() -> None:
    if shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None:
        raise AudioError(
            "ffmpeg/ffprobe were not found on PATH. Install FFmpeg and ensure "
            "it is on your system PATH (see README)."
        )


def probe_duration_seconds(video_path: Path) -> float:
    """Return media duration in seconds via ffprobe, without decoding frames."""
    try:
        result = subprocess.run(
            [
                "ffprobe", "-v", "error",
                "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1",
                str(video_path),
            ],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
        )
    except FileNotFoundError as exc:
        raise AudioError("ffprobe not found on PATH.") from exc
    except subprocess.TimeoutExpired as exc:
        raise AudioError(f"ffprobe timed out probing {video_path}") from exc

    if result.returncode != 0 or not result.stdout.strip():
        raise AudioError(
            f"ffprobe could not read duration for {video_path}: "
            f"{result.stderr.strip()[:500]}"
        )
    try:
        return float(result.stdout.strip())
    except ValueError as exc:
        raise AudioError(f"ffprobe returned a non-numeric duration for {video_path}") from exc


def has_audio_stream(video_path: Path) -> bool:
    try:
        result = subprocess.run(
            [
                "ffprobe", "-v", "error",
                "-select_streams", "a",
                "-show_entries", "stream=index",
                "-of", "csv=p=0",
                str(video_path),
            ],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False
    return bool(result.stdout.strip())


def has_video_stream(video_path: Path) -> bool:
    """True when the file carries a video track (so frames can be read).

    Audio-only files (mp3, m4a, wav) have nothing to OCR; asking ffmpeg for
    frames on them fails, and that failure used to look like an OCR bug.
    """
    try:
        result = subprocess.run(
            [
                "ffprobe", "-v", "error",
                "-select_streams", "v",
                "-show_entries", "stream=index",
                "-of", "csv=p=0",
                str(video_path),
            ],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False
    return bool(result.stdout.strip())


def iter_audio_chunks(
    video_path: Path,
    chunk_seconds: float,
    work_dir: Path,
    overlap_seconds: float = 0.0,
) -> Iterator[tuple[float, float, Path]]:
    """Yield (chunk_start_seconds, chunk_end_seconds, wav_path) for successive chunks.

    Each WAV is written fresh under ``work_dir`` and is the caller's
    responsibility to delete after use (the caller controls the lifetime
    because it needs the file to exist while faster-whisper reads it).

    ``overlap_seconds`` controls how much each chunk overlaps with the
    previous one. E.g. if chunk_seconds=1200 and overlap_seconds=10,
    chunk 0 is [0, 1200], chunk 1 is [1190, 2390], etc. The merging
    module removes the duplicate speech from overlap regions.
    """
    check_ffmpeg_available()
    duration = probe_duration_seconds(video_path)
    if duration <= 0:
        raise AudioError(f"Reported duration is zero or invalid for {video_path}")

    work_dir.mkdir(parents=True, exist_ok=True)
    stride = max(1.0, chunk_seconds - overlap_seconds)
    start = 0.0
    index = 0
    logger = get_logger()
    while start < duration:
        this_len = min(chunk_seconds, duration - start)
        chunk_end = min(start + this_len, duration)
        out_path = work_dir / f"chunk_{index:05d}.wav"
        cmd = [
            "ffmpeg", "-y", "-nostdin",
            "-ss", f"{start:.3f}",
            "-i", str(video_path),
            "-t", f"{this_len:.3f}",
            "-vn",
            "-ac", "1",
            "-ar", str(WHISPER_SAMPLE_RATE),
            "-f", "wav",
            str(out_path),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=max(60, this_len * 2 + 60))
        if proc.returncode != 0 or not out_path.exists():
            raise AudioError(
                f"ffmpeg failed extracting chunk {index} ({start:.1f}s-"
                f"{chunk_end:.1f}s) of {video_path}: {proc.stderr.strip()[:800]}"
            )
        logger.debug("Extracted chunk %d [%.1fs-%.1fs] -> %s", index, start, chunk_end, out_path)
        yield start, chunk_end, out_path
        start += stride
        index += 1
