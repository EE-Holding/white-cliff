"""A local print summary. The operating system prints it. Nothing is uploaded."""

import html
import importlib.util
import re
import shutil
import subprocess
import zlib
from html.parser import HTMLParser
from pathlib import Path

import pytest

from white_cliff.disclaimer import DISCLAIMER
from white_cliff.i18n import using
from white_cliff.lexicon import STRINGS
from white_cliff.pipeline import explain_filing, load_directory
from white_cliff.present import first_run_page, result_page
from white_cliff.wording import FRAME

PINNED = Path(__file__).resolve().parents[1] / "pinned" / "filings"
GERMAN = STRINGS["§1.DISCLAIMER"][1]
# Headless print-to-PDF text was checked with Google Chrome 157.0.8103.50.
# A different major version can change the font maps these tests decode.
PRINT_CHROME_MAJOR = "157"
PRINT_LABEL = "Print summary"
PRINT_LABEL_DE = "Zusammenfassung drucken"
SOURCES = "Sources on sec.gov"
SOURCES_DE = "Quellen auf sec.gov"
LIMIT = STRINGS["Q.limit"][0]
LIMIT_DE = STRINGS["Q.limit"][1]
_SEC = re.compile(r"https://www\.sec\.gov/\S+")


def _page():
    filing = load_directory(PINNED / "0000320193-26-000026")
    explained = explain_filing(filing)
    return filing, result_page(
        explained,
        form=filing.form,
        period=filing.period_end or "",
        filed="2026-11-01",
        url=filing.url,
        company=filing.filer,
        focus=filing.focus,
        fiscal_year_end=filing.fiscal_year_end,
    )


_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "wbr"}


