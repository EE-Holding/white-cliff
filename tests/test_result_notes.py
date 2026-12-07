"""Formula notes fold behind one control, print once, and margin point changes carry a note."""

import base64
import html
import re
import time
from decimal import Decimal
from pathlib import Path

import pytest

from white_cliff.i18n import using
from white_cliff.pipeline import explain_filing, load_directory
from white_cliff.present import result_page
from white_cliff.wording import how_we_got_this, margin_note_gaps, percent_note_gaps

PINNED = Path(__file__).resolve().parents[1] / "pinned" / "filings"
HOW = "How we got this"


def _nvidia(language: str = "en") -> str:
    current = load_directory(PINNED / "0001045810-26-000075")
    prior = load_directory(PINNED / "0001045810-26-000052")
    with using(language):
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
    slots = [slot for slot in _slots(page) if "pct-note" in slot or "pp-note" in slot]
    assert len(slots) >= 10
    for slot in slots:
        folded = re.findall(r"<details\b[^>]*>(.*?)</details>", slot, flags=re.S)
        assert len(folded) == 1
        assert '<details class="how">' in slot
        assert "<details open" not in slot and " open>" not in slot
        assert folded[0].startswith(f"<summary>{HOW}</summary>")
        outside = re.sub(r"<details\b.*?</details>", "", slot, flags=re.S)
        assert "pct-note" not in outside and "pp-note" not in outside
        for target in re.findall(r'<a class="pct" href="#([^"]+)">', outside):
            assert f'id="{target}"' in folded[0]


def test_the_control_is_native_and_keyboard_reachable_and_the_script_opens_it():
    page = _nvidia()
    css = page.split("</style>", 1)[0]
    screen = css.split("@media print", 1)[0]
    assert "details.how > summary {" in screen
    assert "min-height: 44px" in screen.split("details.how > summary {", 1)[1].split("}", 1)[0]
    assert "details.how > summary:focus-visible" in screen
    assert "section.how-all { display: none; }" in screen
    script = re.search(r"<script>(.*)</script>", page, flags=re.S)
    assert script is not None
    assert 'closest("details.how")' in script.group(1)
    assert "folded.open = true" in script.group(1)
    assert how_we_got_this("") == ""


def test_margin_point_changes_carry_a_line_date_and_formula_note():
    page = _nvidia()
    expected = {
        "Gross margin": ("0.1", "2.6"),
        "Operating margin": ("0.6", "5.4"),
        "Net margin": ("9.5", "5.5"),
    }
    for name, points in expected.items():
        slot = _margin_slot(page, name)
        shown = re.findall(r'<a class="pct" href="#(pp-[0-9a-f]+)">([^<]+) percentage points</a>', slot)
        assert [value for _id, value in shown] == list(points)
        for note_id, value in shown:
            note = re.search(rf'<p class="pp-note" id="{note_id}">(.*?)</p>', slot, flags=re.S)
            assert note is not None
            assert margin_note_gaps(note.group(1)) == set()
            text = _plain(note.group(1))
            assert text.startswith("It is calculated as the July 26, 2026 figure minus the ")
            assert f"using {name} of " in text
            links = re.findall(r'<a href="(https://www\.sec\.gov/[^"]+)"[^>]*>([^<]+)</a>', note.group(1))
            assert len(links) == 2
            assert links[0][0] != links[1][0]
            later, earlier = (_number(amount) for _href, amount in links)
            assert abs(later - earlier) == Decimal(value)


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
    notes = re.findall(r'<p class="pct-note"[^>]*>(.*?)</p>', page, flags=re.S)
    shares = [note for note in notes if "basic average share count" in note]
    assert shares
    for note in shares:
        assert "using the basic average share count of " in _plain(note)
        assert percent_note_gaps(note) == set()


def test_print_lists_each_note_once_at_the_end():
    page = _nvidia()
    print_css = page.split("</style>", 1)[0].split("@media print", 1)[1]
    assert "details.how { display: none !important; }" in print_css
    assert ".pct-note { display: block !important; }" not in print_css
    section = re.search(r'<section class="how-all">\n<h2>(.*?)</h2>\n<ul>\n(.*?)</ul>', page, flags=re.S)
    assert section is not None
    assert section.group(1) == HOW
    items = re.findall(r"<li>(.*?)</li>", section.group(2), flags=re.S)
    assert " id=" not in section.group(2)
    folded = "".join(re.findall(r'<details class="how">(.*?)</details>', page, flags=re.S))
    unique = set()
    for note_id, sentence in re.findall(r'<p class="(?:pct|pp)-note" id="([^"]+)">(.*?)</p>', folded, flags=re.S):
        shown = re.search(rf'<a class="pct" href="#{note_id}">([^<]+)</a>', page)
        assert shown is not None
        unique.add((shown.group(1), _plain(sentence)))
    printed = [_plain(item) for item in items]
    assert len(printed) == len(set(printed)) == len(unique)
    assert sorted(printed) == sorted(f"{figure}. {sentence}" for figure, sentence in unique)
    assert page.index('<section class="how-all">') < page.index('<section class="sources">')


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
    assert text.count(HOW) == 1
    assert "minus the April 26, 2026 figure" in text
