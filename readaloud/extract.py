"""PDF layout analysis: find the main text, skip footnotes, headers, footers and page numbers.

The rule of thumb is "when in doubt, read it": a block is only skipped when there is
clear evidence that it is a footnote / running header / page number. Uncertain blocks
are read aloud and listed in the report, so no main content is lost.
"""
from __future__ import annotations

import re
import shutil
import unicodedata
from collections import Counter
from dataclasses import dataclass, field

import pymupdf

from . import text as T

SUPERSCRIPT_FLAG = 1  # pymupdf span flag bit
BOLD_FLAG = 16

MARKER_RE = re.compile(r"^[\s(\[]*(\d{1,3}|[*†‡§¶]+|[א-ת]['׳]?)[\s).\]]")
SUP_MARKER_RE = re.compile(r"^[\s(\[]*(\d{1,3}|[*†‡§¶]+|[a-z]|[א-ת])[\s).\],]*$")
PAGE_NUM_RE = re.compile(
    r"^[\s\-–—|\[\](){}]*((page|p\.|עמוד|עמ['׳]?)\s*)?\d{1,4}(\s*(of|/|מתוך)\s*\d{1,4})?[\s\-–—|\[\](){}]*$",
    re.I,
)


@dataclass
class Block:
    page: int  # 0-based
    bbox: tuple[float, float, float, float]
    lines: list[str]  # cleaned, logical order, in-text footnote markers removed
    raw_first_line: str  # first line incl. superscript markers (for footnote detection)
    size: float  # char-weighted average font size
    bold: bool
    sup_markers: list[str] = field(default_factory=list)
    rtl: bool = False  # direction used when rebuilding this block's lines
    kind: str = "body"  # body | heading | footnote | header | footer | page_number | figure
    uncertain: bool = False
    reason: str = ""

    @property
    def text(self) -> str:
        return T.join_lines(self.lines)

    @property
    def lang(self) -> str:
        return T.language_of(self.text)

    @property
    def is_read(self) -> bool:
        return self.kind in ("body", "heading")


@dataclass
class Paragraph:
    text: str
    lang: str
    page: int
    kind: str  # body | heading
    # Where the paragraph is on the pages: [(page, (x0, y0, x1, y1)), ...]
    boxes: list = field(default_factory=list)


@dataclass
class PageInfo:
    number: int
    blocks: list[Block]
    scanned: bool = False
    ocr_used: bool = False
    separator_y: float | None = None
    mirrored: bool = False


@dataclass
class Document:
    path: str
    body_size: float
    pages: list[PageInfo]
    paragraphs: list[Paragraph]
    warnings: list[str]

    def blocks(self):
        for p in self.pages:
            yield from p.blocks


# --------------------------------------------------------------------------- raw extraction


def _rebuild_from_positions(chars: list[dict], rtl: bool) -> str:
    """Rebuild a line of text from character positions, in logical order.

    PDF extractors often get right-to-left text subtly wrong (punctuation at the wrong
    end, English phrases reversed, niqqud detached from its letter). Character positions
    on the page are reliable, so: sort letters left-to-right, attach each niqqud mark to
    the letter it sits on, keep the real spaces, then convert visual -> logical order.
    """
    def cx(c):
        return (c["bbox"][0] + c["bbox"][2]) / 2

    items = [c for c in chars
             if (c["c"].strip() and not unicodedata.combining(c["c"]))
             or (c["c"] == " " and not c.get("synthetic"))]
    marks = [c for c in chars if c["c"].strip() and unicodedata.combining(c["c"])]
    items.sort(key=cx)
    letters = [i for i, c in enumerate(items) if c["c"] != " "]
    attached: dict[int, list[str]] = {i: [] for i in letters}
    for m in marks:
        if not letters:
            break
        mo = m["origin"][0]

        def dist(i):
            # A right-to-left letter starts at its right edge, and zero-advance marks are
            # drawn from that same point - in every PDF producer we have seen.
            return abs(items[i]["bbox"][2] - mo)

        attached[min(letters, key=dist)].append(m["c"])

    has_spaces = any(c["c"] == " " for c in items)
    out, prev = "", None
    for i, c in enumerate(items):
        if c["c"] == " ":
            if out and not out.endswith(" "):
                out += " "
            prev = None
            continue
        # No space characters in this PDF: detect word gaps from the spacing instead.
        if (not has_spaces and prev is not None and prev["bbox"][2] - prev["bbox"][0] > 0.5
                and c["bbox"][0] - prev["bbox"][2] > c["size"] * 0.15):
            out += " "
        out += c["c"] + "".join(attached[i])
        prev = c
    return T.visual_to_logical(out.strip(), rtl=rtl)


