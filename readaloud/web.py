"""Small local web app: upload a PDF, review what will be read, listen with read-along.

Run:  readaloud-web   (then open http://127.0.0.1:8000)
"""
from __future__ import annotations

import asyncio
import shutil
import tempfile
import uuid
import webbrowser
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, Response

import pymupdf

from . import extract, tts

STATIC = Path(__file__).parent / "static"
WORK = Path(tempfile.gettempdir()) / "readaloud-web"
app = FastAPI(title="PDF Read Aloud")
jobs: dict[str, dict] = {}
_tts_limit = asyncio.Semaphore(4)
_inflight: dict[tuple, asyncio.Task] = {}  # passages being prepared right now
READ_ALONG_CHUNK = 350  # characters per read-along passage: a few sentences
PREPARE_AHEAD = 3       # passages prepared in advance while one is being read


def _job(job_id: str) -> dict:
    if job_id not in jobs:
        raise HTTPException(404, "unknown job")
    return jobs[job_id]


@app.get("/", response_class=HTMLResponse)
def index():
    return (STATIC / "index.html").read_text(encoding="utf-8")


@app.post("/api/analyze")
async def analyze(
    file: UploadFile = File(...),
    ocr: bool = Form(False),
    read_figures: bool = Form(False),
    pages: str = Form(""),
):
    job_id = uuid.uuid4().hex[:12]
    folder = WORK / job_id
    folder.mkdir(parents=True, exist_ok=True)
    pdf = folder / "input.pdf"
    with open(pdf, "wb") as f:
        shutil.copyfileobj(file.file, f)
    from .cli import parse_pages

    try:
        doc = await asyncio.to_thread(
            extract.analyze, str(pdf), parse_pages(pages or None), ocr, "heb+eng", read_figures
        )
    except Exception as e:  # corrupt / encrypted PDF etc.
        raise HTTPException(400, f"Could not read this PDF: {e}")
    await asyncio.to_thread(extract.annotate, doc, str(folder / "preview.pdf"))
    jobs[job_id] = {"doc": doc, "folder": folder, "name": Path(file.filename or "document").stem,
                    "done": 0, "total": 0, "ready": False, "error": None, "timeline": [],
                    "plans": {}}
    pdf_doc = pymupdf.open(str(pdf))
    page_sizes = {p.number: (pdf_doc[p.number].rect.width, pdf_doc[p.number].rect.height)
                  for p in doc.pages}
    return {
        "job": job_id,
        "report": extract.report(doc),
        "warnings": doc.warnings,
        "pages": [
            {"page": n + 1, "width": w, "height": h} for n, (w, h) in page_sizes.items()
        ],
        "paragraphs": [
            {"text": p.text, "lang": p.lang, "page": p.page + 1, "kind": p.kind,
             "boxes": [[pg + 1, *[round(v, 1) for v in bb]] for pg, bb in p.boxes]}
            for p in doc.paragraphs
        ],
        "skipped": [
            {"text": b.text, "kind": b.kind, "page": b.page + 1, "reason": b.reason,
             "box": [round(v, 1) for v in b.bbox]}
            for b in doc.blocks() if not b.is_read
        ],
    }


@app.post("/api/speak/{job_id}")
async def speak(job_id: str, voice: str = Form("female"), rate: int = Form(0)):
    job = _job(job_id)
    vs = tts.VoiceSettings(gender=voice, rate=f"{rate:+d}%")
    segments = tts.plan_segments(job["doc"].paragraphs, vs)
    job.update(done=0, total=len(segments), ready=False, error=None)
    out = job["folder"] / "audio.mp3"

    def progress(done, total):
        job["done"] = done

    async def run():
        try:
            job["timeline"] = await tts.synthesize_async(segments, str(out), vs, progress)
            job["ready"] = True
        except Exception as e:
            job["error"] = f"Speech generation failed: {e}"

    asyncio.create_task(run())
    return {"total": len(segments)}


