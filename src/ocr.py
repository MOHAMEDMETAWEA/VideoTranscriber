"""On-screen text: sample video frames and read them with Tesseract.

Speech is only half of what a lecture says. Slides, terminal commands, CLI
output and code editors carry the rest, and none of it is in the audio. This
module samples frames, reads the text on them, and collapses the result into
time ranges so the document can show "what was on screen" between the spoken
lines.

Design choices that matter for quality:

- Sampling is by fixed interval (default 3s) but identical frames are skipped
  by hash before OCR runs, so a slide that sits on screen for two minutes is
  read once.
- Consecutive frames whose recognised text is the same (or nearly the same,
  allowing for a blinking cursor) merge into one block covering the whole
  stretch.
- Nothing is invented: if a frame yields no text above the confidence floor,
  it produces nothing at all rather than a guess.
"""

from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from typing import Iterable, Optional

from .models import OnScreenBlock
from .utils import get_logger

DEFAULT_INTERVAL_SECONDS = 3.0
DEFAULT_MIN_CONFIDENCE = 45.0


class OCRError(RuntimeError):
    """Raised when Tesseract is missing or frame extraction fails."""


def tesseract_path() -> str:
    found = shutil.which("tesseract")
    if not found:
        raise OCRError(
            "Tesseract was not found on PATH. Install it (Windows: "
            "'winget install UB-Mannheim.TesseractOCR', Linux: 'apt install "
            "tesseract-ocr tesseract-ocr-ara') or run with --no-ocr."
        )
    return found


def available_languages(tessdata_dir: Optional[Path] = None) -> set[str]:
    """Return the language codes this Tesseract install can read."""
    cmd = [tesseract_path(), "--list-langs"]
    env = None
    if tessdata_dir:
        import os

        env = dict(os.environ)
        env["TESSDATA_PREFIX"] = str(tessdata_dir)
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60, env=env)
    except (OSError, subprocess.SubprocessError) as exc:
        raise OCRError(f"Could not query Tesseract languages: {exc}") from exc
    lines = [ln.strip() for ln in (proc.stdout or "").splitlines() if ln.strip()]
    # First line is the header "List of available languages (N):"
    return {ln for ln in lines if not ln.lower().startswith("list of")}


def resolve_languages(requested: str, tessdata_dir: Optional[Path] = None) -> tuple[str, list[str]]:
    """Filter the requested language string down to what is installed.

    Returns (usable_language_string, missing_codes). Missing languages are
    reported to the caller instead of silently producing empty OCR.
    """
    wanted = [code for code in re.split(r"[+,\s]+", requested) if code]
    have = available_languages(tessdata_dir)
    usable = [code for code in wanted if code in have]
    missing = [code for code in wanted if code not in have]
    return "+".join(usable), missing


@dataclass
class Frame:
    time: float
    path: Path


def extract_frames(
    video_path: Path,
    interval: float,
    work_dir: Path,
    max_frames: int = 4000,
    max_width: int = 1600,
) -> list[Frame]:
    """Sample one frame every ``interval`` seconds into ``work_dir``.

    Frames are written as JPEGs at a capped width: slides and terminal text
    stay legible, while a 4K source does not turn OCR into a memory problem.
    """
    work_dir.mkdir(parents=True, exist_ok=True)
    for stale in work_dir.glob("frame_*.jpg"):
        stale.unlink(missing_ok=True)

    pattern = str(work_dir / "frame_%06d.jpg")
    vf = f"fps=1/{interval},scale='min({max_width},iw)':-2"
    cmd = [
        "ffmpeg", "-nostdin", "-v", "error", "-y",
        "-i", str(video_path),
        "-vf", vf,
        "-q:v", "2",
        "-frames:v", str(max_frames),
        pattern,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=3600)
    except FileNotFoundError as exc:
        raise OCRError("ffmpeg was not found on PATH; it is required for OCR.") from exc
    except subprocess.TimeoutExpired as exc:
        raise OCRError(f"ffmpeg timed out extracting frames from {video_path}") from exc

    if proc.returncode != 0:
        raise OCRError(f"ffmpeg could not extract frames from {video_path}: {proc.stderr.strip()[:500]}")

    frames: list[Frame] = []
    for index, path in enumerate(sorted(work_dir.glob("frame_*.jpg")), start=1):
        frames.append(Frame(time=(index - 1) * interval, path=path))
    get_logger().debug("Extracted %d frame(s) from %s", len(frames), video_path)
    return frames


def _file_digest(path: Path) -> str:
    return hashlib.sha1(path.read_bytes()).hexdigest()


_LINE_JUNK = re.compile(r"^[\W_]+$", re.UNICODE)


def _clean_lines(text: str) -> str:
    """Drop OCR noise: empty lines, pure punctuation, single stray characters."""
    kept: list[str] = []
    seen: set[str] = set()
    for raw in text.splitlines():
        line = re.sub(r"[ \t]+", " ", raw).strip()
        if not line or _LINE_JUNK.match(line):
            continue
        alnum = sum(ch.isalnum() for ch in line)
        if alnum < 3:
            continue
        key = line.lower()
        if key in seen:
            continue
        seen.add(key)
        kept.append(line)
    return " | ".join(kept)


