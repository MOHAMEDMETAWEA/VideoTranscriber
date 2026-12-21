from __future__ import annotations

import pytest

fastapi = pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

import server  # noqa: E402
from src.youtube import YouTubeEntry, YouTubeSource  # noqa: E402


def test_scan_routes_a_url_to_playlist_probe(monkeypatch):
    fake = YouTubeSource(
        source_url="https://www.youtube.com/playlist?list=PL1",
        title="CCNP ENCOR",
        entries=[
            YouTubeEntry("abc", "Intro", 600.0, "https://youtu.be/abc", index=1),
            YouTubeEntry("def", "Labs", 900.0, "https://youtu.be/def", index=2),
        ],
        playlist_id="PL1",
        is_playlist=True,
    )
    monkeypatch.setattr(server, "probe_source", lambda url, limit=None: fake)

    client = TestClient(server.app)
    resp = client.post("/api/scan", json={"path": "https://www.youtube.com/playlist?list=PL1"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["count"] == 2
    assert body["is_url"] is True
    assert body["title"] == "CCNP ENCOR"
    assert body["files"][0]["relative_path"].startswith("001.")
    assert body["total_duration"] == "25m 00s"


def test_scan_still_rejects_a_missing_local_path(tmp_path):
    client = TestClient(server.app)
    resp = client.post("/api/scan", json={"path": str(tmp_path / "nope")})
    assert resp.status_code == 404