class _Printed(HTMLParser):
    """Text left after the print rules hide chrome, identity fields, and repeated limits."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.values: list[str] = []
        self._stack: list[tuple[str, set[str], bool]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        ad = {key: value or "" for key, value in attrs}
        classes = set(ad.get("class", "").split())
        parent_hidden = self._stack[-1][2] if self._stack else False
        hidden = parent_hidden or tag in {"head", "style", "script", "form", "input"}
        if classes & {"top", "next", "lang", "print-row", "change", "how"}:
            hidden = True
        if tag == "p" and ad.get("data-template") == "LIMIT" and "limit-once" not in classes:
            hidden = True
        if tag == "p" and "disclaimer" in classes and self._stack and self._stack[-1][0] == "body":
            hidden = True
        if not hidden and tag == "input":
            self.values.append(ad.get("value", ""))
        self._stack.append((tag, classes, hidden))
        if tag in _VOID:
            self._stack.pop()

    def handle_endtag(self, tag: str) -> None:
        if self._stack:
            self._stack.pop()

    def handle_data(self, data: str) -> None:
        if self._stack and self._stack[-1][2]:
            return
        self.parts.append(data)

    def text(self) -> str:
        return re.sub(r"\s+", " ", "".join(self.parts)).strip()


def _printed(page: str) -> _Printed:
    parser = _Printed()
    parser.feed(page)
    return parser


def _print_css(page: str) -> str:
    style = re.search(r"<style>(.*)</style>", page, re.S)
    assert style is not None
    css = style.group(1)
    start = css.find("@media print")
    assert start >= 0
    return css[start:]


def test_print_css_and_the_print_button_call_the_local_dialog():
    _filing, page = _page()
    css = _print_css(page)
    assert "thead.print-head" in css
    assert "table-header-group" in css
    assert "animation: none" in css
    assert '<button type="button" class="print" onclick="window.print()">' in page
    assert f">{PRINT_LABEL}</button>" in page
    button = re.search(r"<button type=\"button\" class=\"print\"[^>]*>", page)
    assert button is not None
    assert "fetch" not in button.group(0)
    script = re.search(r"<script>(.*)</script>", page, re.S)
    assert script is not None
    body = script.group(1)
    assert 'fetch("/stay?tab="' in body
    assert body.index("if (printing) return;") < body.index('fetch("/stay?tab="')
    assert "button.print { min-height: 64px;" in page


def test_the_percent_note_is_folded_on_the_screen_and_printed_once():
    filing, page = _page()
    css = _print_css(page)
    assert "details.how { display: none !important; }" in css
    assert "section.how-all { display: block;" in css
    assert ".pct-note { display: none" not in page
    face = re.search(r'<div class="cmp-slot">(.*?)</div>', page, flags=re.S)
    assert face is not None
    note = re.search(r'<p class="pct-note"[^>]*>(.*?)</p>', face.group(1), flags=re.S)
    assert note is not None
    plain = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html.unescape(note.group(1)))).strip()
    assert plain.startswith("It is calculated as the change from ")
    assert ", divided by the " in plain
    assert " figure, using " in plain
    links = re.findall(r'href="(https://www\.sec\.gov/[^"]+)"', note.group(1))
    assert len(links) == 2
    assert len(set(html.unescape(item) for item in links)) == 2
    printed = _printed(page).text()
    assert "It is calculated as the change from " in printed
    assert "divided by the " in printed
    from tests.test_full_index import _harness

    harness = _harness()
    assert harness.percent_mismatches(page) == []
    from white_cliff.i18n import using

    with using("de"):
        page_de = result_page(
            explain_filing(filing),
            form=filing.form,
            period=filing.period_end or "",
            filed="2026-11-01",
            url=filing.url,
            company=filing.filer,
            focus=filing.focus,
            fiscal_year_end=filing.fiscal_year_end,
        )
    face_de = re.search(r'<div class="cmp-slot">(.*?)</div>', page_de, flags=re.S)
    assert face_de is not None
    note_de = re.search(r'<p class="pct-note"[^>]*>(.*?)</p>', face_de.group(1), flags=re.S)
    assert note_de is not None
    plain_de = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html.unescape(note_de.group(1)))).strip()
    assert plain_de.startswith("It is calculated as the change from ")
    assert ", divided by the " in plain_de
    assert " figure, using " in plain_de
    links_de = re.findall(r'href="(https://www\.sec\.gov/[^"]+)"', note_de.group(1))
    assert len(links_de) == 2
    assert len(set(html.unescape(item) for item in links_de)) == 2
    assert "It is calculated as the change from " in _printed(page_de).text()
    assert harness.percent_mismatches(page_de) == []


def test_the_disclaimer_is_the_first_printed_text_above_any_number():
    _filing, page = _page()
    printed = _printed(page).text()
    assert printed.startswith(DISCLAIMER)
    assert printed.index(DISCLAIMER) < re.search(r"\d", printed).start()
    header = re.search(r'<thead class="print-head">(.*?)</thead>', page, re.S)
    assert header is not None
    assert header.group(1).index(DISCLAIMER) < re.search(r"\d", header.group(1)).start() if re.search(r"\d", header.group(1)) else True
    assert header.group(1).strip().startswith("<tr><td>") or "<p class=\"disclaimer\">" in header.group(1)


def test_german_disclaimer_is_the_next_printed_line():
    filing = load_directory(PINNED / "0000320193-26-000026")
    explained = explain_filing(filing)
    with using("de"):
        page = result_page(
            explained,
            form=filing.form,
            period=filing.period_end or "",
            filed="2026-11-01",
            url=filing.url,
            company=filing.filer,
            focus=filing.focus,
            fiscal_year_end=filing.fiscal_year_end,
        )
    assert f">{PRINT_LABEL_DE}</button>" in page
    assert PRINT_LABEL not in page
    printed = _printed(page).text()
    assert printed.startswith(DISCLAIMER)
    rest = printed[len(DISCLAIMER) :].strip()
    assert rest.startswith(GERMAN)
    header = re.search(r'<thead class="print-head">(.*?)</thead>', page, re.S).group(1)
    between = header[header.index(DISCLAIMER) + len(DISCLAIMER) : header.index(GERMAN)]
    assert re.sub(r"<[^>]+>", "", between).strip() == ""
    assert "<hr" not in between.lower()
    screen = page.split("@media print", 1)[0]
    gap = screen.split(".disclaimer + .disclaimer {", 1)[1].split("}", 1)[0]
    assert "padding-top: 0" in gap
    assert "margin-top: 0" in gap
    assert "border" not in gap
    printed = page.split("@media print", 1)[1]
    follow = printed.split(".disclaimer + .disclaimer {", 1)[1].split("}", 1)[0]
    assert "margin-top: 0" in follow
    assert "padding-top: 0" in follow
    assert "border" not in follow


def test_sec_urls_are_visible_text_for_the_filing_and_each_fact():
    filing, page = _page()
    sources = re.search(r'<section class="sources">(.*?)</section>', page, re.S)
    assert sources is not None
    block = sources.group(1)
    assert f"<h2>{SOURCES}</h2>" in block
    visible = html.unescape(re.sub(r"<[^>]+>", " ", block.replace("<wbr>", "")))
    assert filing.url in visible
    hrefs = [
        html.unescape(item)
        for item in re.findall(r'href="(https://www\.sec\.gov/[^"]*)"', page)
    ]
    assert hrefs
    for url in hrefs:
        assert url in visible
    words = _SEC.sub(" ", visible)
    assert re.sub(r"\s+", " ", words).strip() == SOURCES
    with using("de"):
        _filing, german_page = _page()
    german_sources = re.search(r'<section class="sources">(.*?)</section>', german_page, re.S).group(1)
    assert f"<h2>{SOURCES_DE}</h2>" in german_sources
    assert SOURCES not in german_sources


def test_checks_print_the_framing_line_and_the_limit_once():
    filing = load_directory(PINNED / "0001045810-26-000075")
    explained = explain_filing(filing)
    page = result_page(
        explained,
        form=filing.form,
        period=filing.period_end or "",
        filed="2026-08-26",
        url=filing.url,
        company=filing.filer,
        focus=filing.focus,
        fiscal_year_end=filing.fiscal_year_end,
    )
    printed = _printed(page).text()
    assert printed.count(FRAME) == 1
    assert printed.count(LIMIT) == 1
    assert html.unescape(page).count(LIMIT) > 1
    with using("de"):
        german = result_page(
            explained,
            form=filing.form,
            period=filing.period_end or "",
            filed="2026-11-01",
            url=filing.url,
            company=filing.filer,
        )
    german_printed = _printed(german).text()
    assert german_printed.count(STRINGS["F.checks"][1]) == 1
    assert german_printed.count(LIMIT_DE) == 1


def test_the_printed_summary_has_no_personal_data_and_no_new_words():
    filing, page = _page()
    css = _print_css(page)
    assert "input { display: none !important; }" in css
    assert ".next" in css
    assert "form" in css
    printed = _printed(page)
    text = printed.text()
    assert "IDENTITYMARKER" not in text
    assert "@" not in text
    assert "Change my name and email" not in text
    identity = first_run_page(
        name="IDENTITYMARKER",
        email="person" + "@" + "example.com",
        token="t",
    )
    hidden = _printed(identity)
    assert "IDENTITYMARKER" in identity
    assert "IDENTITYMARKER" not in hidden.text()
    assert "IDENTITYMARKER" not in " ".join(hidden.values)
    assert "example.com" not in " ".join(hidden.values)
    sources = re.search(r'<section class="sources">(.*?)</section>', page, re.S).group(1)
    visible = html.unescape(re.sub(r"<[^>]+>", " ", sources.replace("<wbr>", "")))
    assert re.sub(r"\s+", " ", _SEC.sub(" ", visible)).strip() == SOURCES
    figures = re.findall(r'<a class="figure" href="[^"]*"[^>]*>(.*?)</a>', page)
    assert figures
    for figure in figures:
        assert html.unescape(figure) in text


def test_multi_page_print_repeats_both_disclaimers_before_the_numbers(tmp_path):
    chrome = _print_chrome()
    filing = load_directory(PINNED / "0000320193-26-000026")
    explained = explain_filing(filing)
    with using("de"):
        page = result_page(
            explained,
            form=filing.form,
            period=filing.period_end or "",
            filed="2026-11-01",
            url=filing.url,
            company=filing.filer,
            focus=filing.focus,
            fiscal_year_end=filing.fiscal_year_end,
        )
    html_path = tmp_path / "summary.html"
    pdf_path = tmp_path / "summary.pdf"
    html_path.write_text(page, encoding="utf-8")
    subprocess.run(
        [
            "timeout",
            "40",
            chrome,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--no-pdf-header-footer",
            f"--print-to-pdf={pdf_path}",
            html_path.as_uri(),
        ],
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    assert pdf_path.is_file()
    pages = _pdf_lines(pdf_path.read_bytes())
    assert len(pages) >= 2
    saw_number = False
    for lines in pages:
        flat = " ".join(" ".join(lines).split())
        assert flat.startswith(DISCLAIMER), flat[:300]
        rest = flat[len(DISCLAIMER) :].lstrip()
        assert rest.startswith(GERMAN), rest[:300]
        digit = re.search(r"\d", flat)
        if digit is not None:
            assert flat.index(GERMAN) < digit.start()
            saw_number = True
    assert saw_number


def _pdf_pages(data: bytes) -> list[str]:
    import zlib

    parts: list[bytes] = []
    for match in re.finditer(rb"stream\r?\n", data):
        start = match.end()
        end = data.find(b"endstream", start)
        raw = data[start:end].strip(b"\r\n")
        try:
            parts.append(zlib.decompress(raw))
        except zlib.error:
            parts.append(raw)
    blob = b"\n".join(parts)
    cmap: dict[int, int] = {}
    for match in re.finditer(rb"beginbfrange\n(.*?)endbfrange", blob, re.S):
        for row in re.finditer(
            rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>",
            match.group(1),
        ):
            left, right, dest = (int(row.group(index), 16) for index in (1, 2, 3))
            for offset, src in enumerate(range(left, right + 1)):
                cmap[src] = dest + offset
    for match in re.finditer(rb"beginbfchar\n(.*?)endbfchar", blob, re.S):
        for row in re.finditer(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", match.group(1)):
            cmap[int(row.group(1), 16)] = int(row.group(2), 16)

    def decode(hex_text: str) -> str:
        raw = bytes.fromhex(hex_text)
        chars = []
        for index in range(0, len(raw), 2):
            code = int.from_bytes(raw[index : index + 2], "big")
            chars.append(chr(cmap.get(code, 0xFFFD)))
        return "".join(chars)

    pages = []
    for chunk in blob.split(b"792 cm")[1:]:
        texts = [
            decode(item.group(1).decode())
            for item in re.finditer(rb"<([0-9A-Fa-f]+)>\s*Tj", chunk)
        ]
        pages.append("".join(texts))
    return pages


def _driver():
    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location("smoke_mac", root / "scripts" / "smoke_mac.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_print_strings_use_print_ids():
    assert STRINGS["PRINT.button"] == (PRINT_LABEL, PRINT_LABEL_DE)
    assert STRINGS["PRINT.sources"] == (SOURCES, SOURCES_DE)
    _filing, page = _page()
    assert f">{PRINT_LABEL}</button>" in page
    assert f"<h2>{SOURCES}</h2>" in page
    with using("de"):
        _filing, german = _page()
    assert f">{PRINT_LABEL_DE}</button>" in german
    assert f"<h2>{SOURCES_DE}</h2>" in german
    assert PRINT_LABEL not in german
    assert SOURCES not in german


def test_readable_pdf_text_fails_when_a_page_lacks_the_disclaimer(monkeypatch):
    driver = _driver()
    carried = "This tool explains the numbers " + ("in the filing " * 8)
    missing = "Revenue was one hundred million dollars in the quarter ended July."

    class Header:
        def call(self, *_args, **_kwargs):
            raise AssertionError("the repeating header was used")

    monkeypatch.setattr(driver, "_pdf_page_texts", lambda _data: [carried, missing])
    monkeypatch.setattr(driver, "_eval", lambda _tab, _expression: "en")
    with pytest.raises(driver.PageError, match="does not carry the disclaimer"):
        driver._require_disclaimer_on_every_page(Header(), b"%PDF")

    urls = "https://www.sec.gov/Archives/edgar/data/0000320193/ " * 6
    monkeypatch.setattr(driver, "_pdf_page_texts", lambda _data: [carried, urls])
    with pytest.raises(driver.PageError, match="does not carry the disclaimer"):
        driver._require_disclaimer_on_every_page(Header(), b"%PDF")

    junk = "Qwxz " * 40
    monkeypatch.setattr(driver, "_pdf_page_texts", lambda _data: [junk, junk])
    monkeypatch.setattr(
        driver,
        "_eval",
        lambda _tab, _expression: {
            "text": DISCLAIMER,
            "display": "table-header-group",
        },
    )
    driver._require_disclaimer_on_every_page(object(), b"/Type /Page /Type /Page")

    monkeypatch.setattr(
        driver,
        "_eval",
        lambda _tab, _expression: {
            "text": "This tool explains the numbers",
            "display": "table-header-group",
        },
    )
    with pytest.raises(driver.PageError, match="does not carry the disclaimer"):
        driver._require_disclaimer_on_every_page(object(), b"/Type /Page /Type /Page")

    monkeypatch.setattr(driver, "_pdf_page_texts", lambda _data: ["", "??"])
    monkeypatch.setattr(
        driver,
        "_eval",
        lambda _tab, _expression: {
            "text": DISCLAIMER,
            "display": "table-header-group",
        },
    )
    driver._require_disclaimer_on_every_page(object(), b"/Type /Page /Type /Page")


def _stream(dictionary: str, text: bytes) -> bytes:
    raw = zlib.compress(text)
    return f"<< {dictionary} /Length {len(raw)} >>\nstream\n".encode() + raw + b"\nendstream"


def _pdf(parts: list[bytes]) -> bytes:
    chunks = [b"%PDF-1.4\n"]
    for index, part in enumerate(parts, start=1):
        chunks.append(f"{index} 0 obj\n".encode() + part + b"\nendobj\n")
    return b"".join(chunks)


def _glyph_header() -> tuple[bytes, bytes]:
    phrase = DISCLAIMER
    rows = [f"<{index + 1:04x}> <{ord(char):04x}>" for index, char in enumerate(phrase)]
    cmap = (
        "begincmap\r\n"
        f"{len(rows)} beginbfchar\r\n"
        + "\r\n".join(rows)
        + "\r\nendbfchar\r\nendcmap\r\n"
    ).encode()
    shown = "\n".join(f"<{index + 1:04x}> Tj" for index in range(len(phrase)))
    return cmap, f"0 792 cm\n{shown}\n".encode()


def test_a_painted_form_is_part_of_its_page_only():
    """A repeated header is a form drawn on a page. A form is not a page by itself."""
    driver = _driver()
    cmap, header = _glyph_header()
    body = b"(Revenue was one hundred million dollars in the quarter ended July.) Tj\n"
    decoy = b"0 792 cm\n(Revenue was one hundred million dollars in the quarter ended July.) Tj\n"
    pdf = _pdf(
        [
            _stream("/Type /XObject /Subtype /Form", cmap),
            _stream("/Type /XObject /Subtype /Form", header),
            _stream("/Type /XObject /Subtype /Form", body),
            _stream("/Type /XObject /Subtype /Form", decoy),
            _stream("", b"0 792 cm\n/H Do\n/B Do\n"),
            _stream("", b"0 792 cm\n/B Do\n"),
            b"<< /Type /Page /Resources << /XObject << /H 2 0 R /B 3 0 R >> >> /Contents 5 0 R >>",
            b"<< /Type /Page /Resources << /XObject << /H 2 0 R /B 3 0 R >> >> /Contents 6 0 R >>",
        ]
    )
    texts = driver._pdf_page_texts(pdf)
    assert len(texts) == 2
    assert "This tool explains the numbers" in " ".join(texts[0].split())
    assert "Revenue was one hundred million" in " ".join(texts[0].split())
    assert "This tool explains the numbers" not in " ".join(texts[1].split())
    assert driver._read_disclaimer_pages(texts).startswith("a printed page does not carry the disclaimer")
    both = _pdf(
        [
            _stream("/Type /XObject /Subtype /Form", cmap),
            _stream("/Type /XObject /Subtype /Form", header),
            _stream("/Type /XObject /Subtype /Form", body),
            _stream("/Type /XObject /Subtype /Form", decoy),
            _stream("", b"0 792 cm\n/H Do\n/B Do\n"),
            _stream("", b"0 792 cm\n/H Do\n/B Do\n"),
            b"<< /Type /Page /Resources << /XObject << /H 2 0 R /B 3 0 R >> >> /Contents 5 0 R >>",
            b"<< /Type /Page /Resources << /XObject << /H 2 0 R /B 3 0 R >> >> /Contents 6 0 R >>",
        ]
    )
    assert driver._read_disclaimer_pages(driver._pdf_page_texts(both)) == ""


def test_a_header_drawn_from_the_page_tree_is_part_of_that_page_only():
    driver = _driver()
    cmap, header = _glyph_header()
    body = b"(Revenue was one hundred million dollars in the quarter ended July.) Tj\n"
    pdf = _pdf(
        [
            _stream("/Type /XObject /Subtype /Form", cmap),
            _stream("/Type /XObject /Subtype /Form", header),
            _stream("", b"0 792 cm\n/H Do\n" + body),
            b"<< /Type /Pages /Resources << /XObject << /H 2 0 R >> >> /Kids [5 0 R 7 0 R] /Count 2 >>",
            b"<< /Type /Page /Parent 4 0 R /Contents 3 0 R >>",
            _stream("", b"0 792 cm\n" + body),
            b"<< /Type /Page /Parent 4 0 R /Contents 6 0 R >>",
        ]
    )
    texts = driver._pdf_page_texts(pdf)
    assert len(texts) == 2
    assert "This tool explains the numbers" in " ".join(texts[0].split())
    assert "Revenue was one hundred million" in " ".join(texts[0].split())
    assert "This tool explains the numbers" not in " ".join(texts[1].split())


def test_a_mixed_pdf_does_not_skip_an_unreadable_page(monkeypatch):
    driver = _driver()
    carried = DISCLAIMER + " Revenue was one hundred million dollars in the quarter ended July."
    junk = "Qwxz " * 40

    class Header:
        def call(self, *_args, **_kwargs):
            raise AssertionError("the repeating header was used")

    monkeypatch.setattr(driver, "_pdf_page_texts", lambda _data: [carried, carried, junk])
    monkeypatch.setattr(driver, "_eval", lambda _tab, _expression: "en")
    with pytest.raises(driver.PageError, match="could not be read"):
        driver._require_disclaimer_on_every_page(Header(), b"%PDF")
    assert driver._read_disclaimer_pages([junk, junk]) == "unreadable"
    assert driver._read_disclaimer_pages([carried, carried]) == ""


def test_the_smoke_requires_the_full_disclaimer_lines():
    driver = _driver()
    opening = "This tool explains the numbers " + ("in the filing " * 8)
    assert driver._read_disclaimer_pages([opening, opening]).startswith(
        "a printed page does not carry the disclaimer"
    )
    carried = DISCLAIMER + " Revenue was one hundred million dollars in the quarter ended July."
    assert driver._read_disclaimer_pages([carried, carried]) == ""
    english_only = carried
    assert driver._read_disclaimer_pages([english_only, english_only], german=True).startswith(
        "a printed page does not carry the disclaimer"
    )
    both = DISCLAIMER + " " + GERMAN + " Revenue was one hundred million dollars in the quarter ended July."
    assert driver._read_disclaimer_pages([both, both], german=True) == ""


def test_a_blank_glyph_before_a_line_break_does_not_hide_the_disclaimer():
    driver = _driver()
    cmap = b"begincmap\n1 beginbfchar\n<0002> <0041>\nendbfchar\nendcmap\n"
    content = (
        b"BT\n/F1 12 Tf\n1 0 0 -1 10 10 Tm\n<0001> Tj\n1 0 0 -1 10 40 Tm\n("
        + DISCLAIMER.encode()
        + b") Tj\nET\n"
    )
    pdf = _pdf(
        [
            _stream("", cmap),
            b"<< /Type /Font /Subtype /Type0 /BaseFont /A /ToUnicode 1 0 R >>",
            _stream("", content),
            b"<< /Type /Page /Resources << /Font << /F1 2 0 R >> >> /Contents 3 0 R >>",
        ]
    )
    texts = driver._pdf_page_texts(pdf)
    assert texts
    assert DISCLAIMER in " ".join(texts[0].split())


def test_the_smoke_compares_the_disclaimer_byte_for_byte():
    """Whitespace may differ. A changed letter or a dropped comma is a different line."""
    driver = _driver()
    tail = " Revenue was one hundred million dollars in the quarter ended July."
    spaced = DISCLAIMER.replace(" ", "\n") + tail
    assert driver._read_disclaimer_pages([spaced, spaced]) == ""
    lowered = DISCLAIMER.replace("This", "this") + tail
    assert driver._read_disclaimer_pages([lowered, lowered]).startswith(
        "a printed page does not carry the disclaimer"
    )
    bare = DISCLAIMER.replace(",", "") + tail
    assert driver._read_disclaimer_pages([bare, bare]).startswith(
        "a printed page does not carry the disclaimer"
    )
    german = DISCLAIMER + " " + GERMAN.replace("Dieses", "dieses") + tail
    assert driver._read_disclaimer_pages([german, german], german=True).startswith(
        "a printed page does not carry the disclaimer"
    )
    both = DISCLAIMER.replace(" ", "  ") + "\n" + GERMAN + tail
    assert driver._read_disclaimer_pages([both, both], german=True) == ""


def test_print_tests_name_the_chrome_they_need():
    root = Path(__file__).resolve().parents[1]
    readme = (root / "README.md").read_text(encoding="utf-8")
    assert f"Google Chrome {PRINT_CHROME_MAJOR}" in readme
    assert _chrome_major("Google Chrome 157.0.8103.50") == PRINT_CHROME_MAJOR
    assert _chrome_major("Google Chrome 120.0.6099.109") != PRINT_CHROME_MAJOR
    workflow = (root / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    version = "157.0.8103.50"
    assert version in workflow
    assert workflow.index(version) < workflow.index("python -m pytest")
    assert "google-chrome" in workflow


def _chrome_major(version: str) -> str:
    match = re.search(r"(\d+)\.", version)
    return match.group(1) if match else ""


def _print_chrome() -> str:
    chrome = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")
    if chrome is None:
        pytest.skip("chrome is not installed")
    version = subprocess.run([chrome, "--version"], check=False, capture_output=True, text=True)
    text = (version.stdout or version.stderr).strip()
    if _chrome_major(text) != PRINT_CHROME_MAJOR:
        pytest.fail(f"print tests need Google Chrome {PRINT_CHROME_MAJOR}; found {text or chrome}")
    return chrome


def _chrome_pdf(page: str, tmp_path: Path) -> bytes:
    chrome = _print_chrome()
    html_path = tmp_path / "summary.html"
    pdf_path = tmp_path / "summary.pdf"
    html_path.write_text(page, encoding="utf-8")
    subprocess.run(
        [
            "timeout",
            "40",
            chrome,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--no-pdf-header-footer",
            f"--print-to-pdf={pdf_path}",
            html_path.as_uri(),
        ],
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    assert pdf_path.is_file() and pdf_path.stat().st_size > 1000
    return pdf_path.read_bytes()


def _folded(text: str) -> str:
    for src, dst in (("ﬁ", "fi"), ("ﬂ", "fl"), ("ﬀ", "ff"), ("ﬃ", "ffi"), ("ﬄ", "ffl")):
        text = text.replace(src, dst)
    return "".join(char.casefold() for char in text if char.isalnum())


def test_a_sec_url_is_not_split_across_printed_pages():
    """A source URL stays on one page. A line may break only beside a delimiter."""
    _filing, page = _page()
    css = _print_css(page)
    rule = re.search(r"\.sources li \{[^}]*\}", css)
    assert rule is not None
    assert "break-inside: avoid" in rule.group(0)
    assert "page-break-inside: avoid" in rule.group(0)
    block = re.search(r'<section class="sources">(.*?)</section>', page, re.S)
    assert block is not None
    items = re.findall(r"<li>(.*?)</li>", block.group(1), re.S)
    assert items
    for item in items:
        parts = item.split("<wbr>")
        assert all("<" not in part for part in parts)
        assert all(
            html.unescape(left)[-1] in "/?&=._#:-" or html.unescape(right)[:1] in "/?&=._#:-"
            for left, right in zip(parts, parts[1:])
        )
        url = html.unescape("".join(parts)).strip()
        assert url.startswith("https://www.sec.gov/")
        assert " " not in url
        assert "\n" not in url


def test_the_printed_disclaimer_is_at_least_body_text(tmp_path):
    _filing, page = _page()
    driver = _driver()
    streams = driver._pdf_page_streams(_chrome_pdf(page, tmp_path))
    assert streams
    size = None
    disclaimer = None
    weights: dict[float, int] = {}
    shown = re.compile(
        rb"/F\d+\s+([\d.]+)\s+Tf|(<[0-9A-Fa-f]+>\s*Tj|\((?:\\.|[^\\)])*\)\s*Tj|\[(?:[^\]]*)\]\s*TJ)"
    )
    for match in shown.finditer(streams[0]):
        if match.group(1):
            size = float(match.group(1))
            continue
        if size is None:
            continue
        token = match.group(2)
        if token.startswith(b"<"):
            letters = len(token[1:token.rfind(b">")]) // 4
        elif token.startswith(b"("):
            letters = token.rfind(b")") - 1
        else:
            letters = len(re.findall(rb"<[0-9A-Fa-f]+>|\((?:\\.|[^\\)])*\)", token))
        if disclaimer is None:
            disclaimer = size
        weights[size] = weights.get(size, 0) + max(letters, 1)
    assert disclaimer is not None and weights
    body = max(weights, key=weights.get)
    assert disclaimer >= body


def test_a_printed_page_does_not_start_with_an_orphaned_explain(tmp_path):
    _filing, page = _page()
    driver = _driver()
    disclaimer = _folded(DISCLAIMER)
    texts = driver._pdf_page_texts(_chrome_pdf(page, tmp_path))
    assert len(texts) >= 2
    for text in texts:
        folded = _folded(text)
        rest = folded[len(disclaimer) :] if folded.startswith(disclaimer) else folded
        assert not rest.startswith("explain")


def test_a_card_is_not_split_across_printed_pages():
    _filing, page = _page()
    css = _print_css(page)
    rule = re.search(r"article\.card \{[^}]*\}", css)
    assert rule is not None
    assert "break-inside: avoid" in rule.group(0)
    assert "page-break-inside: avoid" in rule.group(0)
    tbody = re.search(r"<tbody>(.*)</tbody>", page, re.S)
    assert tbody is not None
    rows = re.findall(r"<tr\b[^>]*>.*?</tr>", tbody.group(1), re.S)
    card_rows = [row for row in rows if "<article" in row]
    assert card_rows
    assert all(row.count("<article") == 1 for row in card_rows)
    assert len(card_rows) == tbody.group(1).count("<article")
    assert "table.print-sheet > tbody > tr { break-inside: avoid; page-break-inside: avoid; }" in css


def test_print_css_hides_a_collapsed_explain():
    _filing, page = _page()
    css = _print_css(page)
    rule = re.search(r"\.detail:not\(\.open\)\s*\{[^}]*\}", css)
    assert rule is not None
    assert "display: none" in rule.group(0)


def _rect_heights(data: bytes) -> set[int]:
    heights: set[int] = set()
    for match in re.finditer(rb"stream\r?\n", data):
        start = match.end()
        end = data.find(b"endstream", start)
        raw = data[start:end].strip(b"\r\n")
        try:
            blob = zlib.decompress(raw)
        except zlib.error:
            blob = raw
        for row in re.finditer(rb"([\d.]+) ([\d.]+) ([\d.]+) ([\d.]+) re", blob):
            width, height = float(row.group(3)), float(row.group(4))
            if width > 400 and 100 < height < 4000:
                heights.add(round(height))
    return heights


def test_a_collapsed_explain_adds_no_print_box(tmp_path):
    """A closed Explain is not a tall invisible box on the printed page."""
    chrome = _print_chrome()
    _filing, page = _page()
    style = re.search(r"<style>(.*)</style>", page, re.S).group(1)
    filler = "<p>" + ("Closed explanation. " * 40) + "</p>" * 30
    card = (
        '<article class="card"><h3 class="label">Revenue</h3>'
        '<p class="big"><a class="figure" href="https://www.sec.gov/">$1 million</a></p>'
        '<button type="button" class="explain">Explain</button>'
        '<div class="detail" aria-hidden="true"><div class="detail-inner">FILL</div></div>'
        "</article>"
    )

    def paint(name: str, body: str) -> bytes:
        html_path = tmp_path / f"{name}.html"
        pdf_path = tmp_path / f"{name}.pdf"
        html_path.write_text(
            f'<!DOCTYPE html><html><head><style>{style}</style></head><body class="result">{body}</body></html>',
            encoding="utf-8",
        )
        subprocess.run(
            [
                "timeout",
                "40",
                chrome,
                "--headless=new",
                "--disable-gpu",
                "--no-sandbox",
                "--no-pdf-header-footer",
                f"--print-to-pdf={pdf_path}",
                html_path.as_uri(),
            ],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        assert pdf_path.is_file() and pdf_path.stat().st_size > 1000
        return pdf_path.read_bytes()

    full = _rect_heights(paint("full", card.replace("FILL", filler)))
    empty = _rect_heights(paint("empty", card.replace("FILL", "")))
    assert not any(height > 800 for height in full - empty)


_CHECK_HEADINGS = [STRINGS[key][0] for key in STRINGS if key.startswith("U10.h.")]


def _cmap(blob: bytes | None) -> dict[int, str]:
    """One font's ToUnicode map. A bfchar pair is not read as a range."""
    mapping: dict[int, str] = {}
    if not blob:
        return mapping
    for section in re.finditer(rb"beginbfrange\s+(.*?)endbfrange", blob, re.S):
        body = section.group(1)
        for row in re.finditer(
            rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>",
            body,
        ):
            left, right, dest = (int(row.group(index), 16) for index in (1, 2, 3))
            for offset, src in enumerate(range(left, right + 1)):
                mapping[src] = chr(dest + offset)
        for row in re.finditer(
            rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*\[([^\]]*)\]",
            body,
        ):
            left = int(row.group(1), 16)
            for offset, dest in enumerate(re.findall(rb"<([0-9A-Fa-f]+)>", row.group(3))):
                mapping[left + offset] = chr(int(dest, 16))
    for section in re.finditer(rb"beginbfchar\s+(.*?)endbfchar", blob, re.S):
        for row in re.finditer(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", section.group(1)):
            mapping[int(row.group(1), 16)] = chr(int(row.group(2), 16))
    return mapping


def _pdf_literal(body: bytes) -> str:
    chars: list[str] = []
    index = 0
    while index < len(body):
        byte = body[index]
        if byte == 0x5C and index + 1 < len(body):
            index += 1
            nxt = body[index]
            named = {ord("n"): "\n", ord("r"): "\r", ord("t"): "\t", ord("("): "(", ord(")"): ")", ord("\\"): "\\"}
            chars.append(named.get(nxt, chr(nxt)))
        else:
            chars.append(chr(byte))
        index += 1
    return "".join(chars)


def _font_maps(dictionary: bytes, objects: dict) -> dict[str, dict[int, str]]:
    found = re.search(rb"/Font\s*<<([^>]*)>>", dictionary, re.S)
    if found is None:
        resource = re.search(rb"/Resources\s+(\d+)\s+\d+\s+R", dictionary)
        if resource and int(resource.group(1)) in objects:
            return _font_maps(objects[int(resource.group(1))][0], objects)
        parent = re.search(rb"/Parent\s+(\d+)\s+\d+\s+R", dictionary)
        if parent and int(parent.group(1)) in objects:
            return _font_maps(objects[int(parent.group(1))][0], objects)
        return {}
    maps: dict[str, dict[int, str]] = {}
    for name, number in re.findall(rb"/([A-Za-z0-9]+)\s+(\d+)\s+\d+\s+R", found.group(1)):
        font, _stream = objects[int(number)]
        link = re.search(rb"/ToUnicode\s+(\d+)\s+\d+\s+R", font)
        blob = objects[int(link.group(1))][1] if link else None
        maps[name.decode()] = _cmap(blob)
    return maps


def _pdf_lines(data: bytes) -> list[list[str]]:
    """Lines on each page, decoded with that page's own font map."""
    objects = _driver()._pdf_objects(data)
    pages: list[tuple[int, list[str]]] = []
    for number, (dictionary, _stream) in objects.items():
        if re.search(rb"/Type\s*/Page(?!s)", dictionary) is None:
            continue
        array = re.search(rb"/Contents\s*\[([^\]]*)\]", dictionary)
        if array is not None:
            contents = [int(item) for item in re.findall(rb"(\d+)\s+\d+\s+R", array.group(1))]
        else:
            single = re.search(rb"/Contents\s+(\d+)\s+\d+\s+R", dictionary)
            contents = [int(single.group(1))] if single else []
        fonts = _font_maps(dictionary, objects)
        blob = b"\n".join(objects[item][1] or b"" for item in contents)
        current: dict[int, str] = {}
        rows: dict[float, str] = {}
        line_y = 0.0
        actual: str | None = None
        used_actual = False
        for match in re.finditer(
            rb"/([A-Za-z0-9]+)\s+[\d.]+\s+Tf"
            rb"|1 0 0 -1 [\d.]+ ([\d.]+) Tm"
            rb"|/ActualText\s*\(((?:\\.|[^\\)])*)\)"
            rb"|EMC\b"
            rb"|<([0-9A-Fa-f]+)>\s*Tj",
            blob,
        ):
            if match.group(1):
                current = fonts.get(match.group(1).decode(), {})
                continue
            if match.group(2):
                line_y = float(match.group(2))
                continue
            if match.group(3) is not None:
                actual = _pdf_literal(match.group(3))
                used_actual = False
                continue
            if match.group(0).startswith(b"EMC"):
                actual = None
                continue
            if actual is not None:
                if used_actual:
                    continue
                text = actual
                used_actual = True
            else:
                raw = bytes.fromhex(match.group(4).decode())
                text = "".join(
                    current.get(int.from_bytes(raw[index : index + 2], "big"), "")
                    for index in range(0, len(raw) - 1, 2)
                )
            rows[line_y] = rows.get(line_y, "") + text
        pages.append((number, [rows[key] for key in sorted(rows)]))
    return [lines for _number, lines in sorted(pages)]


def _plain_line(text: str) -> str:
    for src, dst in (("ﬁ", "fi"), ("ﬂ", "fl"), ("ﬀ", "ff"), ("ﬃ", "ffi"), ("ﬄ", "ffl")):
        text = text.replace(src, dst)
    return re.sub(r"\s+", " ", text).strip()


def _require_readable_pages(pages: list[list[str]]) -> None:
    """An unreadable page fails by its page number, not by a later missing heading."""
    for index, lines in enumerate(pages, start=1):
        text = _plain_line(" ".join(lines))
        if sum(char.isalpha() for char in text) < 40 or "This tool explains" not in text:
            raise AssertionError(f"page {index} could not be read")


def test_an_unreadable_printed_page_fails_with_a_clear_reason():
    readable = [
        "This tool explains the numbers in a public company filing. It does not recommend buying.",
    ]
    with pytest.raises(AssertionError, match=r"^page 2 could not be read$"):
        _require_readable_pages([readable, ["??"]])
    with pytest.raises(AssertionError, match=r"^page 1 could not be read$"):
        _require_readable_pages([[]])


def test_a_long_filing_keeps_each_check_together_and_does_not_orphan_explain(tmp_path):
    filing = load_directory(PINNED / "0000104169-26-000055")
    explained = explain_filing(filing)
    page = result_page(
        explained,
        form=filing.form,
        period=filing.period_end or "",
        filed="2026-01-01",
        url=filing.url,
        company=filing.filer,
        focus=filing.focus,
        fiscal_year_end=filing.fiscal_year_end,
    )
    pages = _pdf_lines(_chrome_pdf(page, tmp_path))
    assert len(pages) >= 8
    _require_readable_pages(pages)
    for lines in pages:
        content: list[str] = []
        passed_header = False
        for line in lines:
            if not passed_header:
                if "investment advice" in line:
                    passed_header = True
                continue
            content.append(_plain_line(line))
        assert content
        assert content[0].casefold() != "explain"
    joined = [_plain_line(" ".join(lines)) for lines in pages]
    for heading in _CHECK_HEADINGS:
        homes = [index for index, text in enumerate(joined) if heading in text]
        assert homes, heading
        for index in homes:
            after = joined[index][joined[index].find(heading) :]
            assert "Check:" in after[:500]