def _group_rows(lines: list[dict]) -> list[list[dict]]:
    """Group pymupdf lines that sit on the same visual line (RTL text and raised
    footnote markers are often split into separate 'lines')."""
    rows: list[list[dict]] = []
    for line in sorted(lines, key=lambda l: (l["bbox"][1] + l["bbox"][3]) / 2):
        y0, y1 = line["bbox"][1], line["bbox"][3]
        for row in rows:
            r0 = min(l["bbox"][1] for l in row)
            r1 = max(l["bbox"][3] for l in row)
            overlap = min(y1, r1) - max(y0, r0)
            if overlap > 0.5 * min(y1 - y0, r1 - r0):
                row.append(line)
                break
        else:
            rows.append([line])
    for row in rows:
        row.sort(key=lambda l: l["bbox"][0])
    return rows


def _row_text(row: list[dict], rtl: bool, main_size: float, markers: list[str]):
    """Return (clean text without footnote markers, raw text incl. markers, sizes, bold chars)."""
    kept, every = [], []  # chars with positions (for right-to-left rebuilding)
    clean_lines, raw_lines = [], []  # extractor order (fine for left-to-right text)
    sizes = Counter()
    bold = 0
    for line in row:
        clean_parts, raw_parts = [], []
        for s in line["spans"]:
            t = s["text"]
            chars = [dict(c, size=s["size"]) for c in s.get("chars", [])]
            every.extend(chars)
            raw_parts.append(t)
            is_sup = bool(s["flags"] & SUPERSCRIPT_FLAG) or (
                s["size"] <= main_size * 0.8 and s["origin"][1] < line["bbox"][3] - 1
            )
            if t.strip() and is_sup and SUP_MARKER_RE.match(t) and s["size"] < main_size:
                markers.append(t.strip())
                continue
            kept.extend(chars)
            clean_parts.append(t)
            sizes[round(s["size"] * 2) / 2] += len(t.strip())
            if s["flags"] & BOLD_FLAG:
                bold += len(t.strip())
        clean_lines.append("".join(clean_parts))
        raw_lines.append("".join(raw_parts))
    if any(T.HEB_LETTER.search(c["c"]) for c in every):
        clean = _rebuild_from_positions(kept, rtl)
        raw = _rebuild_from_positions(every, rtl)
    else:
        clean, raw = " ".join(clean_lines), " ".join(raw_lines)
    return T.normalize(clean), T.normalize(raw), sizes, bold


def _blocks_from_dict(page_no: int, b: dict) -> list[Block]:
    lines = [l for l in b.get("lines", []) if any(s["text"].strip() for s in l["spans"])]
    if not lines:
        return []
    all_spans = [s for l in lines for s in l["spans"] if s["text"].strip()]
    sizes = Counter()
    for s in all_spans:
        sizes[round(s["size"] * 2) / 2] += len(s["text"].strip())
    main_size = sizes.most_common(1)[0][0]
    rtl = T.hebrew_ratio(" ".join(s["text"] for s in all_spans)) >= 0.5

    # Build rows, then split into separate blocks where the font size jumps
    # (e.g. a heading glued to the first line of a paragraph).
    blocks: list[Block] = []
    cur: dict | None = None
    for row in _group_rows(lines):
        markers: list[str] = []
        clean, raw, rsizes, bold = _row_text(row, rtl, main_size, markers)
        if not clean and not markers:
            continue
        rsize = (sum(k * v for k, v in rsizes.items()) / sum(rsizes.values())) if rsizes else (
            cur["size"] if cur else main_size)
        bbox = pymupdf.Rect(row[0]["bbox"])
        for l in row[1:]:
            bbox |= l["bbox"]
        if cur is None or abs(rsize - cur["size"]) > cur["size"] * 0.12:
            cur = {"rows": [], "raw": raw, "size": rsize, "chars": 0, "bold": 0,
                   "markers": [], "bbox": bbox, "wsize": 0.0}
            blocks.append(cur)
        if clean:
            cur["rows"].append(clean)
        n = sum(rsizes.values())
        cur["chars"] += n
        cur["wsize"] += rsize * n
        cur["bold"] += bold
        cur["markers"] += markers
        cur["bbox"] |= bbox
    out = []
    for c in blocks:
        if not c["rows"]:
            continue
        out.append(Block(
            page=page_no,
            bbox=tuple(c["bbox"]),
            lines=c["rows"],
            raw_first_line=c["raw"],
            size=c["wsize"] / c["chars"] if c["chars"] else c["size"],
            bold=c["bold"] > 0.6 * max(c["chars"], 1),
            sup_markers=c["markers"],
            rtl=rtl,
        ))
    return out


