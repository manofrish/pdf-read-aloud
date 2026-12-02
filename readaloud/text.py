"""Text helpers: language detection, Hebrew direction repair, cleanup, sentence splitting."""
from __future__ import annotations

import re
import unicodedata

HEB_LETTER = re.compile(r"[\u05D0-\u05EA]")
LATIN_LETTER = re.compile(r"[A-Za-z]")
FINAL_LETTERS = "ךםןףץ"
# Hebrew points/cantillation marks (niqqud) - kept, TTS engines handle them.
HEB_WORD = re.compile(r"[\u05D0-\u05EA\u0591-\u05C7\u05F0-\u05F4]+")
# A left-to-right run: English words / numbers, including the spaces and punctuation
# *between* them ("Prolegomena zur Geschichte", "J, E, D", "12-15").
LTR_RUN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9.,:;%/\-'’\s]*[A-Za-z0-9])?")


def hebrew_ratio(text: str) -> float:
    heb = len(HEB_LETTER.findall(text))
    lat = len(LATIN_LETTER.findall(text))
    return heb / (heb + lat) if heb + lat else 0.0


def language_of(text: str) -> str:
    """'he' or 'en' (default English when no letters)."""
    return "he" if hebrew_ratio(text) >= 0.5 else "en"


def _final_letter_votes(text: str) -> tuple[int, int]:
    """Count words with final letters at the end (logical) vs at the start (reversed)."""
    logical = reversed_ = 0
    for w in HEB_WORD.findall(text):
        letters = re.sub(r"[^א-ת]", "", w)
        if len(letters) < 2:
            continue
        if letters[-1] in FINAL_LETTERS:
            logical += 1
        if letters[0] in FINAL_LETTERS:
            reversed_ += 1
    return logical, reversed_


def is_visual_order(text: str) -> bool:
    """True if Hebrew text looks stored in visual (reversed) order.

    In correct (logical) Hebrew, final letters (ך ם ן ף ץ) appear only at the END of
    words. When a PDF stores text visually, extraction yields reversed words, so the
    final letters show up at the START.
    """
    logical, reversed_ = _final_letter_votes(text)
    return reversed_ > logical and reversed_ >= 2


def clusters(text: str) -> list[str]:
    """Split into base characters with their combining marks (niqqud stays on its letter)."""
    out: list[str] = []
    for ch in text:
        if out and unicodedata.combining(ch):
            out[-1] += ch
        else:
            out.append(ch)
    return out


def _rev(text: str) -> str:
    return "".join(reversed(clusters(text)))


_MIRROR = str.maketrans("()[]{}<>", ")(][}{><")
HEB_RUN = re.compile(r"[\u0591-\u05F4]+(?:[\s\-\"'׳״]+[\u0591-\u05F4]+)*")


def visual_to_logical(line: str, rtl: bool = True) -> str:
    """Convert a line written in visual (left-to-right on the page) order to logical order.

    RTL line: reverse everything, then re-reverse left-to-right runs (English, numbers).
    LTR line: only reverse the embedded Hebrew runs.
    """
    if not rtl:
        return HEB_RUN.sub(lambda m: _rev(m.group(0)), line)
    rev = _rev(line)
    rev = LTR_RUN.sub(lambda m: _rev(m.group(0)), rev)
    return rev.translate(_MIRROR)


def fix_rtl_punctuation(line: str) -> str:
    """Bidi reordering sometimes leaves a Hebrew line's final period at its start."""
    m = re.match(r"^([.,:;!?]+)\s*(.*[\u05D0-\u05EA].*)$", line)
    return f"{m.group(2)}{m.group(1)}" if m else line


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    # Ligatures and odd spaces commonly produced by PDF extraction.
    repl = {
        "\ufb01": "fi", "\ufb02": "fl", "\ufb00": "ff", "\ufb03": "ffi", "\ufb04": "ffl",
        "\u00a0": " ", "\u2009": " ", "\u200f": "", "\u200e": "", "\u202a": "", "\u202b": "",
        "\u202c": "", "\u00ad": "", "\ufeff": "", "\u2029": " ", "\u2028": " ",
        "\x00": "", "&lrm;": "", "&rlm;": "",
    }
    for a, b in repl.items():
        text = text.replace(a, b)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" ([.,;:!?)\]])(?=\s|$)", r"\1", text)  # gap left by a removed note marker
    return text.strip()


def join_lines(lines: list[str]) -> str:
    """Join the lines of a paragraph, repairing end-of-line hyphenation."""
    out = ""
    for line in lines:
        line = line.strip()
        if not line:
            continue
        if not out:
            out = line
        elif re.search(r"[A-Za-z]-$", out) and re.match(r"[a-z]", line):
            out = out[:-1] + line  # "exam-" + "ple" -> "example"
        else:
            out += " " + line
    return out


_SENT_END = re.compile(r"(?<=[.!?:;׃])[\"'”’)\]]*\s+")


def split_sentences(text: str) -> list[str]:
    parts = [p.strip() for p in _SENT_END.split(text)]
    return [p for p in parts if p]


def chunk_text(text: str, max_chars: int = 1200) -> list[str]:
    """Split a paragraph into TTS-friendly chunks on sentence boundaries."""
    chunks, cur = [], ""
    for s in split_sentences(text):
        while len(s) > max_chars:  # pathological very long sentence
            cut = s.rfind(" ", 0, max_chars)
            cut = cut if cut > 0 else max_chars
            if cur:
                chunks.append(cur)
                cur = ""
            chunks.append(s[:cut])
            s = s[cut:].strip()
        if cur and len(cur) + 1 + len(s) > max_chars:
            chunks.append(cur)
            cur = s
        else:
            cur = f"{cur} {s}".strip()
    if cur:
        chunks.append(cur)
    return chunks


def ends_sentence(text: str) -> bool:
    return bool(re.search(r"[.!?:;׃\"”'’)\]]\s*$", text))


_GLUED_NOTE = re.compile(r"([\u05D0-\u05EA][.,;:!?\"'”׳״)])\d{1,3}(?=\s|$)")
_SPEECH_DROP = re.compile(r"[∗†‡¶\ufffd]+|(?<=\w\w)[*#$+]+(?=[\s,.;:]|$)")


def speech_text(text: str) -> str:
    """Final cleanup before TTS: drop reference symbols that would be spoken
    ("asterisk", "dagger") but carry no meaning when listening."""
    text = _SPEECH_DROP.sub("", _SPEECH_DROP.sub("", text))
    # Footnote numbers glued after a Hebrew word's punctuation in scanned text ("שמואל.1")
    text = _GLUED_NOTE.sub(r"\1", text)
    return re.sub(r"\s{2,}", " ", text).strip()
