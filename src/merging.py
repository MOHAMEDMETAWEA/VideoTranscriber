"""Intelligent overlap deduplication for chunked transcription.

When audio is split into overlapping chunks, the overlap region is
transcribed twice — once at the end of chunk N and once at the start of
chunk N+1. This module removes the duplicate segments while preserving
legitimate repeated speech.

The algorithm:
  1. For each pair of adjacent chunks, identify segments from chunk N
     whose *end* time falls within the overlap region.
  2. For each such segment, check if chunk N+1 produced a segment with
     similar text and overlapping timing.
  3. If a match is found, keep only the version from chunk N (which had
     more left context and thus is typically more accurate at the boundary).
  4. Legitimate repeated speech (same words spoken at genuinely different
     times) is never removed, because the timing won't overlap.
"""

from __future__ import annotations

from .models import TranscriptSegment


def _text_similarity(a: str, b: str) -> float:
    """Simple word-overlap similarity (Jaccard) between two texts."""
    words_a = set(a.lower().split())
    words_b = set(b.lower().split())
    if not words_a or not words_b:
        return 0.0
    intersection = words_a & words_b
    union = words_a | words_b
    return len(intersection) / len(union)


def merge_overlapping_segments(
    all_chunk_segments: list[list[TranscriptSegment]],
    chunk_starts: list[float],
    chunk_ends: list[float],
    overlap_seconds: float,
) -> list[TranscriptSegment]:
    """Merge segments from overlapping chunks, removing duplicates.

    Parameters
    ----------
    all_chunk_segments : list of segment lists, one per chunk
    chunk_starts : start time of each chunk in the full timeline
    chunk_ends : end time of each chunk in the full timeline
    overlap_seconds : how many seconds of overlap between adjacent chunks

    Returns
    -------
    A single, deduplicated, chronologically-ordered list of segments.
    """
    if not all_chunk_segments:
        return []

    if len(all_chunk_segments) == 1:
        return list(all_chunk_segments[0])

    if overlap_seconds <= 0:
        # No overlap: simple concatenation
        merged: list[TranscriptSegment] = []
        for segs in all_chunk_segments:
            merged.extend(segs)
        return merged

    # Build the merged list chunk by chunk
    merged = list(all_chunk_segments[0])

    for i in range(1, len(all_chunk_segments)):
        next_segs = all_chunk_segments[i]
        if not next_segs:
            continue

        # The overlap region starts at chunk_starts[i] (which equals
        # chunk_ends[i-1] - overlap_seconds) and ends at chunk_ends[i-1].
        overlap_start = chunk_starts[i]
        overlap_end = chunk_ends[i - 1] if i - 1 < len(chunk_ends) else chunk_starts[i]

        # Find segments from the previous chunk(s) in the overlap region
        prev_overlap_segs = [
            s for s in merged
            if s.end > overlap_start and s.start < overlap_end
        ]

        # For each segment in the new chunk, check if it duplicates one
        # from the overlap region
        dedup_next: list[TranscriptSegment] = []
        for seg in next_segs:
            if seg.start < overlap_end and seg.end > overlap_start:
                # This segment is in the overlap region — check for dups
                is_dup = False
                for prev_seg in prev_overlap_segs:
                    # Check timing overlap
                    timing_overlap = (
                        min(seg.end, prev_seg.end) - max(seg.start, prev_seg.start)
                    )
                    if timing_overlap <= 0:
                        continue
                    # Check text similarity
                    sim = _text_similarity(seg.text.strip(), prev_seg.text.strip())
                    if sim > 0.5:
                        is_dup = True
                        break
                if not is_dup:
                    dedup_next.append(seg)
            else:
                # Outside overlap region — always keep
                dedup_next.append(seg)

        merged.extend(dedup_next)

    # Sort by start time for clean chronological output
    merged.sort(key=lambda s: (s.start, s.end))
    return merged
