"""Small, dependency-free helpers shared across the pipeline.

Covers: logging setup, HH:MM:SS / SRT / VTT timestamp formatting, atomic
file writes (so a crash mid-write never leaves a half-written output that
could be mistaken for a complete transcript), and Windows-safe path handling.
"""

from __future__ import annotations

import logging
import os
import sys
import tempfile
from pathlib import Path

APP_LOGGER_NAME = "video_transcriber"

# Windows historically limits paths to ~260 chars unless long-path support
# is enabled. The '\\?\' prefix opts individual calls out of that limit.
# This only matters on Windows and only for very deep/long paths, so it is
# applied defensively rather than unconditionally (the prefix breaks
# relative paths and forward slashes, so it must only wrap absolute paths).
_WINDOWS_LONG_PATH_THRESHOLD = 240


def to_safe_path(path: Path) -> Path:
    """Return a Path that is safe to open even on Windows near MAX_PATH.

    No-op on non-Windows platforms and for short paths.
    """
    if os.name != "nt":
        return path
    s = str(path)
    if len(s) < _WINDOWS_LONG_PATH_THRESHOLD or s.startswith("\\\\?\\"):
        return path
    if s.startswith("\\\\"):  # UNC path
        return Path("\\\\?\\UNC\\" + s.lstrip("\\"))
    return Path("\\\\?\\" + s)


def setup_logging(log_dir: Path, verbose: bool = False) -> logging.Logger:
    """Configure console + rotating-by-run file logging.

    Console gets INFO+ (clean, human progress). The log file gets DEBUG+
    (everything, for post-mortem diagnosis) and is written as UTF-8 so
    Arabic filenames/text in log messages never raise encoding errors.
    """
    log_dir.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger(APP_LOGGER_NAME)
    logger.setLevel(logging.DEBUG)
    logger.handlers.clear()
    logger.propagate = False

    fmt = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    console = logging.StreamHandler(stream=sys.stdout)
    console.setLevel(logging.DEBUG if verbose else logging.INFO)
    console.setFormatter(fmt)
    logger.addHandler(console)

    from datetime import datetime

    run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
    file_handler = logging.FileHandler(log_dir / f"run_{run_id}.log", encoding="utf-8")
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(fmt)
    logger.addHandler(file_handler)

    return logger


def get_logger() -> logging.Logger:
    return logging.getLogger(APP_LOGGER_NAME)


def format_hms(seconds: float) -> str:
    """Format seconds as H:MM:SS (used in human-readable TXT output)."""
    seconds = max(0.0, seconds)
    total = int(round(seconds))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def format_srt_timestamp(seconds: float) -> str:
    """Format seconds as SRT's HH:MM:SS,mmm."""
    seconds = max(0.0, seconds)
    total_ms = int(round(seconds * 1000))
    h, rem = divmod(total_ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def format_vtt_timestamp(seconds: float) -> str:
    """Format seconds as WebVTT's HH:MM:SS.mmm (period, not comma)."""
    seconds = max(0.0, seconds)
    total_ms = int(round(seconds * 1000))
    h, rem = divmod(total_ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"


def format_duration_human(seconds: float) -> str:
    """Format seconds as human-readable duration like '2h 15m 30s'."""
    seconds = max(0.0, seconds)
    total = int(round(seconds))
    if total < 60:
        return f"{total}s"
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h > 0:
        return f"{h}h {m:02d}m {s:02d}s"
    return f"{m}m {s:02d}s"


def atomic_write_text(path: Path, content: str, encoding: str = "utf-8") -> None:
    """Write text so the destination file only ever exists as fully-written.

    Writes to a temp file in the same directory, flushes + fsyncs, then
    performs an atomic rename over the destination. On POSIX and modern
    Windows (Python's os.replace) this is atomic at the filesystem level,
    which is what lets us safely say a file is either "not there yet" or
    "completely written" - never half-written.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Windows caps paths at ~260 characters unless the extended prefix is used;
    # a deep course folder plus a long lesson name reaches that easily.
    safe_path = to_safe_path(path)
    safe_dir = to_safe_path(path.parent)
    fd, tmp_name = tempfile.mkstemp(
        dir=str(safe_dir), prefix=f".{safe_path.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "w", encoding=encoding, newline="") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, safe_path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def safe_component(name: str) -> str:
    """Strip characters that are invalid in Windows path components.

    Applied to individual path *components* we generate ourselves (never to
    user-supplied directory structure, which we mirror as-is since it's
    already valid on the user's filesystem).
    """
    # Path separators belong here too: a video title like
    # "CCNP // Course Introduction" would otherwise create a nested path and
    # the output file name would be cut in half.
    invalid = '<>:"|?*/\\'
    cleaned = "".join("-" if c in "/\\" else c for c in name if c in "/\\" or c not in invalid)
    cleaned = " ".join(cleaned.split())
    cleaned = cleaned.rstrip(" .")
    return cleaned or "unnamed"


import re

_CYRILLIC_MAP = {
    "компьютер": "computer",
    "компьютеры": "computers",
    "компьютерс": "computers",
    "компьютers": "computers",
}


def clean_transcript_segment(text: str) -> str:
    """Cleans up Whisper hallucinations and artifacts from a transcript segment.

    1. Normalizes whitespace and strip.
    2. Replaces known Cyrillic hallucination patterns that Whisper inserts into
       Arabic/English technical audio.
    3. Collapses excessive punctuation repeats (e.g. '?????' -> '?', '.....' -> '...').
    4. Eliminates identical word repeat loops (e.g. a word repeated 3+ times consecutively).
    5. Normalizes internal spaces.
    """
    if not text:
        return ""

    t = text.strip()

    # 1. Clean known Cyrillic glitches
    for cyr, eng in _CYRILLIC_MAP.items():
        t = re.sub(re.escape(cyr), eng, t, flags=re.IGNORECASE)

    t = re.sub(r"компьют\w*", "computer", t, flags=re.IGNORECASE)

    # 2. Collapse repeated punctuation
    t = re.sub(r"\.{4,}", "...", t)
    t = re.sub(r"\?{2,}", "؟" if any("\u0600" <= c <= "\u06FF" for c in t) else "?", t)
    t = re.sub(r"!{2,}", "!", t)
    t = re.sub(r"-{3,}", "---", t)

    # 3. Collapse consecutive repeated words (3 or more times -> 1 time)
    t = re.sub(r"\b(\w+)(?:\s+\1){2,}\b", r"\1", t, flags=re.UNICODE)

    # 4. Normalize internal whitespace
    t = re.sub(r"[ \t]+", " ", t)

    return t.strip()

