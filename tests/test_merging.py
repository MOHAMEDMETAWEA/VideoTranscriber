from __future__ import annotations

from src.merging import merge_overlapping_segments
from src.models import TranscriptSegment


def test_merge_empty_and_single_chunk():
    assert merge_overlapping_segments([], [], [], 10.0) == []

    chunk0 = [TranscriptSegment(0.0, 5.0, "hello world")]
    res = merge_overlapping_segments([chunk0], [0.0], [5.0], 10.0)
    assert len(res) == 1
    assert res[0].text == "hello world"


def test_merge_no_overlap():
    chunk0 = [TranscriptSegment(0.0, 5.0, "part one")]
    chunk1 = [TranscriptSegment(5.0, 10.0, "part two")]
    res = merge_overlapping_segments([chunk0, chunk1], [0.0, 5.0], [5.0, 10.0], overlap_seconds=0.0)
    assert len(res) == 2
    assert res[0].text == "part one"
    assert res[1].text == "part two"


def test_merge_deduplicates_overlapping_speech():
    # Chunk 0 covers 0s to 60s
    # Chunk 1 covers 50s to 110s (overlap is 50s-60s)
    chunk0 = [
        TranscriptSegment(0.0, 20.0, "Introduction to the course"),
        TranscriptSegment(52.0, 58.0, "Now we discuss neural networks"),
    ]
    chunk1 = [
        TranscriptSegment(52.2, 58.1, "Now we discuss neural networks"),  # duplicate
        TranscriptSegment(70.0, 90.0, "Moving on to transformers"),
    ]

    res = merge_overlapping_segments(
        [chunk0, chunk1],
        chunk_starts=[0.0, 50.0],
        chunk_ends=[60.0, 110.0],
        overlap_seconds=10.0,
    )

    assert len(res) == 3
    assert res[0].text == "Introduction to the course"
    assert res[1].text == "Now we discuss neural networks"
    assert res[2].text == "Moving on to transformers"


def test_merge_preserves_legitimate_repeated_speech_at_different_times():
    # Speaker legitimately says "thank you" in both chunks at non-overlapping times
    chunk0 = [
        TranscriptSegment(0.0, 10.0, "Thank you very much"),
    ]
    chunk1 = [
        TranscriptSegment(80.0, 90.0, "Thank you very much"),
    ]

    res = merge_overlapping_segments(
        [chunk0, chunk1],
        chunk_starts=[0.0, 50.0],
        chunk_ends=[60.0, 110.0],
        overlap_seconds=10.0,
    )

    assert len(res) == 2
    assert res[0].text == "Thank you very much"
    assert res[1].text == "Thank you very much"
