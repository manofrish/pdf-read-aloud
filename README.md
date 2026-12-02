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

You need **Python 3.9 or newer** and an internet connection (the voices are online).
Installation takes a few minutes and is done once.

### macOS

**1. Check Python.** Open *Terminal* and run:

```bash
python3 --version
```

If it is missing or older than 3.9, install it from https://www.python.org/downloads/ (or
with Homebrew: `brew install python`) and open a new Terminal window.

**2. Get the code.** The repository is private, so use the GitHub CLI (it handles the
login):

```bash
brew install gh
```
```bash
gh auth login
```
```bash
mkdir -p ~/repos && gh repo clone manofrish/pdf-read-aloud ~/repos/pdf-read-aloud
```

No GitHub CLI? On the repository page click **Code → Download ZIP**, and unzip it to
`~/repos/pdf-read-aloud`.

**3. Install the tool** into its own folder (a "virtual environment"), so it doesn't mix
with other Python programs:

```bash
python3 -m venv ~/pdf-read-aloud-env
```
```bash
~/pdf-read-aloud-env/bin/pip install -e "$HOME/repos/pdf-read-aloud[web]"
```

**4. Make the commands available everywhere** (once):

```bash
echo 'export PATH="$HOME/pdf-read-aloud-env/bin:$PATH"' >> ~/.zshrc && source ~/.zshrc
```

**5. Optional extras:**

```bash
brew install ffmpeg                       # short pauses between paragraphs in MP3 files
```
```bash
brew install tesseract tesseract-lang     # only for scanned PDFs without a text layer (--ocr)
```

**6. Start it:**

```bash
readaloud-web
```

### Windows

1. Install Python from https://www.python.org/downloads/ and tick **"Add python.exe to
   PATH"** in the installer.
2. Get the code: install the GitHub CLI (`winget install GitHub.cli`), run `gh auth login`,
   then `gh repo clone manofrish/pdf-read-aloud $HOME\repos\pdf-read-aloud` - or download
   the ZIP as above.
3. In PowerShell:

```powershell
py -m venv $HOME\pdf-read-aloud-env
```
```powershell
& $HOME\pdf-read-aloud-env\Scripts\pip install -e "$HOME\repos\pdf-read-aloud[web]"
```
```powershell
& $HOME\pdf-read-aloud-env\Scripts\readaloud-web
```

Optional: `winget install ffmpeg`.

### Linux

```bash
sudo apt install python3-venv ffmpeg      # Debian/Ubuntu; ffmpeg is optional
```
```bash
gh repo clone manofrish/pdf-read-aloud ~/repos/pdf-read-aloud
```
```bash
python3 -m venv ~/pdf-read-aloud-env && ~/pdf-read-aloud-env/bin/pip install -e "$HOME/repos/pdf-read-aloud[web]"
```

For scanned PDFs: `sudo apt install tesseract-ocr tesseract-ocr-heb`.

### Updating

Because the tool is installed from your copy of the code (`-e`), updating is just getting
the latest code and restarting `readaloud-web`:

```bash
cd ~/repos/pdf-read-aloud && gh repo sync
```

(or `git pull`, or download the ZIP again). If an update adds new dependencies, run the
`pip install -e` command from step 3 again.

### Uninstalling

Delete the two folders `~/pdf-read-aloud-env` and `~/repos/pdf-read-aloud`, and remove the
`export PATH=...pdf-read-aloud-env...` line from `~/.zshrc`. Cached speech is in
`~/.cache/readaloud` and can be deleted too.

### Troubleshooting

| Problem | Fix |
|---|---|
| `zsh: command not found: pip` | Use the full path `~/pdf-read-aloud-env/bin/pip` (step 3), or `python3 -m pip`. |
| `error: externally-managed-environment` | Don't install into the system Python - use the virtual environment from step 3. |
| `could not read Username for 'https://github.com'` | The repository is private: clone with `gh repo clone` (step 2) or download the ZIP. |
| `readaloud-web: command not found` | Run step 4 and open a new Terminal, or use the full path `~/pdf-read-aloud-env/bin/readaloud-web`. |
| "Speech service failed" | Check the internet connection and try again; the voices are an online service. |
| Port 8000 is already in use | `readaloud-web --port 8001`, then open http://127.0.0.1:8001 |
| `--ocr` says Tesseract is missing | Install it (step 5). If it still can't find the Hebrew data, set `TESSDATA_PREFIX` to Tesseract's `tessdata` folder. |

### התקנה מהירה (macOS)

```bash
gh repo clone manofrish/pdf-read-aloud ~/repos/pdf-read-aloud
```
```bash
python3 -m venv ~/pdf-read-aloud-env
```
```bash
~/pdf-read-aloud-env/bin/pip install -e "$HOME/repos/pdf-read-aloud[web]"
```
```bash
~/pdf-read-aloud-env/bin/readaloud-web
```

הדפדפן ייפתח בכתובת http://127.0.0.1:8000. גוררים לשם קובץ PDF ולוחצים ▶.
אם `gh` לא מותקן: `brew install gh` ואז `gh auth login`. פירוט מלא ופתרון בעיות - למעלה.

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
