"""YouTube input: playlist expansion, caption download and caption parsing.

The rest of the pipeline works on local media files. This module is the one
place that knows about the network: it turns a YouTube video or playlist URL
into a list of entries, pulls the channel's own captions when they exist, and
downloads media for the videos that need local transcription or frame OCR.

Everything here shells out to ``yt-dlp`` rather than reimplementing YouTube's
client, because yt-dlp is the piece that is maintained against YouTube's
changes. If it is missing we say so plainly instead of failing halfway
through a run.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .models import TranscriptSegment
from .utils import get_logger

YOUTUBE_HOSTS = ("youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be", "music.youtube.com")

_VIDEO_ID_RE = re.compile(r"(?:v=|/shorts/|/embed/|youtu\.be/)([A-Za-z0-9_-]{11})")
_LIST_ID_RE = re.compile(r"[?&]list=([A-Za-z0-9_-]+)")


class YouTubeError(RuntimeError):
    """Raised when yt-dlp is missing, blocked, or returns something unusable."""


def ytdlp_path() -> list[str]:
    """Locate yt-dlp.

    It is installed into the project venv, whose Scripts/bin folder is NOT on
    PATH when the app is started as ".venv/Scripts/python.exe server.py", so
    looking on PATH alone would report it missing on a machine where it is
    installed. Check beside the running interpreter first.
    """
    exe_dir = Path(sys.executable).parent
    for name in ("yt-dlp.exe", "yt-dlp"):
        candidate = exe_dir / name
        if candidate.exists():
            return [str(candidate)]
    found = shutil.which("yt-dlp")
    if found:
        return [found]
    try:
        import yt_dlp  # noqa: F401

        return [sys.executable, "-m", "yt_dlp"]
    except ImportError:
        pass
    raise YouTubeError(
        "yt-dlp was not found. Install it with 'pip install yt-dlp' or run "
        "run_app.bat / run_app.sh once, which installs it for you. Local files "
        "work without it."
    )


def is_url(value: str) -> bool:
    return bool(re.match(r"^https?://", value.strip(), re.IGNORECASE))


def is_youtube_url(value: str) -> bool:
    if not is_url(value):
        return False
    return any(host in value for host in YOUTUBE_HOSTS)


def video_id_from_url(url: str) -> Optional[str]:
    match = _VIDEO_ID_RE.search(url)
    return match.group(1) if match else None


def playlist_id_from_url(url: str) -> Optional[str]:
    match = _LIST_ID_RE.search(url)
    return match.group(1) if match else None


def canonical_watch_url(video_id: str) -> str:
    return f"https://www.youtube.com/watch?v={video_id}"


@dataclass
class YouTubeEntry:
    """One video inside a playlist (or a single-video URL)."""

    video_id: str
    title: str
    duration: Optional[float]
    url: str
    index: int = 0
    uploader: Optional[str] = None


@dataclass
class YouTubeSource:
    """A playlist (or single video) resolved to a list of entries."""

    source_url: str
    title: str
    entries: list[YouTubeEntry] = field(default_factory=list)
    playlist_id: Optional[str] = None
    is_playlist: bool = False

    @property
    def total_duration(self) -> float:
        return sum(e.duration or 0.0 for e in self.entries)


def _run(cmd: list[str], timeout: int = 180) -> subprocess.CompletedProcess:
    logger = get_logger()
    logger.debug("Running: %s", " ".join(cmd[:6]) + (" ..." if len(cmd) > 6 else ""))
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise YouTubeError(f"yt-dlp timed out after {timeout}s: {exc}") from exc
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip().splitlines()
        message = detail[-1] if detail else "no output"
        raise YouTubeError(f"yt-dlp failed: {message}")
    return proc


def _human_block_reason(stderr: str) -> str:
    text = stderr.lower()
    if "sign in to confirm" in text or "not a bot" in text:
        return (
            "YouTube is asking this machine to prove it is not a bot. That is a "
            "rate/IP limit, not a problem with the link: retry later, or run with "
            "--cookies-from-browser chrome on a machine where you are signed in."
        )
    if "private" in text:
        return "The video or playlist is private; only its owner can transcribe it."
    if "members-only" in text:
        return "The video is members-only."
    if "unavailable" in text:
        return "The video is unavailable (removed, region-blocked, or age-restricted)."
    return ""


def probe_source(url: str, limit: Optional[int] = None, cookies: Optional[Path] = None) -> YouTubeSource:
    """Resolve a video or playlist URL into entries, without downloading media.

    Uses yt-dlp's flat playlist extraction: one request for the whole list,
    which is what makes counting a 70-video course cheap.
    """
    if not is_url(url):
        raise YouTubeError(f"Not a URL: {url}")
    cmd = [*ytdlp_path(), "-J", "--no-warnings", "--flat-playlist"]
    if cookies:
        cmd += ["--cookies", str(cookies)]
    cmd.append(url)
    proc = _run(cmd, timeout=240)
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise YouTubeError(f"yt-dlp returned unreadable JSON for {url}: {exc}") from exc

    entries: list[YouTubeEntry] = []
    if data.get("_type") == "playlist":
        raw_entries = data.get("entries") or []
        if limit:
            raw_entries = raw_entries[:limit]
        for i, raw in enumerate(raw_entries, start=1):
            vid = raw.get("id") or ""
            if not vid:
                continue
            entries.append(
                YouTubeEntry(
                    video_id=vid,
                    title=raw.get("title") or f"video-{i}",
                    duration=raw.get("duration"),
                    url=raw.get("url") or canonical_watch_url(vid),
                    index=i,
                    uploader=raw.get("uploader"),
                )
            )
        return YouTubeSource(
            source_url=url,
            title=data.get("title") or "YouTube playlist",
            entries=entries,
            playlist_id=data.get("id"),
            is_playlist=True,
        )

    vid = data.get("id") or video_id_from_url(url)
    if not vid:
        raise YouTubeError(f"Could not find a video id in {url}")
    entries.append(
        YouTubeEntry(
            video_id=vid,
            title=data.get("title") or vid,
            duration=data.get("duration"),
            url=canonical_watch_url(vid),
            index=1,
            uploader=data.get("uploader"),
        )
    )
    return YouTubeSource(source_url=url, title=data.get("title") or vid, entries=entries, playlist_id=None)


CAPTION_SUFFIX_PRIORITY = ("-orig", "")


def download_captions(
    entry: YouTubeEntry,
    dest_dir: Path,
    langs: str = "en,ar",
    cookies: Optional[Path] = None,
) -> Optional[tuple[Path, str]]:
    """Download the channel's captions for one video.

    Returns (vtt_path, kind) where kind is "manual" or "auto", or None when the
    video has neither. Manual (channel-written) captions are preferred: they are
    the only ones that are genuinely verbatim.

    A failure on ONE requested language must not throw away the captions that
    did download: yt-dlp exits non-zero when any single track 404s or is rate
    limited, and treating that as "no captions" silently pushed whole playlists
    into local transcription.
    """
    dest_dir.mkdir(parents=True, exist_ok=True)
    base = dest_dir / f"{entry.video_id}.%(ext)s"

    def attempt(language_list: str) -> tuple[list[Path], str]:
        cmd = [
            *ytdlp_path(), "--no-warnings", "--skip-download",
            "--write-subs", "--write-auto-subs",
            "--sub-langs", language_list,
            "--sub-format", "vtt",
            "--sleep-requests", "0.5",
            "-o", str(base),
        ]
        if cookies:
            cmd += ["--cookies", str(cookies)]
        cmd.append(entry.url)
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", timeout=180)
            stderr = proc.stderr or ""
        except subprocess.TimeoutExpired:
            stderr = "timeout"
        return sorted(dest_dir.glob(f"{entry.video_id}.*.vtt")), stderr

    files, stderr = attempt(langs)
    if not files:
        # One retry with the first requested language only: a multi-language
        # request can trip a 429 on the second track even when the first is fine.
        first = langs.split(",")[0].strip()
        time.sleep(2.0)
        files, stderr = attempt(first)

    if not files:
        reason = _human_block_reason(stderr)
        if reason:
            raise YouTubeError(reason)
        if "429" in stderr or "too many requests" in stderr.lower():
            raise YouTubeError(
                "YouTube rate-limited the caption request for this video. Wait a "
                "minute and run again; the videos already done are kept."
            )
        get_logger().warning("No captions available for %s", entry.video_id)
        return None

    def rank(path: Path) -> tuple[int, str]:
        name = path.name
        if "-orig" in name:
            return (0, name)
        for priority, code in enumerate(langs.split(",")):
            if f".{code.strip()}." in name:
                return (1 + priority, name)
        return (99, name)

    chosen = sorted(files, key=rank)[0]
    kind = detect_caption_kind(chosen)
    get_logger().debug("Captions for %s: %s (%s)", entry.video_id, chosen.name, kind)
    return chosen, kind


def _clean_caption_text(text: str) -> str:
    text = re.sub(r"<[^>]+>", "", text)          # <c>, <00:00:01.000>, <font>
    text = text.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    text = text.replace("&quot;", '"').replace("&#39;", "'").replace("&nbsp;", " ")
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _parse_timestamp(value: str) -> float:
    value = value.strip().replace(",", ".")
    parts = value.split(":")
    try:
        if len(parts) == 3:
            h, m, s = parts
            return int(h) * 3600 + int(m) * 60 + float(s)
        if len(parts) == 2:
            m, s = parts
            return int(m) * 60 + float(s)
        return float(parts[0])
    except ValueError:
        return 0.0


@dataclass
class _Cue:
    start: float
    end: float
    text: str


def _iter_cues(vtt_text: str) -> list[_Cue]:
    cues: list[_Cue] = []
    blocks = re.split(r"\n\s*\n", vtt_text.replace("\r\n", "\n"))
    for block in blocks:
        lines = [ln for ln in block.split("\n") if ln.strip()]
        if not lines:
            continue
        if lines[0].strip().upper().startswith(("WEBVTT", "NOTE", "KIND:", "LANGUAGE:")):
            continue
        timing_index = next((i for i, ln in enumerate(lines) if "-->" in ln), None)
        if timing_index is None:
            continue
        timing = lines[timing_index]
        try:
            left, right = timing.split("-->")
            start = _parse_timestamp(left)
            end = _parse_timestamp(right.split()[0])
        except (ValueError, IndexError):
            continue
        text_lines = [_clean_caption_text(ln) for ln in lines[timing_index + 1:]]
        text = " ".join(t for t in text_lines if t).strip()
        if text:
            cues.append(_Cue(start=start, end=end, text=text))
    return cues


def _dedupe_rolling(cues: list[_Cue]) -> list[_Cue]:
    """Drop the repeated carried-over lines YouTube's auto captions emit.

    Auto-generated tracks repeat the previous line at the start of the next
    cue so the caption appears to scroll. Left alone, every sentence is
    duplicated two or three times.
    """
    cleaned: list[_Cue] = []
    previous_words: list[str] = []
    for cue in cues:
        words = cue.text.split()
        if not words:
            continue
        # Strip the longest prefix that repeats the tail of the previous cue.
        overlap = 0
        max_check = min(len(words), len(previous_words))
        for size in range(max_check, 0, -1):
            if words[:size] == previous_words[-size:]:
                overlap = size
                break
        new_words = words[overlap:]
        if not new_words:
            continue
        cleaned.append(_Cue(start=cue.start, end=cue.end, text=" ".join(new_words)))
        previous_words = words
    return cleaned


_SENTENCE_END = re.compile(r"[.!?؟]$")


def captions_to_segments(vtt_path: Path, max_segment_seconds: float = 8.0) -> list[TranscriptSegment]:
    """Turn a VTT caption file into timestamped transcript segments.

    Cues are merged into readable lines: a new segment starts at a sentence
    end, after a long pause, or once the line has run past
    ``max_segment_seconds``. Nothing is invented and nothing is dropped: every
    caption word ends up in exactly one segment.
    """
    text = Path(vtt_path).read_text(encoding="utf-8", errors="replace")
    cues = _dedupe_rolling(_iter_cues(text))

    segments: list[TranscriptSegment] = []
    buf_words: list[str] = []
    buf_start: Optional[float] = None
    buf_end: Optional[float] = None

    def flush() -> None:
        nonlocal buf_words, buf_start, buf_end
        if buf_words and buf_start is not None:
            segments.append(
                TranscriptSegment(
                    start=buf_start,
                    end=buf_end if buf_end is not None else buf_start,
                    text=" ".join(buf_words).strip(),
                )
            )
        buf_words, buf_start, buf_end = [], None, None

    for cue in cues:
        if buf_start is None:
            buf_start = cue.start
        elif cue.start - (buf_end or cue.start) > 2.0:
            flush()
            buf_start = cue.start
        buf_words.extend(cue.text.split())
        buf_end = cue.end
        duration = (buf_end or 0) - (buf_start or 0)
        if _SENTENCE_END.search(cue.text) or duration >= max_segment_seconds:
            flush()

    flush()
    return segments


def detect_caption_kind(vtt_path: Path) -> str:
    """Decide whether a caption file was written by a person or a machine.

    Filenames are not reliable: yt-dlp names a manual track and an automatic
    one the same way. The content is: automatic tracks carry word-level inline
    timing tags (<c>, <00:00:01.000>) and YouTube's rolling
    "align:start position:0%" cue settings, which a human-written caption file
    never has.
    """
    path = Path(vtt_path)
    if "-orig" in path.name:
        return "auto"
    try:
        head = path.read_text(encoding="utf-8", errors="replace")[:20000]
    except OSError:
        return "manual"
    if "<c>" in head or "align:start position" in head or re.search(r"<\d{2}:\d{2}:\d{2}\.\d{3}>", head):
        return "auto"
    return "manual"


def download_media(
    entry: YouTubeEntry,
    dest_dir: Path,
    max_height: int = 480,
    audio_only: bool = False,
    cookies: Optional[Path] = None,
) -> Path:
    """Download one video (or just its audio) for local transcription / OCR.

    Returns the path of the downloaded file. Small resolutions are enough for
    OCR of slides and terminal text, and they keep a 60-video course from
    turning into a hundred gigabytes.
    """
    dest_dir.mkdir(parents=True, exist_ok=True)
    out_template = str(dest_dir / f"{entry.video_id}.%(ext)s")
    if audio_only:
        fmt = "bestaudio/best"
        merge = None
    else:
        fmt = f"bv*[height<={max_height}]+ba/b[height<={max_height}]/b"
        merge = "mp4"
    cmd = [
        *ytdlp_path(), "--no-warnings", "--no-playlist",
        "--sleep-requests", "0.5",
        "-f", fmt,
        "-o", out_template,
    ]
    if merge:
        cmd += ["--merge-output-format", merge]
    if cookies:
        cmd += ["--cookies", str(cookies)]
    cmd.append(entry.url)

    try:
        _run(cmd, timeout=3600)
    except YouTubeError as exc:
        reason = _human_block_reason(str(exc))
        raise YouTubeError(reason or f"Could not download {entry.url}: {exc}") from exc

    for candidate in sorted(dest_dir.glob(f"{entry.video_id}.*")):
        if candidate.suffix.lower() in (".mp4", ".mkv", ".webm", ".m4a", ".opus", ".mp3", ".wav"):
            return candidate
    raise YouTubeError(f"yt-dlp reported success but no media file appeared for {entry.url}")