def _separator_lines(page) -> list[tuple[float, float, float]]:
    """Short horizontal rules (x0, x1, y) in the lower part of the page."""
    out = []
    h, w = page.rect.height, page.rect.width
    try:
        drawings = page.get_drawings()
    except Exception:
        return out
    for d in drawings:
        for item in d.get("items", []):
            if item[0] == "l":
                p1, p2 = item[1], item[2]
                if abs(p1.y - p2.y) < 1.0:
                    x0, x1 = sorted((p1.x, p2.x))
                    out.append((x0, x1, p1.y))
            elif item[0] == "re":
                r = item[1]
                if r.height <= 2.5:
                    out.append((r.x0, r.x1, (r.y0 + r.y1) / 2))
    return [(x0, x1, y) for x0, x1, y in out if y > h * 0.4 and 20 < x1 - x0 < w * 0.95]


def _extract_page(page, page_no: int, ocr: bool, ocr_lang: str) -> PageInfo:
    flags = pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES
    d = page.get_text("rawdict", flags=flags)
    info = PageInfo(number=page_no, blocks=[])
    has_text = any(
        c["c"].strip()
        for b in d["blocks"] for l in b.get("lines", []) for s in l["spans"] for c in s.get("chars", [])
    )
    if not has_text and page.get_images():
        info.scanned = True
        if ocr:
            tp = page.get_textpage_ocr(language=ocr_lang, dpi=300, full=True)
            d = page.get_text("rawdict", flags=flags, textpage=tp)
            info.ocr_used = True
    for b in d["blocks"]:
        if b.get("type", 0) != 0:
            continue
        for line in b.get("lines", []):
            for sp in line["spans"]:
                sp["text"] = "".join(c["c"] for c in sp.get("chars", []))
        info.blocks.extend(_blocks_from_dict(page_no, b))
    _fix_mirrored_layer(info)
    return info


def _fix_mirrored_layer(info: PageInfo) -> None:
    """Some PDFs - typically scans with an invisible OCR text layer (e.g. JSTOR) - place
    Hebrew characters left-to-right in reading order instead of where they appear.
    Rebuilding from positions then reverses the text. If most Hebrew words on the page
    come out with final letters (ך ם ן ף ץ) at the start, undo the reversal."""
    logical = reversed_ = 0
    for b in info.blocks:
        lo, rv = T._final_letter_votes(b.text)
        logical, reversed_ = logical + lo, reversed_ + rv
    if reversed_ < 3 or reversed_ <= 2 * logical:
        return
    info.mirrored = True
    for b in info.blocks:
        b.lines = [T.visual_to_logical(l, rtl=b.rtl) if T.HEB_LETTER.search(l) else l for l in b.lines]
        if T.HEB_LETTER.search(b.raw_first_line):
            b.raw_first_line = T.visual_to_logical(b.raw_first_line, rtl=b.rtl)


# --------------------------------------------------------------------------- classification

def _body_size(pages: list[PageInfo]) -> float:
    c = Counter()
    for p in pages:
        for b in p.blocks:
            c[round(b.size * 2) / 2] += len(b.text)
    return c.most_common(1)[0][0] if c else 10.0


