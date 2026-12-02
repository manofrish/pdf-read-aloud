"""Text-to-speech using Microsoft neural voices through edge-tts (free, no API key).

Hebrew paragraphs use a Hebrew voice, English paragraphs an English voice, so mixed
documents sound natural. Audio for each chunk is cached, so re-running is instant and
an interrupted run resumes where it stopped.
"""
from __future__ import annotations

import asyncio
import hashlib
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import edge_tts

from . import text as T
from .extract import Paragraph

VOICES = {
    "he": {"female": "he-IL-HilaNeural", "male": "he-IL-AvriNeural"},
    "en": {"female": "en-US-AvaNeural", "male": "en-US-AndrewNeural"},
}

MP3_BITRATE = 48_000  # edge-tts default output: 24 kHz mono, 48 kbit/s constant bitrate
CACHE_DIR = Path(os.environ.get("READALOUD_CACHE", Path.home() / ".cache" / "readaloud"))


@dataclass
class VoiceSettings:
    gender: str = "female"
    rate: str = "+0%"  # e.g. "-10%" slower, "+20%" faster
    he_voice: str | None = None
    en_voice: str | None = None
    paragraph_pause_ms: int = 600
    heading_pause_ms: int = 1000

    def voice_for(self, lang: str) -> str:
        override = self.he_voice if lang == "he" else self.en_voice
        return override or VOICES[lang][self.gender]


@dataclass
class Segment:
    text: str
    voice: str
    page: int
    pause_after_ms: int
    para_index: int = 0


def plan_segments(paragraphs: list[Paragraph], vs: VoiceSettings,
                  max_chars: int = 1200) -> list[Segment]:
    """Split paragraphs into passages for speech. Smaller passages (read-along mode) are
    ready sooner, so reading starts quickly and the next passage is always prepared."""
    segs: list[Segment] = []
    for idx, para in enumerate(paragraphs):
        voice = vs.voice_for(para.lang)
        chunks = T.chunk_text(T.speech_text(para.text), max_chars=max_chars)
        for i, ch in enumerate(chunks):
            last = i == len(chunks) - 1
            pause = 0
            if last:
                pause = vs.heading_pause_ms if para.kind == "heading" else vs.paragraph_pause_ms
            segs.append(Segment(text=ch, voice=voice, page=para.page,
                                pause_after_ms=pause, para_index=idx))
    return segs


def _cache_path(seg: Segment, rate: str) -> Path:
    h = hashlib.sha256(f"{seg.voice}|{rate}|{seg.text}".encode()).hexdigest()[:32]
    return CACHE_DIR / f"{h}.mp3"


def _proxy() -> str | None:
    return os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or None


async def _synth_one(seg: Segment, rate: str, sem: asyncio.Semaphore) -> Path:
    path = _cache_path(seg, rate)
    if path.exists() and path.stat().st_size > 0:
        return path
    async with sem:
        for attempt in range(4):
            try:
                comm = edge_tts.Communicate(seg.text, seg.voice, rate=rate, proxy=_proxy())
                tmp = path.with_suffix(".part")
                with open(tmp, "wb") as f:
                    async for chunk in comm.stream():
                        if chunk["type"] == "audio":
                            f.write(chunk["data"])
                if tmp.stat().st_size == 0:
                    raise RuntimeError("empty audio")
                tmp.replace(path)
                return path
            except Exception:
                if attempt == 3:
                    raise
                await asyncio.sleep(2 * (attempt + 1))
    return path


def _silence(ms: int) -> bytes:
    """MP3 silence matching edge-tts output (24 kHz mono). Needs ffmpeg; else no pause."""
    if ms <= 0 or not shutil.which("ffmpeg"):
        return b""
    cache = CACHE_DIR / f"silence_{ms}.mp3"
    if not cache.exists():
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
             "anullsrc=r=24000:cl=mono", "-t", f"{ms / 1000:.3f}",
             "-c:a", "libmp3lame", "-b:a", "48k", str(cache)],
            check=True,
        )
    return cache.read_bytes()


async def synthesize_async(
    segments: list[Segment],
    out_path: str,
    vs: VoiceSettings,
    progress: Callable[[int, int], None] | None = None,
    concurrency: int = 4,
) -> list[tuple[float, int]]:
    """Write the MP3 and return a timeline [(start_seconds, paragraph_index), ...]."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    sem = asyncio.Semaphore(concurrency)
    done = 0

    async def run(seg):
        nonlocal done
        p = await _synth_one(seg, vs.rate, sem)
        done += 1
        if progress:
            progress(done, len(segments))
        return p

    paths = await asyncio.gather(*(run(s) for s in segments))

    out = Path(out_path)
    timeline: list[tuple[float, int]] = []
    t = 0.0
    with tempfile.NamedTemporaryFile(delete=False, dir=out.parent or ".", suffix=".part") as f:
        for seg, p in zip(segments, paths):
            if not timeline or timeline[-1][1] != seg.para_index:
                timeline.append((round(t, 2), seg.para_index))
            audio = p.read_bytes()
            silence = _silence(seg.pause_after_ms)
            f.write(audio)
            f.write(silence)
            t += (len(audio) + len(silence)) * 8 / MP3_BITRATE
        tmp = f.name
    os.replace(tmp, out)
    return timeline


def synthesize(segments, out_path, vs, progress=None, concurrency=4):
    return asyncio.run(synthesize_async(segments, out_path, vs, progress, concurrency))
