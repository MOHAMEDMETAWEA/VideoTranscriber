"""SQLite-backed state tracking, keyed by (source_root, relative_path).

One state DB per source folder (see checkpoints.state_db_path), so
different folders never share or clobber each other's history. WAL mode +
commit-per-write means a crash mid-run corrupts, at worst, the row being
written at that instant - never the whole database.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Optional

from .models import ProcessingRecord, ProcessingStatus, VideoFile

_SCHEMA = """
CREATE TABLE IF NOT EXISTS videos (
    relative_path   TEXT PRIMARY KEY,
    absolute_path   TEXT NOT NULL,
    size_bytes      INTEGER NOT NULL,
    mtime           REAL NOT NULL,
    status          TEXT NOT NULL,
    start_time      TEXT,
    end_time        TEXT,
    error           TEXT,
    model           TEXT,
    device          TEXT,
    compute_type    TEXT,
    language        TEXT,
    duration        REAL,
    output_txt      TEXT,
    output_srt      TEXT,
    output_vtt      TEXT,
    output_json     TEXT,
    updated_at      TEXT NOT NULL
);
"""

_MIGRATIONS = [
    # Add output_vtt column if missing (upgrade from v1 schema)
    ("output_vtt", "ALTER TABLE videos ADD COLUMN output_vtt TEXT;"),
]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class StateDB:
    """Thin, explicit wrapper around sqlite3 - no ORM, easy to audit."""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path), timeout=30, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL;")
        self._conn.execute("PRAGMA synchronous=FULL;")
        self._conn.execute(_SCHEMA)
        self._apply_migrations()

    def _apply_migrations(self) -> None:
        """Add columns that may not exist in older databases."""
        existing = {
            row[1] for row in self._conn.execute("PRAGMA table_info(videos)").fetchall()
        }
        for col_name, ddl in _MIGRATIONS:
            if col_name not in existing:
                try:
                    self._conn.execute(ddl)
                except sqlite3.OperationalError:
                    pass  # column already exists (race or partial migration)

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "StateDB":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # -- lookups ----------------------------------------------------------

    def get(self, relative_path: str) -> Optional[ProcessingRecord]:
        row = self._conn.execute(
            "SELECT * FROM videos WHERE relative_path = ?", (relative_path,)
        ).fetchone()
        return _row_to_record(row) if row else None

    def all_records(self) -> list[ProcessingRecord]:
        rows = self._conn.execute("SELECT * FROM videos ORDER BY relative_path COLLATE NOCASE").fetchall()
        return [_row_to_record(r) for r in rows]

    def completed_records(self) -> list[ProcessingRecord]:
        rows = self._conn.execute(
            "SELECT * FROM videos WHERE status = ? ORDER BY relative_path COLLATE NOCASE",
            (ProcessingStatus.COMPLETE.value,),
        ).fetchall()
        return [_row_to_record(r) for r in rows]

    # -- state transitions --------------------------------------------------

    def mark_pending(self, video: VideoFile) -> None:
        self._conn.execute(
            """
            INSERT INTO videos (relative_path, absolute_path, size_bytes, mtime, status, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(relative_path) DO UPDATE SET
                absolute_path = excluded.absolute_path,
                size_bytes = excluded.size_bytes,
                mtime = excluded.mtime,
                updated_at = excluded.updated_at
            """,
            (video.relative_path, str(video.absolute_path), video.size_bytes, video.mtime,
             ProcessingStatus.PENDING.value, _now()),
        )

    def mark_in_progress(self, video: VideoFile, model: str, device: str, compute_type: str) -> None:
        self._conn.execute(
            """
            INSERT INTO videos (relative_path, absolute_path, size_bytes, mtime, status,
                                 start_time, model, device, compute_type, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(relative_path) DO UPDATE SET
                absolute_path = excluded.absolute_path,
                size_bytes = excluded.size_bytes,
                mtime = excluded.mtime,
                status = excluded.status,
                start_time = excluded.start_time,
                model = excluded.model,
                device = excluded.device,
                compute_type = excluded.compute_type,
                error = NULL,
                updated_at = excluded.updated_at
            """,
            (video.relative_path, str(video.absolute_path), video.size_bytes, video.mtime,
             ProcessingStatus.IN_PROGRESS.value, _now(), model, device, compute_type, _now()),
        )

    def mark_complete(
        self,
        video: VideoFile,
        language: str,
        duration: float,
        output_txt: Optional[str],
        output_srt: Optional[str],
        output_json: Optional[str],
        output_vtt: Optional[str] = None,
    ) -> None:
        # UPSERT, not UPDATE: a completion for a row that was never inserted
        # (older database, restored state, hand-edited path) used to update
        # zero rows and silently leave the video marked pending - so it was
        # reprocessed on every run with no error anywhere.
        self._conn.execute(
            """
            INSERT INTO videos (relative_path, absolute_path, size_bytes, mtime, status,
                                end_time, language, duration, output_txt, output_srt,
                                output_vtt, output_json, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(relative_path) DO UPDATE SET
                status = excluded.status,
                end_time = excluded.end_time,
                error = NULL,
                language = excluded.language,
                duration = excluded.duration,
                output_txt = excluded.output_txt,
                output_srt = excluded.output_srt,
                output_vtt = excluded.output_vtt,
                output_json = excluded.output_json,
                updated_at = excluded.updated_at
            """,
            (video.relative_path, str(video.absolute_path), video.size_bytes, video.mtime,
             ProcessingStatus.COMPLETE.value, _now(), language, duration,
             output_txt, output_srt, output_vtt, output_json, _now()),
        )

    def mark_failed(self, video: VideoFile, error: str) -> None:
        self._conn.execute(
            """
            INSERT INTO videos (relative_path, absolute_path, size_bytes, mtime, status,
                                 end_time, error, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(relative_path) DO UPDATE SET
                status = excluded.status,
                end_time = excluded.end_time,
                error = excluded.error,
                updated_at = excluded.updated_at
            """,
            (video.relative_path, str(video.absolute_path), video.size_bytes, video.mtime,
             ProcessingStatus.FAILED.value, _now(), error[:4000], _now()),
        )


def _row_to_record(row: sqlite3.Row) -> ProcessingRecord:
    keys = row.keys()
    return ProcessingRecord(
        relative_path=row["relative_path"],
        absolute_path=row["absolute_path"],
        size_bytes=row["size_bytes"],
        mtime=row["mtime"],
        status=ProcessingStatus(row["status"]),
        start_time=row["start_time"],
        end_time=row["end_time"],
        error=row["error"],
        model=row["model"],
        device=row["device"],
        compute_type=row["compute_type"],
        language=row["language"],
        duration=row["duration"],
        output_txt=row["output_txt"],
        output_srt=row["output_srt"],
        output_vtt=row["output_vtt"] if "output_vtt" in keys else None,
        output_json=row["output_json"],
    )


@contextmanager
def open_state_db(db_path: Path) -> Iterator[StateDB]:
    db = StateDB(db_path)
    try:
        yield db
    finally:
        db.close()
