"""Web API: analyze, page images, read-along plan and on-demand passage audio."""
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from readaloud import tts, web  # noqa: E402

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture
def client(tmp_path, monkeypatch):
    made = []

    async def fake_synth(seg, rate, sem):  # no network in tests
        p = tts._cache_path(seg, rate)
        p.write_bytes(b"ID3fake-audio")
        made.append(seg.text)
        return p

    monkeypatch.setattr(tts, "_synth_one", fake_synth)
    monkeypatch.setattr(tts, "CACHE_DIR", tmp_path)
    c = TestClient(web.app)
    c.made = made
    return c


def test_read_along_api(client):
    with open(FIX / "he_article.pdf", "rb") as f:
        r = client.post("/api/analyze", files={"file": ("he.pdf", f, "application/pdf")})
    assert r.status_code == 200
    data = r.json()
    job = data["job"]
    assert [p["page"] for p in data["pages"]] == [1, 2]
    first = data["paragraphs"][1]
    page, x0, y0, x1, y1 = first["boxes"][0]
    assert page == 1 and x1 > x0 and y1 > y0
    assert all(s["box"] for s in data["skipped"])

    img = client.get(f"/api/page/{job}/1.png")
    assert img.status_code == 200 and img.content[:4] == b"\x89PNG"
    assert client.get(f"/api/page/{job}/99.png").status_code == 404

    plan = client.get(f"/api/plan/{job}?voice=male").json()
    assert len(plan) >= len(data["paragraphs"])
    assert plan[0]["para"] == 0 and plan[-1]["para"] == len(data["paragraphs"]) - 1

    seg = client.get(f"/api/segment/{job}/0.mp3?voice=male")
    assert seg.status_code == 200 and seg.headers["content-type"] == "audio/mpeg"
    assert client.get(f"/api/segment/{job}/9999.mp3").status_code == 404
    assert client.get(f"/api/plan/{job}?voice=robot").status_code == 400


def test_next_passages_are_prepared_ahead(client):
    with open(FIX / "en_article.pdf", "rb") as f:
        job = client.post("/api/analyze", files={"file": ("en.pdf", f, "application/pdf")}).json()["job"]
    plan = client.get(f"/api/plan/{job}").json()
    assert len(plan) > 5
    # read-along passages are short (a few sentences), so each is ready quickly
    segs = web.jobs[job]["plans"]["female"]
    assert max(len(s.text) for s in segs) <= web.READ_ALONG_CHUNK
    client.get(f"/api/segment/{job}/0.mp3")
    import time
    for _ in range(50):  # background preparation finishes shortly after
        if all(tts._cache_path(segs[j], "+0%").exists() for j in range(1, 1 + web.PREPARE_AHEAD)):
            break
        time.sleep(0.05)
    for j in range(1, 1 + web.PREPARE_AHEAD):
        assert tts._cache_path(segs[j], "+0%").exists(), f"passage {j} was not prepared ahead"
