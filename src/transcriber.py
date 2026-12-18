"""Faster-Whisper transcription with GPU batched inference, anti-hallucination safeguards, chunk-level checkpointing, and overlap merging.

The WhisperModel is loaded once per run and reused across every video.
Chunk-level checkpointing ensures that for long videos (e.g. 5-20 hours),
any interruption saves all completed chunks in the state directory so restarting
resumes from the exact uncompleted chunk without re-transcribing earlier hours.
Batched inference achieves high GPU throughput while strict VAD and repetition
penalties eliminate hallucination loops.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
from pathlib import Path
from typing import Callable, Optional

from .audio import AudioError, has_audio_stream, iter_audio_chunks, probe_duration_seconds
from .hardware import _setup_cuda_dll_directory
from .merging import merge_overlapping_segments
from .models import TranscriptionConfig, TranscriptResult, TranscriptSegment, VideoFile
from .utils import atomic_write_text, clean_transcript_segment, get_logger, safe_component


class TranscriptionError(RuntimeError):
    """Raised when a video cannot be transcribed after any safe fallback."""


class ModelLoadError(RuntimeError):
    """Raised when the Whisper model itself cannot be loaded."""


_OOM_MARKERS = ("out of memory", "cuda error", "cudnn", "cublas", "resource exhausted")


def _is_oom_like(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(marker in msg for marker in _OOM_MARKERS)


def _chunk_checkpoint_path(state_dir: Path, video: VideoFile) -> Path:
    """Deterministic path for saving in-progress chunk checkpoints."""
    rel_hash = hashlib.sha1(video.relative_path.encode("utf-8")).hexdigest()[:10]
    safe_name = safe_component(Path(video.relative_path).name)
    chunks_dir = state_dir / "chunks"
    chunks_dir.mkdir(parents=True, exist_ok=True)
    return chunks_dir / f"{safe_name}_{rel_hash}.json"


class Transcriber:
    """Loads one WhisperModel (and optional batched pipeline) and transcribes videos."""

    def __init__(
        self,
        config: TranscriptionConfig,
        device: str,
        compute_type: str,
        state_dir: Optional[Path] = None,
    ):
        self.config = config
        self.device = device
        self.compute_type = compute_type
        self.state_dir = Path(state_dir) if state_dir else Path("state")
        self._model = None
        self._batched_pipeline = None
        self._logger = get_logger()

    def load(self) -> None:
        """Load the model now (rather than lazily) so failures surface early."""
        _setup_cuda_dll_directory()
        from faster_whisper import BatchedInferencePipeline, WhisperModel

        self._logger.info(
            "Loading Whisper model '%s' (device=%s, compute_type=%s)...",
            self.config.model, self.device, self.compute_type,
        )
        try:
            self._model = WhisperModel(
                self.config.model,
                device=self.device,
                compute_type=self.compute_type,
            )
            if self.config.batch_size > 1:
                try:
                    self._batched_pipeline = BatchedInferencePipeline(self._model)
                except Exception as b_exc:
                    self._logger.debug("BatchedInferencePipeline init skipped: %s", b_exc)
                    self._batched_pipeline = None
        except Exception as exc:
            if self.device == "cuda":
                self._logger.error(
                    "Failed to load model on CUDA (%s). This can mean the model+compute_type "
                    "doesn't fit in VRAM, or CUDA/cuDNN isn't set up correctly. "
                    "Retrying once on CPU (compute_type=int8) as a safe fallback.",
                    exc,
                )
                try:
                    self._model = WhisperModel(self.config.model, device="cpu", compute_type="int8")
                    self.device, self.compute_type = "cpu", "int8"
                    if self.config.batch_size > 1:
                        try:
                            self._batched_pipeline = BatchedInferencePipeline(self._model)
                        except Exception:
                            self._batched_pipeline = None
                    self._logger.warning("Falling back to CPU for this run (device=cpu, compute_type=int8).")
                    return
                except Exception as cpu_exc:
                    raise ModelLoadError(
                        f"Model load failed on both CUDA ({exc}) and CPU fallback ({cpu_exc}). "
                        f"Is the model name '{self.config.model}' valid, and is it already "
                        f"downloaded/cached for offline use?"
                    ) from cpu_exc
            raise ModelLoadError(
                f"Failed to load Whisper model '{self.config.model}' on {self.device}: {exc}. "
                f"If this is the first run, an internet connection is required once to download "
                f"the model; after that it is cached and works offline."
            ) from exc

        self._logger.info("Model loaded successfully on %s (%s).", self.device, self.compute_type)

    def transcribe(
        self,
        video: VideoFile,
        on_chunk_progress: Optional[Callable[[int, int, float, float], None]] = None,
    ) -> TranscriptResult:
        """Transcribe one video via chunked audio extraction with chunk-level checkpointing."""
        if self._model is None:
            raise TranscriptionError("Model was not loaded before transcribe() was called.")

        path = video.absolute_path
        if not has_audio_stream(path):
            raise TranscriptionError(f"No audio stream detected in {video.relative_path}.")

        try:
            duration = probe_duration_seconds(path)
        except AudioError as exc:
            raise TranscriptionError(str(exc)) from exc

        chunk_seconds = max(1.0, self.config.chunk_minutes * 60.0)
        overlap_seconds = max(0.0, min(self.config.chunk_overlap_seconds, chunk_seconds / 4.0))

        stride = max(1.0, chunk_seconds - overlap_seconds)
        total_chunks = max(1, int((max(0.0, duration - chunk_seconds) + stride - 0.001) // stride) + 1)

        # Check for existing chunk checkpoint
        ckpt_path = _chunk_checkpoint_path(self.state_dir, video)
        cached_chunks: dict[str, dict] = {}
        detected_language: str | None = self.config.language
        language_probability: float | None = None

        if ckpt_path.exists():
            try:
                with open(ckpt_path, "r", encoding="utf-8") as f:
                    ckpt_data = json.load(f)
                if (
                    ckpt_data.get("size_bytes") == video.size_bytes
                    and abs(ckpt_data.get("mtime", 0.0) - video.mtime) < 1.0
                ):
                    cached_chunks = ckpt_data.get("chunks", {})
                    detected_language = ckpt_data.get("language") or detected_language
                    language_probability = ckpt_data.get("language_probability")
                    self._logger.info(
                        "Found valid chunk checkpoint for %s (%d/%d chunks already transcribed).",
                        video.relative_path, len(cached_chunks), total_chunks,
                    )
            except Exception as exc:
                self._logger.warning("Could not read chunk checkpoint (%s); starting fresh.", exc)
                cached_chunks = {}

        all_chunk_segments: list[list[TranscriptSegment]] = []
        chunk_starts: list[float] = []
        chunk_ends: list[float] = []

        work_dir = Path(tempfile.mkdtemp(prefix="vtscratch_"))
        chunk_index = 0

        # Build anti-hallucination VAD & decoding parameter dictionary
        vad_params = (
            self.config.vad_parameters
            if self.config.vad_parameters
            else dict(min_silence_duration_ms=500, speech_pad_ms=400, threshold=0.5)
        )

        try:
            for chunk_start, chunk_end, wav_path in iter_audio_chunks(
                path, chunk_seconds, work_dir, overlap_seconds=overlap_seconds
            ):
                chunk_key = str(chunk_index)
                chunk_starts.append(chunk_start)
                chunk_ends.append(chunk_end)

                if chunk_key in cached_chunks:
                    # Restore from checkpoint
                    cached_seg_dicts = cached_chunks[chunk_key].get("segments", [])
                    chunk_segs = [
                        TranscriptSegment(
                            start=s["start"],
                            end=s["end"],
                            text=s["text"],
                            words=s.get("words"),
                        )
                        for s in cached_seg_dicts
                    ]
                    all_chunk_segments.append(chunk_segs)
                    wav_path.unlink(missing_ok=True)
                    self._logger.debug(
                        "Resumed chunk %d [%.1fs-%.1fs] from checkpoint (%d segments)",
                        chunk_index, chunk_start, chunk_end, len(chunk_segs),
                    )
                    if on_chunk_progress:
                        on_chunk_progress(chunk_index + 1, total_chunks, chunk_start, chunk_end)
                    chunk_index += 1
                    continue

                # Transcribe fresh chunk using GPU Batched Pipeline when available
                try:
                    kwargs = {
                        "language": self.config.language or detected_language,
                        "task": "transcribe",  # strictly transcribe, NEVER translate
                        "beam_size": self.config.beam_size,
                        "temperature": self.config.temperature,
                        "word_timestamps": self.config.word_timestamps,
                        "repetition_penalty": self.config.repetition_penalty,
                        "no_repeat_ngram_size": self.config.no_repeat_ngram_size,
                        "no_speech_threshold": self.config.no_speech_threshold,
                        "compression_ratio_threshold": self.config.compression_ratio_threshold,
                        "log_prob_threshold": self.config.log_prob_threshold,
                        "condition_on_previous_text": self.config.condition_on_previous_text,
                    }
                    if self.config.word_timestamps:
                        kwargs["hallucination_silence_threshold"] = 2.0
                    if self.config.initial_prompt:
                        kwargs["initial_prompt"] = self.config.initial_prompt
                    if self.config.vad_filter:
                        kwargs["vad_filter"] = True
                        kwargs["vad_parameters"] = vad_params
                    else:
                        kwargs["vad_filter"] = False

                    if self._batched_pipeline and self.config.batch_size > 1:
                        # Use BatchedInferencePipeline for high GPU throughput
                        segments_iter, info = self._batched_pipeline.transcribe(
                            str(wav_path),
                            batch_size=self.config.batch_size,
                            **kwargs,
                        )
                    else:
                        # Sequential inference
                        segments_iter, info = self._model.transcribe(str(wav_path), **kwargs)

                    if detected_language is None:
                        detected_language = info.language
                        language_probability = info.language_probability

                    chunk_segs: list[TranscriptSegment] = []
                    for seg in segments_iter:
                        cleaned_text = clean_transcript_segment(seg.text)
                        if not cleaned_text:
                            continue
                        words = None
                        if self.config.word_timestamps and getattr(seg, "words", None):
                            words = [
                                {
                                    "start": round(w.start + chunk_start, 3),
                                    "end": round(w.end + chunk_start, 3),
                                    "word": w.word,
                                }
                                for w in seg.words
                            ]
                        chunk_segs.append(
                            TranscriptSegment(
                                start=round(seg.start + chunk_start, 3),
                                end=round(seg.end + chunk_start, 3),
                                text=cleaned_text,
                                words=words,
                            )
                        )

                    all_chunk_segments.append(chunk_segs)

                    # Update checkpoint
                    cached_chunks[chunk_key] = {
                        "start": chunk_start,
                        "end": chunk_end,
                        "segments": [
                            {
                                "start": s.start,
                                "end": s.end,
                                "text": s.text,
                                **({"words": s.words} if s.words else {}),
                            }
                            for s in chunk_segs
                        ],
                    }
                    checkpoint_payload = {
                        "video_relative_path": video.relative_path,
                        "size_bytes": video.size_bytes,
                        "mtime": video.mtime,
                        "duration": duration,
                        "language": detected_language,
                        "language_probability": language_probability,
                        "chunks": cached_chunks,
                    }
                    atomic_write_text(ckpt_path, json.dumps(checkpoint_payload, ensure_ascii=False, indent=2))

                    if on_chunk_progress:
                        on_chunk_progress(chunk_index + 1, total_chunks, chunk_start, chunk_end)

                except Exception as exc:
                    if _is_oom_like(exc) and self.device == "cuda":
                        raise TranscriptionError(
                            f"GPU ran out of memory / CUDA error while transcribing "
                            f"{video.relative_path} at ~{chunk_start:.0f}s: {exc}. "
                            f"Try a smaller model, a smaller --compute-type (e.g. int8_float16), "
                            f"or --device cpu."
                        ) from exc
                    raise TranscriptionError(
                        f"Transcription failed on {video.relative_path} at chunk {chunk_index} "
                        f"(~{chunk_start:.0f}s): {exc}"
                    ) from exc
                finally:
                    wav_path.unlink(missing_ok=True)
                    chunk_index += 1

        finally:
            shutil.rmtree(work_dir, ignore_errors=True)

        # Merge overlapping chunks into final deduplicated segment list
        final_segments = merge_overlapping_segments(
            all_chunk_segments, chunk_starts, chunk_ends, overlap_seconds
        )

        # Clean up chunk checkpoint file upon complete success
        try:
            ckpt_path.unlink(missing_ok=True)
        except OSError:
            pass

        if not final_segments:
            self._logger.warning(
                "No speech segments detected in %s (silent, music-only, or below VAD threshold).",
                video.relative_path,
            )

        return TranscriptResult(
            video=video,
            duration=duration,
            language=detected_language or "unknown",
            language_probability=language_probability,
            segments=final_segments,
            model=self.config.model,
            device=self.device,
            compute_type=self.compute_type,
            task="transcribe",
        )