@app.get("/api/status/{job_id}")
def status(job_id: str):
    job = _job(job_id)
    return {k: job[k] for k in ("done", "total", "ready", "error", "timeline")}


@app.get("/api/audio/{job_id}")
def audio(job_id: str):
    job = _job(job_id)
    path = job["folder"] / "audio.mp3"
    if not path.exists():
        raise HTTPException(404, "audio not ready")
    return FileResponse(path, media_type="audio/mpeg", filename=f"{job['name']}.mp3")


@app.get("/api/page/{job_id}/{page}.png")
def page_image(job_id: str, page: int):
    """Page picture for the read-along viewer (page is 1-based)."""
    job = _job(job_id)
    path = job["folder"] / f"page-{page}.png"
    if not path.exists():
        pdf_doc = pymupdf.open(str(job["folder"] / "input.pdf"))
        if not 1 <= page <= pdf_doc.page_count:
            raise HTTPException(404, "no such page")
        pdf_doc[page - 1].get_pixmap(dpi=144).save(str(path))
    return FileResponse(path, media_type="image/png")


def _plan(job: dict, voice: str) -> list[tts.Segment]:
    if voice not in ("female", "male"):
        raise HTTPException(400, "voice must be female or male")
    if voice not in job["plans"]:
        job["plans"][voice] = tts.plan_segments(
            job["doc"].paragraphs, tts.VoiceSettings(gender=voice), max_chars=READ_ALONG_CHUNK)
    return job["plans"][voice]


@app.get("/api/plan/{job_id}")
def plan(job_id: str, voice: str = "female"):
    """The passages read one by one in read-along mode, with their paragraph."""
    return [{"para": s.para_index} for s in _plan(_job(job_id), voice)]


def _prepare(job_id: str, voice: str, segs: list, index: int) -> asyncio.Task:
    """Start (or join) preparing one passage's speech in the background."""
    key = (job_id, voice, index)
    task = _inflight.get(key)
    if task is None:
        task = asyncio.create_task(tts._synth_one(segs[index], "+0%", _tts_limit))
        _inflight[key] = task

        def done(t: asyncio.Task) -> None:
            _inflight.pop(key, None)
            if not t.cancelled():
                t.exception()  # a failed background preparation is retried on request

        task.add_done_callback(done)
    return task


def _prepare_ahead(job_id: str, voice: str, segs: list, index: int) -> None:
    for j in range(index + 1, min(index + 1 + PREPARE_AHEAD, len(segs))):
        if not tts._cache_path(segs[j], "+0%").exists():
            _prepare(job_id, voice, segs, j)


@app.get("/api/segment/{job_id}/{index}.mp3")
async def segment(job_id: str, index: int, voice: str = "female"):
    """Speech for one passage, made on demand (and cached), so reading starts at once.
    While it is being read, the next passages are already being prepared.
    Speed is changed in the browser, so the audio is always made at normal speed."""
    segs = _plan(_job(job_id), voice)
    if not 0 <= index < len(segs):
        raise HTTPException(404, "no such passage")
    tts.CACHE_DIR.mkdir(parents=True, exist_ok=True)
    _prepare_ahead(job_id, voice, segs, index)
    try:
        path = await asyncio.shield(_prepare(job_id, voice, segs, index))
    except Exception as e:
        raise HTTPException(502, f"Speech service failed: {e}")
    return Response(path.read_bytes(), media_type="audio/mpeg",
                    headers={"Cache-Control": "max-age=86400"})


@app.get("/api/preview/{job_id}")
def preview(job_id: str):
    job = _job(job_id)
    return FileResponse(job["folder"] / "preview.pdf", media_type="application/pdf",
                        filename=f"{job['name']}-preview.pdf")


def main():
    import argparse

    import uvicorn

    ap = argparse.ArgumentParser(prog="readaloud-web")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()
    if not args.no_browser:
        webbrowser.open(f"http://127.0.0.1:{args.port}")
    uvicorn.run(app, host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
