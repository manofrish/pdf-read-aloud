"""Command line: readaloud book.pdf  ->  book.mp3"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import extract, tts


def parse_pages(spec: str | None) -> list[int] | None:
    """'1-3,7' -> [0, 1, 2, 6] (0-based)."""
    if not spec:
        return None
    pages: list[int] = []
    for part in spec.split(","):
        if "-" in part:
            a, b = part.split("-")
            pages.extend(range(int(a) - 1, int(b)))
        else:
            pages.append(int(part) - 1)
    return pages


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="readaloud",
        description="Read a PDF aloud (English / Hebrew), skipping footnotes, headers and page numbers.",
    )
    ap.add_argument("pdf", help="input PDF file")
    ap.add_argument("-o", "--output", help="output MP3 (default: <pdf name>.mp3)")
    ap.add_argument("--pages", help="pages to read, e.g. 1-5,8")
    ap.add_argument("--voice", choices=["female", "male"], default="female")
    ap.add_argument("--he-voice", help="override Hebrew voice (e.g. he-IL-AvriNeural)")
    ap.add_argument("--en-voice", help="override English voice (e.g. en-GB-SoniaNeural)")
    ap.add_argument("--rate", default="+0%", help="speech speed, e.g. -10%% or +25%%")
    ap.add_argument("--ocr", action="store_true", help="OCR scanned pages (needs Tesseract with Hebrew)")
    ap.add_argument("--read-figures", action="store_true",
                    help="also read short text labels inside figures/diagrams (skipped by default)")
    ap.add_argument("--text", metavar="FILE", help="also write the text that will be read to FILE")
    ap.add_argument("--preview", metavar="PDF",
                    help="write a color-coded PDF showing what is read (green) and skipped (red/gray)")
    ap.add_argument("--dry-run", action="store_true", help="analyse only, don't create audio")
    ap.add_argument("-q", "--quiet", action="store_true", help="don't print the report")
    args = ap.parse_args(argv)

    if not Path(args.pdf).exists():
        ap.error(f"file not found: {args.pdf}")

    doc = extract.analyze(args.pdf, pages=parse_pages(args.pages), ocr=args.ocr,
                          read_figures=args.read_figures)
    if not args.quiet:
        print(extract.report(doc), file=sys.stderr)

    if args.text:
        Path(args.text).write_text(
            "\n\n".join(
                (f"## {p.text}" if p.kind == "heading" else p.text) for p in doc.paragraphs
            ),
            encoding="utf-8",
        )
        print(f"Text written to {args.text}", file=sys.stderr)
    if args.preview:
        extract.annotate(doc, args.preview)
        print(f"Preview written to {args.preview}", file=sys.stderr)
    if args.dry_run:
        return 0
    if not doc.paragraphs:
        print("Nothing to read.", file=sys.stderr)
        return 1

    vs = tts.VoiceSettings(gender=args.voice, rate=args.rate,
                           he_voice=args.he_voice, en_voice=args.en_voice)
    segments = tts.plan_segments(doc.paragraphs, vs)
    out = args.output or str(Path(args.pdf).with_suffix(".mp3"))

    def progress(done, total):
        print(f"\rSynthesizing speech {done}/{total}", end="", file=sys.stderr, flush=True)

    tts.synthesize(segments, out, vs, progress=progress)
    print(f"\nAudio written to {out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
