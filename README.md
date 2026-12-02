# PDF Read Aloud

Turn a PDF — English or Hebrew — into natural-sounding audio. It reads **all of the main
text** and **skips footnotes**, running headers, page numbers and diagram labels.

קורא קובצי PDF בעברית ובאנגלית בקול טבעי: קורא את כל הטקסט הראשי ומדלג על הערות שוליים,
כותרות רצות ומספרי עמודים. תומך בניקוד ובשילוב אנגלית ומספרים בתוך טקסט עברי.

## Features

- **Footnote detection**: uses the footnote separator line, smaller font at the bottom of a
  column, and numbering that matches the note markers in the text. It works per column.
- **Note markers removed**: in-text markers (¹ ² ³) are dropped, so you won't hear
  "the voice *one*".
- **Hebrew handled properly**: right-to-left order is rebuilt from character positions. This
  fixes broken punctuation and reversed English phrases inside Hebrew (`Prolegomena zur
  Geschichte`, `J, E, D`), and keeps niqqud (`בְּרֵאשִׁית בָּרָא`) on the right letters.
- **Layout aware**: handles two-column layouts (right-to-left column order for Hebrew),
  joins sentences that continue onto the next page, repairs hyphenation, and pauses after
  headings.
- **Natural voices**: Microsoft neural voices, Hebrew *Hila* / *Avri* and English *Ava* /
  *Andrew*. The voice switches per paragraph by language. Speed is adjustable.
- **Nothing silently lost**: a report lists every skipped block and why. A color-coded
  preview PDF shows what is read (green) and what is skipped (red/gray). Uncertain text is
  **read**, not dropped.
- **Scanned PDFs**: optional OCR with Tesseract (`heb+eng`).
- **Read along in the PDF**: the web page shows the PDF itself, starts reading right away
  and highlights the paragraph being read on the page. While one passage is read, the next
  ones are already prepared, so there is no waiting between paragraphs. Click any paragraph to read from
  there; change speed or voice on the fly. You can also show the skipped parts hatched in red.
- **MP3 too**: make one MP3 file of the whole document, from the web page or the command line.

## Install

Requires Python 3.9+.

```bash
pip install "pdf-read-aloud[web] @ git+https://github.com/manofrish/pdf-read-aloud.git"
```

Optional:
- **ffmpeg**, for short pauses between paragraphs (`winget install ffmpeg` /
  `brew install ffmpeg` / `apt install ffmpeg`).
- **Tesseract** with the Hebrew language pack, only for scanned PDFs.

## Use

### Web page (easiest)

```bash
readaloud-web
```

Your browser opens at http://127.0.0.1:8000. Drop in a PDF, then either:

- **▶ Read along in the PDF**: press ▶ (or click any paragraph on the page). The paragraph
  being read is highlighted in yellow. Keyboard: space = play/pause, ←/→ = previous/next
  paragraph.
- **♫ Text & MP3**: check the extracted text and skipped blocks, then **Create MP3** to
  download the whole document as one audio file.

### Command line

```bash
readaloud book.pdf                      # -> book.mp3
readaloud book.pdf --voice male --rate +15%
readaloud book.pdf --pages 1-20 -o chapter1.mp3
readaloud book.pdf --dry-run --text book.txt --preview book-preview.pdf   # check first
readaloud scanned.pdf --ocr
```

| Option | Meaning |
|---|---|
| `--voice female\|male` | Hila + Ava, or Avri + Andrew |
| `--he-voice`, `--en-voice` | any Microsoft neural voice, e.g. `en-GB-SoniaNeural` |
| `--rate` | `-10%` slower … `+50%` faster |
| `--pages` | e.g. `1-5,8` |
| `--text FILE` | save the exact text that will be read |
| `--preview PDF` | color-coded copy of the PDF showing read vs. skipped |
| `--read-figures` | also read short labels inside diagrams |
| `--ocr` | OCR scanned pages |
| `--dry-run` | analyze only, no audio |

## How it works

```
PDF ─► characters + fonts + positions (PyMuPDF)
    ─► lines (RTL rebuilt from positions, niqqud attached) ─► blocks (split on font-size change)
    ─► classify: header / page number / footnote / figure label / heading / body
    ─► reading order (columns; RTL for Hebrew) ─► paragraphs (joined across pages)
    ─► TTS per paragraph (language-matched voice, cached) ─► one MP3 + timeline
```

A block is skipped only on clear evidence:

- **Footnote**: below a footnote separator rule in its column, with small or numbered text.
  Or: much smaller text at the bottom of a column. Or: small text at the bottom whose
  numbers match the in-text markers.
- **Header / footer**: text in the top or bottom margin that repeats across pages, or small
  margin text.
- **Page number**: a short number in the margin.
- **Figure label**: short text inside a diagram or image. Captions ("Figure 2. …") are still
  read.
- **Garbled**: broken font encodings that would come out as symbol soup. These are reported,
  with a hint to try `--ocr`.

Small text at the bottom of a page *without* that evidence is read, and flagged as `CHECK`
in the report.

## Notes and limitations

- The voices come through the free Microsoft Edge read-aloud service (via
  [`edge-tts`](https://github.com/rany2/edge-tts)). It needs internet access and no API key.
  It is an unofficial service; if it ever stops working, the TTS layer (`readaloud/tts.py`)
  is small and can be pointed at Azure Speech or Google Cloud TTS.
- Hebrew without niqqud is sometimes ambiguous, so the voice may occasionally mispronounce a
  word.
- Tables are read row by row as text.
- Unusual layouts (marginal notes, endnotes, very complex magazines) may need a look at the
  preview PDF.

## Development

```bash
pip install -e ".[web,dev]"
pytest
```

The tests cover generated PDFs (footnotes with and without a separator, two columns, Hebrew,
reversed visual-order Hebrew) and word-processor PDFs with real footnotes in English and
Hebrew (`tests/fixtures`, rebuilt with `tests/fixtures/build.sh`).
