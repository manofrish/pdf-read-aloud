"""Generate synthetic test PDFs that mimic real books/papers with footnotes."""
from __future__ import annotations

import pymupdf

W, H = 595, 842  # A4
MARGIN = 60
HEB_FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"

EN_BODY = [
    "The history of reading aloud is long. In the ancient world most texts were read with the voice{1}, "
    "and silent reading was considered unusual.",
    "Scholars have debated this question for more than a century{2}. The evidence comes from letters, "
    "inscriptions and the manuscripts themselves, which were often written without spaces between words.",
    "Modern technology has returned us, in a sense, to the older practice. Audio books and synthetic "
    "voices allow a listener to follow a long argument while walking, driving or resting the eyes, and",
]
EN_PAGE2 = [
    "this paragraph continues the sentence that began on the previous page without a break.",
    "A final paragraph closes the chapter{3}.",
]
EN_NOTES = {
    1: "See Smith, Reading in Antiquity (Oxford, 1999), 45-67.",
    2: "For a summary of the debate see Jones 2004, pp. 12-19; cf. Brown 2010.",
    3: "This note should never be read aloud.",
}

HE_BODY = [
    "בראשית ימי הדפוס נהגו הקוראים לקרוא בקול רם{1}, והקריאה השקטה נחשבה למנהג חריג.",
    "חוקרים רבים עסקו בשאלה זו במשך יותר ממאה שנה{2}. העדויות מגיעות ממכתבים, מכתובות ומכתבי היד עצמם.",
    "בשנת 1450 המציא Gutenberg את מכונת הדפוס, ובשנת 1517 כבר נדפסו אלפי ספרים.",
    "בְּרֵאשִׁית בָּרָא אֱלֹהִים אֵת הַשָּׁמַיִם וְאֵת הָאָרֶץ.",
    "הטכנולוגיה המודרנית מחזירה אותנו במובן מסוים אל המנהג הקדום. ספרי שמע וקולות סינתטיים מאפשרים למאזין לעקוב אחר טיעון ארוך.",
]
HE_NOTES = {
    1: "ראו כהן, הקריאה בעת העתיקה, ירושלים תשנ\"ט, עמ' 45.",
    2: "לסיכום הוויכוח ראו לוי 2004, עמ' 12-19.",
}


def _render_par(page, y, text, notes_used, fontsize=11, rtl=False, x0=MARGIN, x1=W - MARGIN):
    """Insert a paragraph; '{n}' becomes a superscript footnote marker."""
    parts = []
    import re
    for piece in re.split(r"(\{\d+\})", text):
        m = re.fullmatch(r"\{(\d+)\}", piece)
        if m:
            notes_used.append(int(m.group(1)))
            parts.append(f"<sup>{m.group(1)}</sup>")
        else:
            parts.append(piece)
    html = "".join(parts)
    direction = "rtl" if rtl else "ltr"
    css = f"* {{font-family: sans-serif; font-size: {fontsize}pt; direction: {direction}; text-align: justify;}}"
    rect = pymupdf.Rect(x0, y, x1, y + 400)
    spare, _ = page.insert_htmlbox(rect, f'<p dir="{direction}">{html}</p>', css=css)
    used = rect.height - spare
    return y + used + 8


def _notes(page, nums, notes, rtl=False, separator=True, fontsize=8.5):
    if not nums:
        return
    y = H - 70 - 16 * len(nums)
    if separator:
        if rtl:
            page.draw_line((W - MARGIN - 150, y - 6), (W - MARGIN, y - 6), width=0.6)
        else:
            page.draw_line((MARGIN, y - 6), (MARGIN + 150, y - 6), width=0.6)
    for n in nums:
        y = _render_par(page, y, f"<sup>{n}</sup> {notes[n]}", [], fontsize=fontsize, rtl=rtl) - 4


def _chrome(page, n, title, rtl=False):
    page.insert_htmlbox(pymupdf.Rect(MARGIN, 25, W - MARGIN, 45),
                        f'<p style="text-align:center">{title}</p>',
                        css="* {font-family: sans-serif; font-size: 8pt; color: gray;}")
    page.insert_htmlbox(pymupdf.Rect(MARGIN, H - 40, W - MARGIN, H - 20),
                        f'<p style="text-align:center">{n}</p>',
                        css="* {font-family: sans-serif; font-size: 9pt;}")


