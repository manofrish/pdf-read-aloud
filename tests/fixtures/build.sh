#!/usr/bin/env bash
# Rebuild the word-processor style fixtures (real footnotes, like a Word export).
# Needs pandoc and LibreOffice.
set -euo pipefail
cd "$(dirname "$0")"
for f in he_article en_article; do
  pandoc "$f.md" -o "$f.docx"
  soffice --headless --convert-to pdf "$f.docx" >/dev/null
  rm "$f.docx"
done
