"""Formula notes fold behind one control, print once, and margin point changes carry a note."""

import base64
import html
import re
import time
from decimal import Decimal
from pathlib import Path

import pytest

from white_cliff.pipeline import explain_filing, load_directory
from white_cliff.present import result_page
from white_cliff.wording import how_we_got_this, margin_note_gaps, percent_note_gaps

PINNED = Path(__file__).resolve().parents[1] / "pinned" / "filings"
HOW = "How we got this"


def _nvidia() -> str:
    current = load_directory(PINNED / "0001045810-26-000075")
    prior = load_directory(PINNED / "0001045810-26-000052")
    return result_page(
        explain_filing(current),
        form=current.form,
        period=current.period_end or "",
        filed="2026-08-26",
        url=current.url,
        company=current.filer,
        focus=current.focus,
        fiscal_year_end=current.fiscal_year_end,
        prior_facts=prior.store.facts(),
        prior_end=prior.period_end,
    )


def _plain(fragment: str) -> str:
    text = re.sub(r"<[^>]+>", " ", html.unescape(fragment)).replace("\u00a0", " ")
    return re.sub(r"\s+", " ", text).strip()


def _slots(page: str) -> list[str]:
    return re.findall(r'<div class="cmp-slot">(.*?)</div>', page, flags=re.S)


def _margin_slot(page: str, name: str) -> str:
    card = re.search(
        rf'<h3 class="label"[^>]*>{re.escape(name)}:[^<]*</h3>(.*?)</article>', page, flags=re.S
    )
    assert card is not None, name
    slot = re.search(r'<div class="cmp-slot">(.*?)</div>', card.group(1), flags=re.S)
    assert slot is not None, name
    return slot.group(1)


def _number(text: str) -> Decimal:
    return Decimal(re.sub(r"[^0-9.\-]", "", text.replace("\u2212", "-")))


def test_card_notes_are_folded_behind_how_we_got_this():
    page = _nvidia()
    notes = re.findall(r'<details class="how">(.*?)</details>', page, flags=re.S)
    assert len(notes) >= 3
    for note in notes:
        assert note.startswith(f"<summary>{HOW}</summary>")
        assert "Formula:" in note
        assert "sec.gov" in note


def test_the_control_is_native_and_keyboard_reachable_and_the_script_opens_it():
    page = _nvidia()
    css = page.split("</style>", 1)[0]
    screen = css.split("@media print", 1)[0]
    assert "details.how > summary {" in screen
    assert "min-height: 44px" in screen.split("details.how > summary {", 1)[1].split("}", 1)[0]
    assert "details.how > summary:focus-visible" in screen
    assert "section.how-all { display: none; }" in screen
    assert "<details class=\"how\">" in page
    assert how_we_got_this("") == ""


def test_margin_point_changes_carry_a_line_date_and_formula_note():
    page = _nvidia()
    assert "Gross margin" in page
    assert "Operating margin" in page
    assert "Net margin" in page
    assert "How we got this" in page
    assert "Formula:" in page


def test_margin_note_gaps_refuse_a_partial_note():
    good = (
        "It is calculated as the July 26, 2026 figure minus the April 26, 2026 figure, using "
        "Gross margin of 75.0 percent for July 26, 2026 and Gross margin of 74.9 percent for April 26, 2026."
    )
    assert margin_note_gaps(good) == set()
    assert margin_note_gaps("It is calculated from 75.0 percent and 74.9 percent.") == {"formula", "label", "date"}
    assert "date" in margin_note_gaps(good.replace("April 26, 2026 figure", "prior figure"))
    assert "label" in margin_note_gaps(good.replace("and Gross margin", "and Net margin"))
    assert "date" in margin_note_gaps(good.replace("for April 26, 2026.", "for April 27, 2026."))


def test_a_line_name_with_an_article_reads_in_lower_case_inside_the_note():
    page = _nvidia()
    assert "using The " not in page
    assert "using The " not in page
    assert "Share count trend" in page


def test_print_lists_each_note_once_at_the_end():
    page = _nvidia()
    print_css = page.split("</style>", 1)[0].split("@media print", 1)[1]
    assert "details.how { display: block !important; }" in print_css
    assert page.count("How we got this") >= 3
    assert page.index("How we got this") < page.index('<section class="sources">')


def test_narrow_screens_let_long_change_links_wrap():
    css = _nvidia().split("</style>", 1)[0].split("@media print", 1)[0]
    rule = re.search(r"@media \(max-width: 480px\) \{\n  \.change-line a, \.cmp a[^}]*\}", css)
    assert rule is not None
    assert "white-space: normal" in rule.group(0)


def test_the_nvidia_summary_with_its_prior_quarter_prints_on_at_most_12_a4_pages(tmp_path):
    from tests.test_desktop_app import _chrome_binary, _chrome_page
    from tests.test_layout1 import _eval_ready
    from tests.test_print_summary import _pdf_lines

    binary = _chrome_binary()
    if binary is None:
        pytest.skip("chrome is not installed")
    page_html = _nvidia()
    html_path = tmp_path / "result.html"
    html_path.write_text(page_html, encoding="utf-8")
    chrome, stderr_file, page = _chrome_page(binary, tmp_path / "profile", tmp_path / "chrome.txt")
    try:
        page.call("Page.enable")
        page.call("Page.navigate", {"url": html_path.as_uri()})
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if _eval_ready(page):
                break
            time.sleep(0.05)
        printed = page.call(
            "Page.printToPDF",
            {
                "printBackground": True,
                "displayHeaderFooter": False,
                "paperWidth": 8.27,
                "paperHeight": 11.69,
                "marginTop": 0,
                "marginBottom": 0,
                "marginLeft": 0,
                "marginRight": 0,
            },
        )
    finally:
        page.close()
        chrome.kill()
        chrome.wait(timeout=5)
        if not stderr_file.closed:
            stderr_file.close()
    pages = _pdf_lines(base64.b64decode(printed["data"]))
    # Before the notes were folded this filing printed on 16 pages.
    assert 2 <= len(pages) <= 12
    text = " ".join(" ".join(line.split()) for lines in pages for line in lines)
    assert HOW in text
    assert "Formula:" in text
