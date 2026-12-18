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
