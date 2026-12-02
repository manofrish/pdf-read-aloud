import pytest

from readaloud import analyze, report
from readaloud import text as T
from readaloud.tts import VoiceSettings, plan_segments

from . import samples


@pytest.fixture(scope="session")
def pdfs(tmp_path_factory):
    d = tmp_path_factory.mktemp("pdfs")
    out = {}
    for name, fn in samples.ALL.items():
        fn(str(d / name))
        out[name] = str(d / name)
    return out


def read_text(doc):
    return "\n".join(p.text for p in doc.paragraphs)


@pytest.mark.parametrize("name", ["english.pdf", "english_no_separator.pdf"])
def test_english_reads_body_skips_notes(pdfs, name):
    doc = analyze(pdfs[name])
    text = read_text(doc)
    # every body sentence is present
    for par in samples.EN_BODY + samples.EN_PAGE2:
        for phrase in [par[:30], par[-30:]]:
            assert phrase.replace("{1}", "").replace("{2}", "").replace("{3}", "")[:20] in text
    # no footnote text, no running header, no page numbers
    for note in samples.EN_NOTES.values():
        assert note[:25] not in text
    assert "A Short History of Reading" not in text
    # in-text superscript markers are removed ("voice1," would be read "voice one")
    assert "voice," in text and "voice1" not in text
    assert "century." in text


def test_sentence_across_pages_is_joined(pdfs):
    doc = analyze(pdfs["english.pdf"])
    assert any("resting the eyes, and this paragraph continues" in p.text for p in doc.paragraphs)


def test_heading_detected(pdfs):
    doc = analyze(pdfs["english.pdf"])
    assert doc.paragraphs[0].kind == "heading"
    assert doc.paragraphs[0].text == "Chapter One: Voices"


def test_hebrew(pdfs):
    doc = analyze(pdfs["hebrew.pdf"])
    text = read_text(doc)
    assert "בראשית ימי הדפוס נהגו הקוראים לקרוא בקול רם," in text
    assert "פסקה אחרונה זו חותמת את הפרק." in text
    # mixed Hebrew / numbers / English keeps the right order
    assert "בשנת 1450 המציא Gutenberg את מכונת הדפוס, ובשנת 1517 כבר נדפסו אלפי ספרים." in text
    # niqqud preserved
    assert "בְּרֵאשִׁית בָּרָא אֱלֹהִים" in text
    for note in samples.HE_NOTES.values():
        assert note[:12] not in text
    assert "תולדות הקריאה" not in text
    assert all(p.lang == "he" for p in doc.paragraphs)


def test_two_columns_in_order(pdfs):
    doc = analyze(pdfs["two_column.pdf"])
    text = read_text(doc)
    order = [text.index(k) for k in ["LEFT1", "LEFT2", "RIGHT1", "RIGHT2"]]
    assert order == sorted(order)
    assert "Journal of Examples" not in text


def test_hebrew_visual_order_repaired(pdfs):
    doc = analyze(pdfs["hebrew_visual.pdf"])
    text = read_text(doc)
    assert text.startswith("שלום עולם, זהו טקסט בעברית")
    assert text.endswith(".")


def test_hebrew_mirrored_ocr_layer(pdfs):
    doc = analyze(pdfs["hebrew_mirrored_ocr.pdf"])
    assert doc.pages[0].mirrored
    text = read_text(doc)
    assert "לידת משה בראי המיתולוגיה המצרית" in text
    assert "סיפור הולדתו של משה בספר שמות" in text


def test_page_number_in_brackets_above_footer():
    from readaloud.extract import PAGE_NUM_RE
    assert PAGE_NUM_RE.match("[116]") and PAGE_NUM_RE.match("- 12 -") and PAGE_NUM_RE.match("(7)")
    assert not PAGE_NUM_RE.match("[116] see above")


def test_title_gap_is_not_a_footnote_area(pdfs):
    doc = analyze(pdfs["title_page.pdf"])
    assert [b.kind for b in doc.blocks() if not b.is_read] == []
    assert "Body line 12 of the article" in read_text(doc)


def test_report_lists_skipped(pdfs):
    r = report(analyze(pdfs["english.pdf"]))
    assert "SKIP [footnote]" in r
    assert "SKIP [page_number]" in r


def test_visual_detection_and_conversion():
    logical = "שלום עולם, זה מבחן ארוך"
    assert not T.is_visual_order(logical)
    assert T.is_visual_order(logical[::-1])
    assert T.visual_to_logical("ABC 2024 םולש") == "שלום ABC 2024"
    # an English phrase inside Hebrew keeps its word order
    assert T.visual_to_logical("Prolegomena zur Geschichte ורפס") == "ספרו Prolegomena zur Geschichte"


def test_chunking_and_voices():
    long = " ".join(f"Sentence number {i} is here." for i in range(200))
    chunks = T.chunk_text(long, max_chars=300)
    assert all(len(c) <= 300 for c in chunks)
    assert " ".join(chunks) == long

    from readaloud.extract import Paragraph
    segs = plan_segments(
        [Paragraph("שלום לכולם.", "he", 0, "heading"), Paragraph("Hello there.", "en", 0, "body")],
        VoiceSettings(),
    )
    assert segs[0].voice.startswith("he-IL") and segs[1].voice.startswith("en-")
    assert segs[0].pause_after_ms > segs[1].pause_after_ms


def test_hyphenation():
    assert T.join_lines(["an exam-", "ple of text"]) == "an example of text"
    assert T.join_lines(["well-", "Known"]) == "well- Known"


def test_speech_text_drops_glued_hebrew_note_numbers():
    assert T.speech_text("יוסף, שמשון ושמואל.1 הרקע") == "יוסף, שמשון ושמואל. הרקע"
    assert T.speech_text("עיון מחודש בנושא זה.6") == "עיון מחודש בנושא זה."
    assert T.speech_text("בשנת 1450. ראו ב 10-1.") == "בשנת 1450. ראו ב 10-1."


def test_speech_text_drops_reference_symbols():
    assert T.speech_text("Andreas Gal∗+, Brendan Eich∗ and Mike$") == "Andreas Gal, Brendan Eich and Mike"
    assert T.speech_text("costs $5 and C++ code") == "costs $5 and C++ code"


# ---------------------------------------------------------------- word-processor fixtures
# Built with pandoc + LibreOffice (tests/fixtures/build.sh): real footnotes, as in a
# Word export. Every body paragraph must be read, every footnote skipped.

import re
from pathlib import Path

FIX = Path(__file__).parent / "fixtures"


def _md_parts(name):
    md = (FIX / f"{name}.md").read_text(encoding="utf-8")
    md = re.sub(r"^---.*?---\s*", "", md, flags=re.S)
    notes = re.findall(r"^\[\^\d+\]: (.+)$", md, flags=re.M)
    body = [re.sub(r"\[\^\d+\]", "", p).strip() for p in md.split("\n\n")
            if p.strip() and not p.startswith(("#", "[^"))]
    return body, notes


@pytest.mark.parametrize("name", ["en_article", "he_article"])
def test_word_style_fixture(name):
    doc = analyze(str(FIX / f"{name}.pdf"))
    text = "\n".join(p.text for p in doc.paragraphs).replace("”", '"').replace("’", "'")
    body, notes = _md_parts(name)
    for par in body:
        assert par.replace("”", '"') in text, par
    for note in set(notes):
        assert note[:20] not in text, note
    assert doc.paragraphs[0].kind == "heading"
    assert len(doc.paragraphs) == len(body) + 1
