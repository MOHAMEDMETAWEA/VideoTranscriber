from __future__ import annotations

from pathlib import Path

import pytest

from src import ocr
from src.models import OnScreenBlock


class _Frame:
    def __init__(self, time: float, path: Path):
        self.time = time
        self.path = path


def _make_frames(tmp_path: Path, count: int) -> list[_Frame]:
    frames = []
    for i in range(count):
        p = tmp_path / f"frame_{i:06d}.jpg"
        p.write_bytes(f"frame-{i}".encode())
        frames.append(_Frame(time=i * 3.0, path=p))
    return frames


def test_clean_lines_drops_noise_but_keeps_real_text():
    raw = "  R1# show ip route  \n\n---\n\n  :\nO 10.0.0.0/8 via 192.168.1.1\nR1# show ip route\n"
    cleaned = ocr._clean_lines(raw)
    assert "R1# show ip route" in cleaned
    assert "O 10.0.0.0/8 via 192.168.1.1" in cleaned
    # duplicated line appears once, pure punctuation lines are gone
    assert cleaned.count("R1# show ip route") == 1
    assert "---" not in cleaned


def test_frames_with_same_text_merge_into_one_block(tmp_path: Path, monkeypatch):
    frames = _make_frames(tmp_path, 4)
    texts = iter(["Topology A", "Topology A", "Topology A", "Topology B"])
    monkeypatch.setattr(ocr, "ocr_image", lambda *a, **k: (next(texts), 88.0))

    blocks = ocr.frames_to_blocks(frames, "eng", interval=3.0)
    assert [b.text for b in blocks] == ["Topology A", "Topology B"]
    assert blocks[0].start == 0.0
    assert blocks[0].end == 9.0     # three frames of 3s each
    assert blocks[1].start == 9.0


def test_empty_ocr_output_produces_no_block(tmp_path: Path, monkeypatch):
    frames = _make_frames(tmp_path, 2)
    monkeypatch.setattr(ocr, "ocr_image", lambda *a, **k: ("", None))
    assert ocr.frames_to_blocks(frames, "eng", interval=3.0) == []


def test_identical_frames_are_not_read_twice(tmp_path: Path, monkeypatch):
    frames = _make_frames(tmp_path, 3)
    for f in frames:
        f.path.write_bytes(b"same-bytes")
    calls = {"n": 0}

    def fake_ocr(*a, **k):
        calls["n"] += 1
        return "Static slide", 90.0

    monkeypatch.setattr(ocr, "ocr_image", fake_ocr)
    blocks = ocr.frames_to_blocks(frames, "eng", interval=3.0)
    assert calls["n"] == 1
    assert len(blocks) == 1
    assert blocks[0].end == 9.0


def test_near_identical_text_is_one_block_and_keeps_longer_reading(tmp_path: Path, monkeypatch):
    frames = _make_frames(tmp_path, 2)
    base = "Interface GigabitEthernet0/1 is up, line protocol is up"
    texts = iter([base, base + " "])
    monkeypatch.setattr(ocr, "ocr_image", lambda *a, **k: (next(texts), 70.0))
    blocks = ocr.frames_to_blocks(frames, "eng", interval=3.0)
    assert len(blocks) == 1
    assert blocks[0].text.startswith("Interface GigabitEthernet0/1 is up")


def test_ocr_image_parses_tsv_and_drops_low_confidence(tmp_path: Path, monkeypatch):
    tsv = "\n".join([
        "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext",
        "5\t1\t1\t1\t1\t1\t0\t0\t10\t10\t95.0\tshow",
        "5\t1\t1\t1\t1\t2\t0\t0\t10\t10\t92.0\trun",
        "5\t1\t1\t1\t1\t3\t0\t0\t10\t10\t12.0\tgarbage",
    ])

    class P:
        returncode = 0
        stdout = tsv
        stderr = ""

    monkeypatch.setattr(ocr.subprocess, "run", lambda *a, **k: P())
    text, conf = ocr.ocr_image(tmp_path / "f.jpg", "eng")
    assert text == "show run"
    assert "garbage" not in text
    assert conf == pytest.approx(93.5, abs=0.2)
