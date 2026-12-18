"""Loads config.json and merges it with CLI overrides into a TranscriptionConfig.

Users edit config.json for their normal defaults; CLI flags override it
per-run without ever needing to touch Python source.
"""

from __future__ import annotations

import json
from dataclasses import fields
from pathlib import Path
from typing import Any

from .models import TranscriptionConfig

DEFAULT_MEDIA_EXTENSIONS = [
    # Video
    ".mp4", ".mkv", ".avi", ".mov", ".webm", ".m4v",
    ".mpeg", ".mpg", ".wmv", ".flv", ".3gp", ".ts", ".m2ts",
    # Audio
    ".mp3", ".wav", ".m4a", ".flac", ".aac", ".ogg", ".wma",
]

# Backward-compatible alias
DEFAULT_VIDEO_EXTENSIONS = DEFAULT_MEDIA_EXTENSIONS

DEFAULT_CONFIG: dict[str, Any] = {
    "model": "small",
    "device": "auto",
    "compute_type": "auto",
    "language": None,
    "beam_size": 5,
    "vad_filter": True,
    "vad_parameters": {
        "min_silence_duration_ms": 500,
        "speech_pad_ms": 400,
        "threshold": 0.35,
    },
    "temperature": 0.0,
    "task": "transcribe",
    "word_timestamps": False,
    "chunk_minutes": 20.0,
    "chunk_overlap_seconds": 10.0,
    "max_retries": 3,
    "recursive": True,
    "create_txt": True,
    "create_srt": True,
    "create_vtt": True,
    "create_json": True,
    "timestamps": True,
    "media_extensions": DEFAULT_MEDIA_EXTENSIONS,
    "output_dir": "transcripts",
    "state_dir": "state",
    "log_dir": "logs",
}


class ConfigError(ValueError):
    """Raised when config.json is present but invalid."""


def load_raw_config(config_path: Path) -> dict[str, Any]:
    """Load config.json if present, merged over built-in defaults.

    A missing file is fine (defaults are used). A malformed file is a hard
    error, since silently ignoring a typo'd config is worse than failing
    loudly.
    """
    merged = dict(DEFAULT_CONFIG)
    if config_path.exists():
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                user_cfg = json.load(f)
        except json.JSONDecodeError as exc:
            raise ConfigError(f"{config_path} is not valid JSON: {exc}") from exc
        if not isinstance(user_cfg, dict):
            raise ConfigError(f"{config_path} must contain a JSON object.")
        merged.update(user_cfg)

    # Backward compat: accept old "video_extensions" key
    if "video_extensions" in merged and "media_extensions" not in merged:
        merged["media_extensions"] = merged.pop("video_extensions")
    elif "video_extensions" in merged:
        # If both present, prefer media_extensions; drop old key
        merged.pop("video_extensions", None)

    return merged


def build_transcription_config(raw: dict[str, Any], overrides: dict[str, Any] | None = None) -> TranscriptionConfig:
    """Build a TranscriptionConfig from raw config dict + non-None CLI overrides."""
    merged = dict(raw)
    if overrides:
        for key, value in overrides.items():
            if value is not None:
                merged[key] = value

    valid_fields = {f.name for f in fields(TranscriptionConfig)}
    kwargs = {k: v for k, v in merged.items() if k in valid_fields}
    return TranscriptionConfig(**kwargs)
