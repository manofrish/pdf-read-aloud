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
from fastapi.responses import FileResponse, HTMLResponse

from . import extract, tts

STATIC = Path(__file__).parent / "static"
WORK = Path(tempfile.gettempdir()) / "readaloud-web"
app = FastAPI(title="PDF Read Aloud")
jobs: dict[str, dict] = {}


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
                    "done": 0, "total": 0, "ready": False, "error": None, "timeline": []}
    return {
        "job": job_id,
        "report": extract.report(doc),
        "warnings": doc.warnings,
        "paragraphs": [
            {"text": p.text, "lang": p.lang, "page": p.page + 1, "kind": p.kind}
            for p in doc.paragraphs
        ],
        "skipped": [
            {"text": b.text, "kind": b.kind, "page": b.page + 1, "reason": b.reason}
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