def ocr_image(
    image_path: Path,
    lang: str,
    min_confidence: float = DEFAULT_MIN_CONFIDENCE,
    tessdata_dir: Optional[Path] = None,
    psm: int = 3,
) -> tuple[str, Optional[float]]:
    """Read one image. Returns (text, mean_word_confidence).

    Uses Tesseract's TSV output so low-confidence words can be dropped rather
    than emitted as garbage: an empty result is more honest than a guess.
    """
    import os

    cmd = [tesseract_path(), str(image_path), "stdout", "-l", lang, "--psm", str(psm), "tsv"]
    env = None
    if tessdata_dir:
        env = dict(os.environ)
        env["TESSDATA_PREFIX"] = str(tessdata_dir)
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, env=env)
    except (OSError, subprocess.SubprocessError) as exc:
        raise OCRError(f"Tesseract failed on {image_path}: {exc}") from exc
    if proc.returncode != 0:
        raise OCRError(f"Tesseract failed on {image_path}: {proc.stderr.strip()[:300]}")

    lines = (proc.stdout or "").splitlines()
    if not lines:
        return "", None
    # Some Tesseract installs (or a custom TESSDATA_PREFIX without the
    # 'configs' folder) silently ignore the 'tsv' config and print plain text.
    # In that case take the text as-is rather than reporting nothing.
    if not lines[0].startswith("level\t"):
        plain = "\n".join(ln for ln in lines if ln.strip())
        return _clean_lines(plain), None

    words: dict[tuple[str, str, str], list[str]] = {}
    confidences: list[float] = []
    for row in lines[1:]:
        cols = row.split("\t")
        if len(cols) < 12:
            continue
        level, page, block, par, line, text, conf = (
            cols[0], cols[1], cols[2], cols[3], cols[4], cols[11], cols[10],
        )
        if level != "5" or not text.strip():
            continue
        try:
            score = float(conf)
        except ValueError:
            continue
        if score < min_confidence:
            continue
        key = (block, par, line)
        words.setdefault(key, []).append(text.strip())
        confidences.append(score)

    rendered = "\n".join(" ".join(parts) for parts in words.values())
    mean_conf = round(sum(confidences) / len(confidences), 1) if confidences else None
    return _clean_lines(rendered), mean_conf


def _similar(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


def frames_to_blocks(
    frames: Iterable[Frame],
    lang: str,
    interval: float,
    min_confidence: float = DEFAULT_MIN_CONFIDENCE,
    tessdata_dir: Optional[Path] = None,
    similarity: float = 0.9,
) -> list[OnScreenBlock]:
    """OCR sampled frames and collapse them into time blocks of visible text."""
    logger = get_logger()
    total = len(frames) if hasattr(frames, "__len__") else None
    blocks: list[OnScreenBlock] = []
    previous_digest: Optional[str] = None
    previous_text = ""
    current: Optional[dict] = None

    for index, frame in enumerate(frames, start=1):
        if index % 25 == 0:
            logger.info(
                "  on-screen: read %d%s frame(s), %d block(s) so far",
                index, f"/{total}" if total else "", len(blocks),
            )
        digest = _file_digest(frame.path)
        if digest == previous_digest:
            # Pixel-identical frame: same text as the block we are building.
            if current is not None:
                current["end"] = frame.time + interval
            continue
        previous_digest = digest

        text, confidence = ocr_image(frame.path, lang, min_confidence, tessdata_dir)
        if not text:
            if current is not None:
                blocks.append(OnScreenBlock(**current))
                current = None
                previous_text = ""
            continue

        # Short strings ("Slide 1" vs "Slide 2") score as similar on any
        # character-level ratio, so fuzzy merging only applies to real text;
        # short lines must match exactly.
        same_text = text == previous_text
        if not same_text and min(len(text), len(previous_text)) >= 25:
            same_text = _similar(text, previous_text) >= similarity

        if current is not None and same_text:
            current["end"] = frame.time + interval
            # Keep the longer reading: a half-drawn slide gets completed later.
            if len(text) > len(current["text"]):
                current["text"] = text
                current["confidence"] = confidence
            previous_text = current["text"]
            continue

        if current is not None:
            blocks.append(OnScreenBlock(**current))
        current = {
            "start": frame.time,
            "end": frame.time + interval,
            "text": text,
            "confidence": confidence,
        }
        previous_text = text

    if current is not None:
        blocks.append(OnScreenBlock(**current))
    return blocks


def on_screen_for_video(
    video_path: Path,
    lang: str,
    interval: float = DEFAULT_INTERVAL_SECONDS,
    min_confidence: float = DEFAULT_MIN_CONFIDENCE,
    max_frames: int = 4000,
    tessdata_dir: Optional[Path] = None,
    keep_frames: bool = False,
) -> list[OnScreenBlock]:
    """Convenience wrapper: frames in, on-screen blocks out, temp files cleaned."""
    tmp_dir = Path(tempfile.mkdtemp(prefix="vt_frames_"))
    try:
        frames = extract_frames(video_path, interval, tmp_dir, max_frames=max_frames)
        if not frames:
            return []
        return frames_to_blocks(
            frames, lang, interval, min_confidence, tessdata_dir
        )
    finally:
        if not keep_frames:
            shutil.rmtree(tmp_dir, ignore_errors=True)
