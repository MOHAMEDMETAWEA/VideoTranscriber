"""Shared data structures used across the transcription pipeline.

Keeping these in one place avoids every module inventing its own ad-hoc
tuples/dicts for the same concepts (a video file, a transcript segment,
a finished transcription result).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Optional


class ProcessingStatus(str, Enum):
    """Lifecycle states for a single video in the state database."""

    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETE = "complete"
    FAILED = "failed"


@dataclass(frozen=True)
class VideoFile:
    """A single discovered video file, identified relative to a source root.

    ``relative_path`` (POSIX-style, forward slashes) is the stable identity
    used for state tracking, output layout, and master-transcript ordering.
    Using the relative path (not just the filename) is what lets
    'Course A/lesson01.mp4' and 'Course B/lesson01.mp4' coexist safely.
    """

    absolute_path: Path
    relative_path: str
    size_bytes: int
    mtime: float

    @property
    def stem(self) -> str:
        return Path(self.relative_path).stem


@dataclass(frozen=True)
class TranscriptSegment:
    """One timed chunk of transcribed speech."""

    start: float
    end: float
    text: str
    words: Optional[list[dict]] = None


@dataclass(frozen=True)
class OnScreenBlock:
    """One stretch of time during which the same on-screen text was visible.

    Produced by OCR over sampled video frames: consecutive frames whose
    recognised text is identical collapse into a single block, so a slide
    that stays up for two minutes is one block, not forty.
    """

    start: float
    end: float
    text: str
    confidence: Optional[float] = None


@dataclass
class TranscriptResult:
    """Complete transcription output for one video."""

    video: VideoFile
    duration: float
    language: str
    language_probability: Optional[float]
    segments: list[TranscriptSegment]
    model: str
    device: str
    compute_type: str
    task: str = "transcribe"
    # Where the spoken text came from: "whisper-local", "youtube-captions-manual"
    # or "youtube-captions-auto". Reported per video so nobody has to guess
    # whether a transcript was machine-heard or channel-written.
    transcript_source: str = "whisper-local"
    # Text visible on screen (OCR), in timestamp order, independent of speech.
    on_screen: list[OnScreenBlock] = field(default_factory=list)
    ocr_languages: Optional[str] = None
    source_url: Optional[str] = None
    notes: list[str] = field(default_factory=list)

    def timeline(self) -> list[tuple[float, str, str]]:
        """Spoken and on-screen lines merged into one timestamp-ordered list.

        Returns (start_seconds, kind, text) with kind in {"speech", "screen"}.
        Ties keep speech before screen text, because a line read off a slide
        is usually the caption for what is being said at that moment.
        """
        rows: list[tuple[float, str, str]] = []
        for seg in self.segments:
            text = seg.text.strip()
            if text:
                rows.append((seg.start, "speech", text))
        for block in self.on_screen:
            text = block.text.strip()
            if text:
                rows.append((block.start, "screen", text))
        rows.sort(key=lambda r: (r[0], 0 if r[1] == "speech" else 1))
        return rows

    @property
    def full_text(self) -> str:
        return " ".join(seg.text.strip() for seg in self.segments if seg.text.strip())


@dataclass
class HardwareInfo:
    """Detected hardware capabilities."""

    cuda_available: bool
    cuda_device_count: int
    gpu_name: Optional[str]
    gpu_vram_mb: Optional[int]
    cpu_count: int
    ram_gb: Optional[float]
    supported_compute_types_cuda: list[str] = field(default_factory=list)
    supported_compute_types_cpu: list[str] = field(default_factory=list)


@dataclass
class TranscriptionConfig:
    """User/CLI-controllable transcription settings."""

    model: str = "turbo"
    device: str = "auto"          # "auto" | "cuda" | "cpu"
    compute_type: str = "auto"    # "auto" | "float16" | "int8_float16" | "int8" | "float32" | ...
    language: Optional[str] = None  # None => auto-detect
    beam_size: int = 5
    batch_size: int = 8
    vad_filter: bool = True
    vad_parameters: Optional[dict[str, Any]] = None
    condition_on_previous_text: bool = False
    repetition_penalty: float = 1.0
    no_repeat_ngram_size: int = 0
    no_speech_threshold: float = 0.6
    compression_ratio_threshold: float = 2.4
    log_prob_threshold: float = -1.0
    temperature: float = 0.0
    initial_prompt: Optional[str] = None
    # Per-language vocabulary prompts, keyed by language code ("ar", "en").
    # A prompt in the wrong script pulls the decoder toward the wrong language,
    # so the prompt is only applied to a matching detected language.
    initial_prompts: Optional[dict[str, str]] = None
    task: str = "transcribe"      # "transcribe" ONLY (never translate)
    word_timestamps: bool = False
    chunk_minutes: float = 20.0   # audio is processed in chunks of this length
    chunk_overlap_seconds: float = 10.0  # overlap between adjacent chunks
    max_retries: int = 3


@dataclass
class ProcessingRecord:
    """A row of processing state for one video, as stored in SQLite."""

    relative_path: str
    absolute_path: str
    size_bytes: int
    mtime: float
    status: ProcessingStatus
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    error: Optional[str] = None
    model: Optional[str] = None
    device: Optional[str] = None
    compute_type: Optional[str] = None
    language: Optional[str] = None
    duration: Optional[float] = None
    output_txt: Optional[str] = None
    output_srt: Optional[str] = None
    output_vtt: Optional[str] = None
    output_json: Optional[str] = None
