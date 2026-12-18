"""Discovers media (video and audio) files under a source folder or single file.

Design notes:
- Supports both single media files and directories containing multiple files.
- pathlib handles Unicode/Arabic/space/parenthesis filenames natively on
  both POSIX and Windows.
- Ordering is by POSIX-style relative path (case-insensitive), which is
  deterministic and stable across runs/machines.
"""

from __future__ import annotations

from pathlib import Path

from .models import VideoFile
from .utils import get_logger


class ScanError(ValueError):
    """Raised for invalid scan inputs (missing path, unreadable file, etc.)."""


def validate_source_path(path: Path) -> Path:
    """Validate that input path exists and is either a directory or a regular file."""
    p = Path(path).expanduser()
    if not p.exists():
        raise ScanError(f"Input path does not exist: {p}")
    if not (p.is_dir() or p.is_file()):
        raise ScanError(f"Input path is neither a file nor a directory: {p}")
    return p.resolve()


def validate_source_dir(path: Path) -> Path:
    """Backward-compatible validation for directories only."""
    p = Path(path).expanduser()
    if not p.exists():
        raise ScanError(f"Input path does not exist: {p}")
    if not p.is_dir():
        raise ScanError(f"Input path is not a directory: {p}")
    return p.resolve()


def scan_media(
    source: Path,
    recursive: bool = True,
    extensions: list[str] | None = None,
) -> tuple[Path, list[VideoFile]]:
    """Scan source (directory or single file) and return (source_root, [VideoFile]).

    When source is a single file:
      - source_root is source.parent
      - returns a list containing that single file (relative_path = file.name)
    When source is a directory:
      - source_root is source
      - returns all matching files recursively or non-recursively
    """
    logger = get_logger()
    resolved = validate_source_path(source)
    ext_set = {e.lower() if e.startswith(".") else f".{e.lower()}" for e in (extensions or [])}

    if resolved.is_file():
        stat = resolved.stat()
        if ext_set and resolved.suffix.lower() not in ext_set:
            logger.warning("Input file '%s' does not match media extensions, processing anyway.", resolved.name)
        source_root = resolved.parent
        file_obj = VideoFile(
            absolute_path=resolved,
            relative_path=resolved.name,
            size_bytes=stat.st_size,
            mtime=stat.st_mtime,
        )
        logger.info("Single media file mode: %s", resolved)
        return source_root, [file_obj]

    # Directory scanning
    source_root = resolved
    iterator = resolved.rglob("*") if recursive else resolved.glob("*")

    found: list[VideoFile] = []
    for entry in iterator:
        try:
            if not entry.is_file():
                continue
            if ext_set and entry.suffix.lower() not in ext_set:
                continue
            stat = entry.stat()
        except OSError as exc:
            logger.warning("Skipping unreadable path during scan: %s (%s)", entry, exc)
            continue

        relative = entry.relative_to(source_root).as_posix()
        found.append(
            VideoFile(
                absolute_path=entry,
                relative_path=relative,
                size_bytes=stat.st_size,
                mtime=stat.st_mtime,
            )
        )

    found.sort(key=lambda v: v.relative_path.lower())
    logger.info("Scan of %s found %d media file(s).", source_root, len(found))
    return source_root, found


def scan_videos(
    root: Path,
    recursive: bool = True,
    extensions: list[str] | None = None,
) -> list[VideoFile]:
    """Backward-compatible helper returning just list[VideoFile]."""
    _, files = scan_media(root, recursive=recursive, extensions=extensions)
    return files