def _mark_running_headers(pages: list[PageInfo], doc, body: float) -> None:
    """Page numbers and text repeating in the top/bottom margin of many pages."""
    keyed = Counter()
    for p in pages:
        h = doc[p.number].rect.height
        seen = set()
        for b in p.blocks:
            if b.bbox[1] < h * 0.09 or b.bbox[3] > h * 0.91:
                key = re.sub(r"\d+", "#", b.text.lower())
                if key not in seen:
                    keyed[key] += 1
                    seen.add(key)
    min_repeat = max(2, int(len(pages) * 0.3))
    for p in pages:
        h = doc[p.number].rect.height
        for b in p.blocks:
            top = b.bbox[1] < h * 0.09
            bottom = b.bbox[3] > h * 0.91
            if not (top or bottom):
                continue
            t = b.text
            if PAGE_NUM_RE.match(t) or (len(t) <= 4 and not re.search(r"[.!?]", t)):
                b.kind, b.reason = "page_number", "page number in margin"
            elif keyed[re.sub(r"\d+", "#", t.lower())] >= min_repeat:
                b.kind = "header" if top else "footer"
                b.reason = "repeats on many pages"
            elif b.size <= body * 0.85 and len(t) < 80 and not T.ends_sentence(t):
                b.kind = "header" if top else "footer"
                b.reason = "short small-font text in page margin"
        # A page number is often just above the footer / below the header, outside the
        # margin band: check the first and last remaining text on the page.
        rest = sorted((b for b in p.blocks if b.kind == "body"), key=lambda b: b.bbox[1])
        for b in rest[:1] + rest[-1:]:
            if PAGE_NUM_RE.match(b.text):
                b.kind, b.reason = "page_number", "page number"


def _classify_footnotes(p: PageInfo, page, body: float) -> None:
    h = page.rect.height
    candidates = [b for b in p.blocks if b.kind == "body"]
    if not candidates:
        return
    small = lambda b: b.size <= body * 0.92

    overlaps_x = lambda b, x0, x1: b.bbox[0] < x1 and b.bbox[2] > x0

    # 1) A short horizontal rule with small text below it = classic footnote separator.
    seps = sorted(_separator_lines(page), key=lambda s: s[2])
    for x0, x1, y in seps:
        above_text = [b for b in candidates if b.bbox[3] <= y + 2]
        # The text column the rule sits in: blocks above it that overlap it horizontally.
        col = [b for b in above_text if overlaps_x(b, x0, x1)]
        if not col:
            continue
        cx0, cx1 = min(b.bbox[0] for b in col), max(b.bbox[2] for b in col)
        below = [b for b in candidates if b.bbox[1] >= y - 2 and overlaps_x(b, cx0, cx1)]
        numbered = [b for b in below if MARKER_RE.match(b.raw_first_line + " ")]
        if below and above_text and (all(small(b) for b in below) or len(numbered) >= len(below) / 2):
            p.separator_y = y
            for b in below:
                b.kind, b.reason = "footnote", "below the footnote separator line"
            return

    # 2) No separator: small-font blocks at the bottom of their column, i.e. with no
    #    normal-size text below them in the same column.
    def at_column_bottom(b):
        return not any(
            o is not b and not small(o) and o.bbox[1] >= b.bbox[3] - 1
            and overlaps_x(o, b.bbox[0], b.bbox[2])
            for o in candidates
        )

    region = [b for b in candidates if small(b) and b.bbox[1] > h * 0.45 and at_column_bottom(b)]
    if not region or len(region) == len(candidates):
        _gap_footnotes(candidates, body, h)  # scans: sizes are only approximate
        return  # nothing, or the whole page is small text (then it's the body)

    body_markers = {m.strip("()[] .") for b in candidates if b not in region for m in b.sup_markers}
    starts_marker = [b for b in region if MARKER_RE.match(b.raw_first_line + " ")]
    matched = [
        b for b in starts_marker
        if MARKER_RE.match(b.raw_first_line + " ").group(1) in body_markers
    ]
    if matched or (starts_marker and body_markers):
        reason = "small font at page bottom, numbered like the note markers in the text"
    elif _wide_gap_above(region, candidates, body):
        reason = "smaller text below a wide gap at the page bottom"
    elif max(b.size for b in region) <= body * 0.85:
        reason = "much smaller font at the bottom of the column (bottom note)"
    else:
        if _gap_footnotes(candidates, body, h):
            return
        for b in region:
            b.uncertain = True
            b.reason = "small text at page bottom without clear footnote evidence - read to be safe"
        return
    for b in region:
        b.kind, b.reason = "footnote", reason