def english(path, separator=True):
    doc = pymupdf.open()
    for i, (body, ) in enumerate([(EN_BODY,), (EN_PAGE2,)]):
        page = doc.new_page(width=W, height=H)
        _chrome(page, i + 1, "A Short History of Reading")
        y = 80
        if i == 0:
            y = _render_par(page, y, "<b>Chapter One: Voices</b>", [], fontsize=16)
        used = []
        for par in body:
            y = _render_par(page, y, par, used)
        _notes(page, used, EN_NOTES, separator=separator)
    doc.save(path)


def hebrew(path):
    doc = pymupdf.open()
    for i in range(2):
        page = doc.new_page(width=W, height=H)
        _chrome(page, i + 1, "תולדות הקריאה", rtl=True)
        y = 80
        used = []
        pars = HE_BODY if i == 0 else ["פסקה אחרונה זו חותמת את הפרק."]
        for par in pars:
            y = _render_par(page, y, par, used, rtl=True)
        _notes(page, used, HE_NOTES, rtl=True)
    doc.save(path)


def two_column(path):
    doc = pymupdf.open()
    page = doc.new_page(width=W, height=H)
    _chrome(page, 1, "Journal of Examples")
    y = _render_par(page, 80, "<b>A Two Column Article</b>", [], fontsize=16)
    mid = W / 2
    yl = y
    for par in ["LEFT1 The first column begins here and explains the method in some detail.",
                "LEFT2 The first column continues with a second paragraph of results."]:
        yl = _render_par(page, yl, par, [], x0=MARGIN, x1=mid - 10)
    yr = y
    for par in ["RIGHT1 The second column starts with the discussion of the results.",
                "RIGHT2 The second column ends with the conclusion of the article."]:
        yr = _render_par(page, yr, par, [], x0=mid + 10, x1=W - MARGIN)
    doc.save(path)


def hebrew_visual(path):
    """Hebrew stored in *visual* order (reversed), as produced by some old tools."""
    doc = pymupdf.open()
    page = doc.new_page(width=W, height=H)
    line = "שלום עולם, זהו טקסט בעברית שנשמר בסדר הפוך בשנת 2024 לצורך בדיקה."
    visual = line[::-1].replace("4202", "2024")
    page.insert_text((MARGIN, 100), visual, fontfile=HEB_FONT, fontname="dv", fontsize=12)
    doc.save(path)


def hebrew_mirrored_ocr(path):
    """A scanned page's invisible OCR layer with Hebrew placed left-to-right in reading
    order (as in JSTOR scans): the positions are mirrored relative to the page image."""
    doc = pymupdf.open()
    page = doc.new_page(width=W, height=H)
    lines = [
        "לידת משה בראי המיתולוגיה המצרית",
        "סיפור הולדתו של משה בספר שמות הוא אחד הסיפורים המוכרים ביותר במקרא.",
        "החוקרים הצביעו על הקבלות רבות בין הסיפור לבין מיתוסים מן המזרח הקדום.",
    ]
    for i, line in enumerate(lines):
        page.insert_text((MARGIN, 100 + 20 * i), line, fontfile=HEB_FONT, fontname="dv",
                         fontsize=11, render_mode=3)  # 3 = invisible text, as in OCR layers
    doc.save(path)


def title_page(path):
    """An article's first page: big title, author, a gap, then normal body text and no
    footnotes. Nothing here may be skipped."""
    doc = pymupdf.open()
    page = doc.new_page(width=W, height=H)
    page.insert_text((MARGIN, 120), "Moses in Egypt: A Study", fontsize=20)
    page.insert_text((MARGIN, 150), "Author Name", fontsize=14)
    for i in range(12):
        page.insert_text((MARGIN, 260 + 18 * i),
                         f"Body line {i + 1} of the article, written in the normal text size.", fontsize=11)
    doc.save(path)


ALL = {
    "english.pdf": english,
    "english_no_separator.pdf": lambda p: english(p, separator=False),
    "hebrew.pdf": hebrew,
    "two_column.pdf": two_column,
    "hebrew_visual.pdf": hebrew_visual,
    "hebrew_mirrored_ocr.pdf": hebrew_mirrored_ocr,
    "title_page.pdf": title_page,
}

if __name__ == "__main__":
    import sys
    from pathlib import Path

    out = Path(sys.argv[1] if len(sys.argv) > 1 else "samples")
    out.mkdir(exist_ok=True)
    for name, fn in ALL.items():
        fn(str(out / name))
        print(out / name)
