"""Resume/skip decisions, built on top of database.py.

Honesty about scope: this module implements robust VIDEO-LEVEL resume
(a video is only ever "complete" once its outputs are fully and atomically
written; anything interrupted mid-video is retried from the start of that
video next run). True SEGMENT-level resume - continuing a single video from
the exact segment it was on when interrupted - is not implemented. It would
require persisting decoder/model state mid-inference, which faster-whisper's
API does not expose safely, and faking it would violate the "never claim a
feature is implemented if it is not" requirement. In practice this means:
worst case after a crash, you re-transcribe the one video that was in
progress - every other completed video is untouched.
"""

from __future__ import annotations

import hashlib
from enum import Enum
from pathlib import Path

from .database import StateDB
from .models import ProcessingStatus, VideoFile
from .utils import get_logger, safe_component


class Plan(str, Enum):
    PROCESS = "process"       # not started, or previously failed -> (re)try
    SKIP_COMPLETE = "skip"    # already complete and unchanged -> skip
    REPROCESS_CHANGED = "reprocess_changed"  # was complete, but file changed on disk
    FORCE_REPROCESS = "force"  # user passed --force


def state_db_path(source_root: Path, state_dir: Path) -> Path:
    """One DB file per distinct source folder, named deterministically.

    Hashing the absolute source path (rather than just its folder name)
    means two differently-located folders that happen to share a name
    ("D:\\videos" and "E:\\videos") never collide.
    """
    digest = hashlib.sha1(str(source_root).encode("utf-8")).hexdigest()[:10]
    name = safe_component(source_root.name or "root")
    return state_dir / f"{name}_{digest}.db"


def output_root_for_source(source_root: Path, output_dir: Path) -> Path:
    """Deterministic output folder for a given source, mirroring its name."""
    digest = hashlib.sha1(str(source_root).encode("utf-8")).hexdigest()[:10]
    name = safe_component(source_root.name or "root")
    return output_dir / f"{name}_{digest}"


def decide_plan(video: VideoFile, db: StateDB, force: bool) -> Plan:
    """Decide what to do with one video given prior state.

    Change detection compares size AND mtime against what was recorded at
    completion time - either differing means the source file was modified
    since it was transcribed, so the old transcript can no longer be trusted.
    """
    if force:
        return Plan.FORCE_REPROCESS

    record = db.get(video.relative_path)
    if record is None:
        return Plan.PROCESS

    if record.status == ProcessingStatus.COMPLETE:
        if record.size_bytes != video.size_bytes or record.mtime != video.mtime:
            get_logger().info(
                "Detected change in previously-completed video %s (size/mtime differ); "
                "will reprocess.",
                video.relative_path,
            )
            return Plan.REPROCESS_CHANGED
        return Plan.SKIP_COMPLETE

    # PENDING, IN_PROGRESS (interrupted), or FAILED all get retried.
    return Plan.PROCESS