def _weighted_size(blocks: list[Block]) -> float:
    n = sum(len(b.text) for b in blocks)
    return sum(b.size * len(b.text) for b in blocks) / n if n else 0.0


def _median_gap(blocks: list[Block], body: float) -> float:
    gaps = sorted(g for a, b in zip(blocks, blocks[1:]) if 0 <= (g := b.bbox[1] - a.bbox[3]) < body * 3)
    return gaps[len(gaps) // 2] if gaps else body * 0.5


def _gap_footnotes(candidates: list[Block], body: float, h: float) -> bool:
    """Footnote area of a scanned page: below a clear gap, the text is somewhat smaller
    AND more tightly spaced than the text above, and is not a table. Font sizes read from a scan's text layer are approximate,
    so 'smaller' alone is not reliable there. Wider gaps are tried first."""
    rows = sorted(candidates, key=lambda b: b.bbox[1])
    if len(rows) < 4:
        return False
    normal = _median_gap(rows, body)
    x0 = min(b.bbox[0] for b in rows)
    x1 = max(b.bbox[2] for b in rows)
    gaps = []
    for i in range(1, len(rows)):
        gap = rows[i].bbox[1] - max(b.bbox[3] for b in rows[:i])
        if rows[i].bbox[1] > h * 0.2 and gap >= max(2.5 * normal, 1.5 * body):
            gaps.append((gap, i))
    for _, i in sorted(gaps, reverse=True):
        above, below = rows[:i], rows[i:]
        # There must be real body text above the gap (not just a title and author line),
        # and the notes must be smaller than the document's normal text size - not just
        # smaller than a big title.
        body_above = [b for b in above if b.size < body * 1.15]
        if len(body_above) < 3 or _weighted_size(below) >= body:
            continue
        smaller = _weighted_size(below) <= _weighted_size(body_above) - 0.3
        tighter = len(below) < 2 or _median_gap(below, body) <= 0.8 * _median_gap(above, body)
        # Table cells sit side by side on the same line; footnote lines do not.
        side_by_side = sum(
            any(o is not b and min(o.bbox[3], b.bbox[3]) - max(o.bbox[1], b.bbox[1]) > 2 for o in below)
            for b in below)
        # ...and footnote lines run the full text width (a table row read as one line
        # still has narrow cells). A short note area (1-3 lines) may be short lines.
        wide = sum((b.bbox[2] - b.bbox[0]) >= 0.5 * (x1 - x0) for b in below) >= 0.6 * len(below)
        not_table = side_by_side <= 0.3 * len(below) and (wide or len(below) <= 3)
        if smaller and tighter and not_table:
            for b in below:
                b.kind, b.uncertain = "footnote", False
                b.reason = "smaller, tighter text below a wide gap at the page bottom"
            return True
    return False


def _wide_gap_above(region: list[Block], candidates: list[Block], body: float) -> bool:
    """Is the bottom region set off from the text above by a gap much wider than the
    normal line spacing? (The footnote area of a scanned page.)"""
    rest = sorted((b for b in candidates if b not in region), key=lambda b: b.bbox[1])
    top = min(b.bbox[1] for b in region)
    x0, x1 = min(b.bbox[0] for b in region), max(b.bbox[2] for b in region)
    above = [b for b in rest if b.bbox[3] <= top + 1 and b.bbox[0] < x1 and b.bbox[2] > x0]
    if not above:
        return False
    gap = top - max(b.bbox[3] for b in above)
    gaps = sorted(g for a, b in zip(rest, rest[1:])
                  if 0 <= (g := b.bbox[1] - a.bbox[3]) < body * 3)
    normal = gaps[len(gaps) // 2] if gaps else body * 0.5
    return gap >= max(2.5 * normal, body * 1.5)


def _mark_figures(p: PageInfo, page, body: float) -> None:
    """Short text labels inside diagrams/images (e.g. 'loop edge', 'Monitor') are noise
    when read aloud. Long text and captions ("Figure 2. ...") are kept."""
    zones = [pymupdf.Rect(im["bbox"]) for im in page.get_image_info()]
    try:
        zones += [r for r in page.cluster_drawings() if r.width > 60 and r.height > 40]
    except Exception:
        pass
    zones = [z + (-4, -4, 4, 4) for z in zones if z.width < page.rect.width * 0.95]
    for b in p.blocks:
        if b.kind != "body" or len(b.text) > 80 or re.match(r"(fig|figure|table|איור|טבלה)", b.text, re.I):
            continue
        r = pymupdf.Rect(b.bbox)
        if any(z.contains(r) for z in zones):
            b.kind, b.reason = "figure", "short label inside a figure/diagram"


def _mark_headings(p: PageInfo, body: float) -> None:
    for b in p.blocks:
        if b.kind == "body" and len(b.text) < 120 and not T.ends_sentence(b.text.rstrip(":")):
            if b.size >= body * 1.15 or (b.bold and len(b.lines) <= 2):
                b.kind = "heading"


# --------------------------------------------------------------------------- reading order

def _reading_order(blocks: list[Block], page) -> list[Block]:
    if not blocks:
        return blocks
    rtl = T.hebrew_ratio(" ".join(b.text for b in blocks)) >= 0.5
    x_min = min(b.bbox[0] for b in blocks)
    x_max = max(b.bbox[2] for b in blocks)
    width = max(x_max - x_min, 1)
    mid = (x_min + x_max) / 2
    spanning = lambda b: (b.bbox[2] - b.bbox[0]) > width * 0.6 or (b.bbox[0] < mid - 5 < mid + 5 < b.bbox[2])

    ordered, segment = [], []

    def flush():
        if not segment:
            return
        left = [b for b in segment if (b.bbox[0] + b.bbox[2]) / 2 < mid]
        right = [b for b in segment if (b.bbox[0] + b.bbox[2]) / 2 >= mid]
        cols = [right, left] if rtl else [left, right]
        for col in cols:
            ordered.extend(sorted(col, key=lambda b: b.bbox[1]))
        segment.clear()

    for b in sorted(blocks, key=lambda b: (b.bbox[1], b.bbox[0])):
        if spanning(b):
            flush()
            ordered.append(b)
        else:
            segment.append(b)
    flush()
    return ordered


def _continues(prev: Block, cur: Block) -> bool:
    """Is `cur` the continuation of `prev` (same paragraph/heading split into two blocks)?"""
    if prev.kind != cur.kind or T.ends_sentence(prev.text):
        return False
    if cur.kind == "heading":
        close = prev.page == cur.page and 0 <= cur.bbox[1] - prev.bbox[3] < prev.size * 1.2
        return close and abs(prev.size - cur.size) < 0.6
    if prev.rtl:
        return not re.match(r"[•\-–]", cur.text)
    return not re.match(r"[A-Z0-9•\-–]", cur.text)


def _build_paragraphs(pages: list[PageInfo]) -> list[Paragraph]:
    paras: list[Paragraph] = []
    prev: Block | None = None
    for p in pages:
        for b in p.blocks:
            if not b.is_read or not b.text:
                continue
            if paras and prev is not None and _continues(prev, b):
                paras[-1].text = T.join_lines([paras[-1].text, b.text])
                paras[-1].boxes.append((b.page, b.bbox))
            else:
                paras.append(Paragraph(text=b.text, lang=b.lang, page=p.number, kind=b.kind,
                                       boxes=[(b.page, b.bbox)]))
            prev = b
    for para in paras:
        para.lang = T.language_of(para.text)
    return paras


NORMAL_TOKEN = re.compile(r"^[\w'’\"“”()\[\]{}.,;:!?\-–—/%=<>+*&@\u0591-\u05F4]+$")


def _mark_garbled(p: PageInfo) -> None:
    """Text from fonts with broken encodings comes out as symbol soup - don't read it."""
    for b in p.blocks:
        t = b.text
        if b.is_read and len(t) >= 15:
            tokens = t.split()
            normal = sum(bool(NORMAL_TOKEN.match(tok)) for tok in tokens)
            if normal / len(tokens) < 0.5 or t.count("\ufffd") > 2:
                b.kind, b.reason = "garbled", "unreadable characters (broken font encoding) - try --ocr"


# --------------------------------------------------------------------------- public API

def analyze(
    path: str,
    pages: list[int] | None = None,
    ocr: bool = False,
    ocr_lang: str = "heb+eng",
    read_figures: bool = False,
) -> Document:
    doc = pymupdf.open(path)
    warnings: list[str] = []
    if ocr and not shutil.which("tesseract"):
        warnings.append("--ocr requested but Tesseract is not installed; scanned pages are skipped.")
        ocr = False
    page_numbers = pages if pages else list(range(doc.page_count))
    infos = [_extract_page(doc[n], n, ocr, ocr_lang) for n in page_numbers]

    for info in infos:
        page_text = " ".join(b.text for b in info.blocks)
        if "JSTOR is a not-for-profit service" in page_text and "jstor.org" in page_text:
            for b in info.blocks:
                b.kind, b.reason = "cover", "JSTOR cover page"
    body = _body_size([i for i in infos if not any(b.kind == "cover" for b in i.blocks)] or infos)
    _mark_running_headers(infos, doc, body)
    for info in infos:
        _classify_footnotes(info, doc[info.number], body)
        if not read_figures:
            _mark_figures(info, doc[info.number], body)
        _mark_headings(info, body)
        _mark_garbled(info)
        info.blocks = _reading_order(info.blocks, doc[info.number])
        if info.scanned and not info.ocr_used:
            warnings.append(
                f"Page {info.number + 1} is a scanned image with no text - run with --ocr to read it."
            )
        if any("�" in b.text for b in info.blocks):
            warnings.append(
                f"Page {info.number + 1} contains unreadable characters (broken font encoding); "
                "try --ocr for this file."
            )
    return Document(
        path=path,
        body_size=body,
        pages=infos,
        paragraphs=_build_paragraphs(infos),
        warnings=warnings,
    )


def report(d: Document) -> str:
    """Human-readable coverage report: what is read, what is skipped and why."""
    total = sum(len(b.text) for b in d.blocks())
    read = sum(len(b.text) for b in d.blocks() if b.is_read)
    lines = [
        f"File: {d.path}",
        f"Pages analysed: {len(d.pages)}   body font size: {d.body_size}",
        f"Characters read aloud: {read:,} of {total:,} ({100 * read / max(total, 1):.1f}%)",
        f"Paragraphs to read: {len(d.paragraphs)}",
    ]
    by_kind = Counter(b.kind for b in d.blocks())
    lines.append("Blocks: " + ", ".join(f"{k}={v}" for k, v in sorted(by_kind.items())))
    for w in d.warnings:
        lines.append(f"WARNING: {w}")
    for p in d.pages:
        skipped = [b for b in p.blocks if not b.is_read]
        unsure = [b for b in p.blocks if b.uncertain]
        if not skipped and not unsure:
            continue
        lines.append(f"\n--- page {p.number + 1} ---")
        for b in skipped:
            lines.append(f"  SKIP [{b.kind}] {b.text[:90]!r}  ({b.reason})")
        for b in unsure:
            lines.append(f"  CHECK [read] {b.text[:90]!r}  ({b.reason})")
    return "\n".join(lines)


COLORS = {
    "body": (0.1, 0.65, 0.2),
    "heading": (0.1, 0.35, 0.9),
    "footnote": (0.9, 0.1, 0.1),
    "header": (0.5, 0.5, 0.5),
    "footer": (0.5, 0.5, 0.5),
    "page_number": (0.5, 0.5, 0.5),
    "figure": (0.6, 0.2, 0.8),
    "garbled": (0.5, 0.3, 0.1),
    "cover": (0.5, 0.5, 0.5),
}


def annotate(d: Document, out_path: str) -> None:
    """Write a copy of the PDF with a colored frame around every block:
    green = read, blue = heading (read), red = footnote (skipped), gray = header/page number
    (skipped), orange = read but uncertain."""
    doc = pymupdf.open(d.path)
    for p in d.pages:
        page = doc[p.number]
        for i, b in enumerate(p.blocks):
            color = (1, 0.55, 0) if b.uncertain else COLORS[b.kind]
            r = pymupdf.Rect(b.bbox) + (-2, -2, 2, 2)
            page.draw_rect(r, color=color, width=1.2)
            label = f"{i + 1}" if b.is_read else b.kind
            page.insert_text((r.x0, r.y0 - 1), label, fontsize=6, color=color)
        if p.separator_y:
            page.draw_line((0, p.separator_y), (12, p.separator_y), color=(0.9, 0.1, 0.1), width=2)
    doc.save(out_path)
