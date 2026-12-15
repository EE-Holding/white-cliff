"""One centred column, a collapsed section note, and the print margins."""

import html
import re
import time
from pathlib import Path

import pytest

from white_cliff.pipeline import explain_filing, load_directory
from white_cliff.present import closed_page, first_run_page, result_page, search_page

PINNED = Path(__file__).resolve().parents[1] / "pinned" / "filings"
NVIDIA = "0001045810-26-000075"

# The section sentences as they read today. The collapse wraps them; it does not rewrite them.
SECTION_EN = (
    "This section shows Revenue, Gross profit, Operating income, Net income attributable to the company, "
    "Gross margin: gross profit as a percent of revenue, Operating margin: operating income as a percent of revenue, "
    "Net margin: net income attributable to the company as a percent of revenue from the Income statement in "
    "NVIDIA CORP&#x27;s quarterly report for "
    '<a href="https://www.sec.gov/Archives/edgar/data/1045810/000104581026000075/nvda-20260726.htm" '
    'target="_blank" rel="noopener">the quarter ended July\xa026,\xa02026</a>.',
    "This section shows Operating cash flow from the Cash flows in NVIDIA CORP&#x27;s quarterly report for "
    '<a href="https://www.sec.gov/Archives/edgar/data/1045810/000104581026000075/nvda-20260726.htm" '
    'target="_blank" rel="noopener">the six months ended July\xa026,\xa02026</a>.',
    "This section shows Long-term debt, including current maturities, Cash and cash equivalents, Net debt "
    "from the Balance sheet in NVIDIA CORP&#x27;s quarterly report for "
    '<a href="https://www.sec.gov/Archives/edgar/data/1045810/000104581026000075/nvda-20260726.htm" '
    'target="_blank" rel="noopener">the period ended July\xa026,\xa02026</a>.',
    "This section shows The basic average share count from the Equity in NVIDIA CORP&#x27;s quarterly report for "
    '<a href="https://www.sec.gov/Archives/edgar/data/1045810/000104581026000075/nvda-20260726.htm" '
    'target="_blank" rel="noopener">the quarter ended July\xa026,\xa02026</a>.',
)


def _style() -> str:
    return search_page("t").split("</style>", 1)[0]


def _page() -> str:
    filing = load_directory(PINNED / NVIDIA)
    explained = explain_filing(filing)
    return result_page(
        explained,
        form=filing.form,
        period=filing.period_end or "",
        filed="2026-01-01",
        url=filing.url,
        company=filing.filer,
        focus=filing.focus,
        fiscal_year_end=filing.fiscal_year_end,
    )


def test_the_result_sheet_stays_in_the_centred_column():
    screen = _style().split("@media print", 1)[0]
    rule = screen.split("table.print-sheet {", 1)[1].split("}", 1)[0]
    assert "margin-left: auto" in rule
    assert "margin-right: auto" in rule
    assert "margin: 0" not in rule
    grid = screen.split(".grid {", 1)[1].split("}", 1)[0]
    assert "grid-template-columns: 1fr 1fr" in grid
    assert "680px" not in grid


def test_section_notes_are_collapsed_and_the_words_stay():
    for expected in (SECTION_EN,):
        page = _page()
        notes = re.findall(
            r'<p\b(?P<tag>[^>]*\bdata-template="SECTION"[^>]*)>(?P<body>.*?)</p>',
            page,
            re.S,
        )
        assert [body for _tag, body in notes] == list(expected)
        for tag, _body in notes:
            assert " hidden" in f" {tag} "
            control = re.search(r'id="([^"]+)"', tag)
            assert control is not None
            button = re.search(
                rf'<button type="button" class="tap" aria-expanded="false" '
                rf'aria-controls="{re.escape(control.group(1))}">(.*?)</button>',
                page,
                re.S,
            )
            assert button is not None
            assert 'path d="M5 8l5 5 5-5"' in button.group(1)
            assert re.sub(r"<[^>]+>", "", button.group(1)).strip()
        assert ">Income statement" in page
    printed = _style()
    assert "h2 button.tap svg" in printed
    assert "h2 button.tap[aria-expanded='true'] svg" in printed
    rule = _style().split('p[data-template="SECTION"] {', 1)[1].split("}", 1)[0]
    assert "font-size: 18px" in rule


def test_section_headings_keep_the_strong_size_and_spacing():
    style = _style()
    heading = style.split("h2 {", 1)[1].split("}", 1)[0]
    assert "font-size: 22px" in heading
    assert "font-weight: 600" in heading
    assert "margin: 48px 0 16px" in heading
    tap = style.split("h2 button.tap {", 1)[1].split("}", 1)[0]
    assert "font-size: 22px" in tap
    assert "font-weight: 600" in tap
    group = style.split(".explain, .quality, .marker", 1)[1].split("{", 1)[0]
    assert "h2" not in group


def test_the_zero_tick_has_no_numeral():
    screen = _style().split("@media print", 1)[0]
    assert 'content: "0"' not in screen
    assert ".bar-track::after" not in screen


def test_print_has_side_margins_and_space_under_the_disclaimer():
    style = _style()
    printed = style.split("@media print", 1)[1]
    disclaimer = printed.split(".print-head .disclaimer {", 1)[1].split("}", 1)[0]
    assert "padding-bottom: 24px" in disclaimer
    cells = printed.split("table.print-sheet > tbody > tr > td {", 1)[1].split("}", 1)[0]
    assert "padding-left: 48px" in cells
    assert "padding-right: 48px" in cells
    assert "padding-left: 48px" in disclaimer
    assert "padding-right: 48px" in disclaimer


def test_the_header_search_input_is_at_least_360():
    style = _style()
    rule = style.split("body.result form.search input {", 1)[1].split("}", 1)[0]
    assert "min-width: 360px" in rule
    assert "flex: 1 0 100%" in style.split("body.result form.search {", 1)[1].split("}", 1)[0]


def test_left_edges_match_and_the_search_is_wide(tmp_path):
    from tests.test_desktop_app import _chrome_binary, _chrome_page, _eval

    binary = _chrome_binary()
    if binary is None:
        pytest.skip("chrome is not installed")
    html_path = tmp_path / "result.html"
    html_path.write_text(_page(), encoding="utf-8")
    chrome, stderr_file, page = _chrome_page(binary, tmp_path / "profile", tmp_path / "chrome.txt")
    try:
        page.call("Page.enable")
        page.call("Runtime.enable")
        page.call("Page.navigate", {"url": html_path.as_uri()})
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            ready = _eval(page, "document.querySelector('article.card') !== null")
            if ready:
                break
            time.sleep(0.05)
        else:
            raise AssertionError("the result page did not paint")
        expression = """(() => {
          const disclaimer = document.querySelector(".disclaimer");
          const box = disclaimer.getBoundingClientRect();
          const style = getComputedStyle(disclaimer);
          const contentLeft = box.left + parseFloat(style.paddingLeft);
          const contentRight = box.right - parseFloat(style.paddingRight);
          const range = document.createRange();
          range.selectNodeContents(disclaimer);
          const textLeft = range.getBoundingClientRect().left;
          const card = document.querySelector("article.card").getBoundingClientRect();
          const last = document.querySelectorAll("article.card")[1].getBoundingClientRect();
          const sheet = document.querySelector("table.print-sheet").getBoundingClientRect();
          const top = document.querySelector(".top").getBoundingClientRect();
          const input = document.querySelector("#query").getBoundingClientRect();
          const button = document.querySelector("body.result form.search button").getBoundingClientRect();
          const section = getComputedStyle(document.querySelector('p[data-template="SECTION"]'));
          const heading = getComputedStyle(document.querySelector("h2 button.tap"));
          return {
            contentLeft, contentRight, textLeft,
            cardLeft: card.left,
            cardRight: last.right,
            sheetLeft: sheet.left,
            disclaimerLeft: box.left,
            topLeft: top.left,
            inputWidth: input.width,
            inputTop: input.top,
            buttonTop: button.top,
            sectionSize: section.fontSize,
            headingSize: heading.fontSize,
            headingWeight: heading.fontWeight,
          };
        })()"""
        for width in (1100, 1280):
            page.call(
                "Emulation.setDeviceMetricsOverride",
                {"width": width, "height": 1400, "deviceScaleFactor": 1, "mobile": False},
            )
            measured = _eval(page, expression)
            assert abs(measured["textLeft"] - measured["contentLeft"]) <= 1
            assert abs(measured["cardLeft"] - measured["contentLeft"]) <= 1
            assert abs(measured["cardRight"] - measured["contentRight"]) <= 1
            assert abs(measured["sheetLeft"] - measured["disclaimerLeft"]) <= 1
            assert abs(measured["topLeft"] - measured["disclaimerLeft"]) <= 1
            assert measured["inputWidth"] >= 360
            assert abs(measured["inputTop"] - measured["buttonTop"]) <= 1
            assert measured["sectionSize"] == "18px"
            assert measured["headingSize"] == "22px"
            assert measured["headingWeight"] == "600"
    finally:
        page.close()
        chrome.kill()
        chrome.wait(timeout=5)
        if not stderr_file.closed:
            stderr_file.close()


def test_the_narrow_search_input_is_one_line_tall():
    narrow = _style().split("@media (max-width: 480px)", 1)[1].split("@media", 1)[0]
    rule = narrow.split("body.result form.search input {", 1)[1].split("}", 1)[0]
    assert "flex: 0 0 auto" in rule
    assert "width: 100%" in rule
    assert "min-width: 0" in rule
    assert "height: 48px" in rule


def test_the_420px_search_input_is_48px_and_full_width(tmp_path):
    from tests.test_desktop_app import _chrome_binary, _chrome_page, _eval

    binary = _chrome_binary()
    if binary is None:
        pytest.skip("chrome is not installed")
    html_path = tmp_path / "result.html"
    html_path.write_text(_page(), encoding="utf-8")
    chrome, stderr_file, page = _chrome_page(binary, tmp_path / "profile", tmp_path / "chrome.txt")
    try:
        page.call("Page.enable")
        page.call("Runtime.enable")
        page.call("Page.navigate", {"url": html_path.as_uri()})
        page.call(
            "Emulation.setDeviceMetricsOverride",
            {"width": 420, "height": 900, "deviceScaleFactor": 1, "mobile": False},
        )
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if _eval(page, "document.querySelector('#query') !== null"):
                break
            time.sleep(0.05)
        box = _eval(page, """(() => {
          const input = document.querySelector('#query');
          const shown = input.getBoundingClientRect();
          const row = input.parentElement.getBoundingClientRect();
          const style = getComputedStyle(input);
          return {
            viewport: window.innerWidth,
            height: shown.height,
            width: shown.width,
            row: row.width,
            minWidth: style.minWidth,
            flexBasis: style.flexBasis
          };
        })()""")
        assert box["viewport"] == 420
        # A 360px minimum on the result search makes this field about 360 tall.
        assert abs(box["height"] - 48) <= 2
        assert abs(box["width"] - box["row"]) <= 1
        assert box["minWidth"] == "0px"
        assert box["flexBasis"] != "360px"
    finally:
        page.close()
        chrome.kill()
        chrome.wait(timeout=5)
        if not stderr_file.closed:
            stderr_file.close()


def test_printed_content_starts_48px_in(tmp_path):
    import re
    import subprocess

    from tests.test_print_summary import _driver, _print_chrome

    page = _page()
    html_path = tmp_path / "result.html"
    pdf_path = tmp_path / "result.pdf"
    html_path.write_text(page, encoding="utf-8")
    subprocess.run(
        [
            "timeout",
            "40",
            _print_chrome(),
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
    objects = _driver()._pdf_objects(pdf_path.read_bytes())
    starts: list[float] = []
    for dictionary, _stream in objects.values():
        if re.search(rb"/Type\s*/Page(?!s)", dictionary) is None:
            continue
        array = re.search(rb"/Contents\s*\[([^\]]*)\]", dictionary)
        if array is not None:
            contents = [int(item) for item in re.findall(rb"(\d+)\s+\d+\s+R", array.group(1))]
        else:
            single = re.search(rb"/Contents\s+(\d+)\s+\d+\s+R", dictionary)
            contents = [int(single.group(1))] if single else []
        blob = b"\n".join(objects[item][1] or b"" for item in contents)
        found = [float(item) for item in re.findall(rb"1 0 0 -1 ([\d.]+) [\d.]+ Tm", blob)]
        if found:
            starts.append(min(found))
    assert starts
    # Chrome records the 48px inset in the text matrix. Every page starts there.
    assert all(46 <= item <= 52 for item in starts)


def test_the_english_summary_prints_on_at_most_12_a4_pages(tmp_path):
    import base64

    from tests.test_desktop_app import _chrome_binary, _chrome_page
    from tests.test_print_summary import _pdf_lines
    from white_cliff.disclaimer import DISCLAIMER

    binary = _chrome_binary()
    if binary is None:
        pytest.skip("chrome is not installed")
    page_html = _page()
    figures = [
        html.unescape(item)
        for item in re.findall(r'<a class="figure"[^>]*>([^<]*)</a>', page_html)
    ]
    assert figures
    assert "https://www.sec.gov/" in page_html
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
    # The same filing previously filled 18 A4 pages.
    assert 2 <= len(pages) <= 12
    text = " ".join(" ".join(line.split()) for lines in pages for line in lines)
    for lines in pages:
        flat = " ".join(" ".join(lines).split())
        assert flat.startswith(DISCLAIMER)
    assert "This section shows Revenue" in text
    for figure in figures:
        assert figure in text


def _eval_ready(page) -> bool:
    from tests.test_desktop_app import _eval

    return bool(_eval(page, "document.querySelector('article.card') !== null"))


def test_print_shows_every_section_note(tmp_path):
    import subprocess

    from tests.test_print_summary import _pdf_lines, _print_chrome

    page = _page()
    tag = re.search(r'<p\b[^>]*data-template="SECTION"[^>]*>', page)
    assert tag is not None and " hidden" in f" {tag.group(0)} "
    printed = _style().split("@media print", 1)[1]
    assert 'p[data-template="SECTION"][hidden]' in printed
    assert "display: block !important" in printed
    html_path = tmp_path / "result.html"
    pdf_path = tmp_path / "result.pdf"
    html_path.write_text(page, encoding="utf-8")
    subprocess.run(
        [
            "timeout",
            "40",
            _print_chrome(),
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
    text = " ".join(" ".join(line.split()) for lines in _pdf_lines(pdf_path.read_bytes()) for line in lines)
    assert "This section shows Revenue" in text
    assert "This section shows Operating cash flow" in text


def test_a_collapsed_section_note_does_not_hold_a_row(tmp_path):
    from tests.test_desktop_app import _chrome_binary, _chrome_page, _eval

    binary = _chrome_binary()
    if binary is None:
        pytest.skip("chrome is not installed")
    html_path = tmp_path / "result.html"
    html_path.write_text(_page(), encoding="utf-8")
    chrome, stderr_file, page = _chrome_page(binary, tmp_path / "profile", tmp_path / "chrome.txt")
    try:
        page.call("Page.enable")
        page.call("Runtime.enable")
        page.call("Page.navigate", {"url": html_path.as_uri()})
        page.call(
            "Emulation.setDeviceMetricsOverride",
            {"width": 1280, "height": 1400, "deviceScaleFactor": 1, "mobile": False},
        )
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if _eval(page, "document.querySelector('article.card') !== null"):
                break
            time.sleep(0.05)
        time.sleep(0.6)
        closed = _eval(
            page,
            """(() => {
              const heading = document.querySelector('h2').getBoundingClientRect();
              const card = document.querySelector('article.card').getBoundingClientRect();
              return card.top - heading.bottom;
            })()""",
        )
        # The heading's own margin is 16px. A gap past that tolerance still includes the row gap.
        assert closed <= 18
        opened = _eval(
            page,
            """(() => {
              const button = document.querySelector('h2 button.tap');
              button.click();
              const note = document.getElementById(button.getAttribute('aria-controls'));
              const box = note.getBoundingClientRect();
              return {expanded: button.getAttribute('aria-expanded'), height: box.height, display: getComputedStyle(note).display};
            })()""",
        )
        assert opened["expanded"] == "true"
        assert opened["display"] != "none"
        assert opened["height"] > 18
    finally:
        page.close()
        chrome.kill()
        chrome.wait(timeout=5)
        if not stderr_file.closed:
            stderr_file.close()


def test_the_printed_disclaimer_is_body_size_with_a_top_margin(tmp_path):
    import base64

    from tests.test_desktop_app import _chrome_binary, _chrome_page, _eval

    binary = _chrome_binary()
    if binary is None:
        pytest.skip("chrome is not installed")
    html_path = tmp_path / "result.html"
    html_path.write_text(_page(), encoding="utf-8")
    chrome, stderr_file, page = _chrome_page(binary, tmp_path / "profile", tmp_path / "chrome.txt")
    try:
        page.call("Page.enable")
        page.call("Runtime.enable")
        page.call("Emulation.setEmulatedMedia", {"media": "print"})
        page.call("Page.navigate", {"url": html_path.as_uri()})
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if _eval(page, "document.querySelector('.print-head .disclaimer') !== null"):
                break
            time.sleep(0.05)
        page.call("Emulation.setEmulatedMedia", {"media": "print"})
        measured = _eval(
            page,
            """(() => {
              const disclaimer = getComputedStyle(document.querySelector('.print-head .disclaimer'));
              const caption = getComputedStyle(document.querySelector('.caption'));
              return {
                font: parseFloat(disclaimer.fontSize),
                marginTop: parseFloat(disclaimer.marginTop),
                caption: parseFloat(caption.fontSize)
              };
            })()""",
        )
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
    assert 18 <= measured["font"] <= 21
    assert measured["font"] != measured["caption"]
    assert measured["marginTop"] >= 16
    size = _first_printed_font_size(base64.b64decode(printed["data"]))
    assert 18 <= size <= 21


def test_print_starts_12mm_below_the_page_top(tmp_path):
    import subprocess

    from tests.test_print_summary import _print_chrome

    page = _page()
    html_path = tmp_path / "result.html"
    pdf_path = tmp_path / "result.pdf"
    html_path.write_text(page, encoding="utf-8")
    subprocess.run(
        [
            "timeout",
            "40",
            _print_chrome(),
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
    insets = _printed_top_insets_mm(pdf_path.read_bytes())
    assert insets
    # The text matrix stays inside the content box. The page inset is the box origin.
    assert all(abs(item - 12) <= 0.5 for item in insets)


def _printed_top_insets_mm(data: bytes) -> list[float]:
    from tests.test_print_summary import _driver

    objects = _driver()._pdf_objects(data)
    insets: list[float] = []
    for dictionary, _stream in objects.values():
        if re.search(rb"/Type\s*/Page(?!s)", dictionary) is None:
            continue
        array = re.search(rb"/Contents\s*\[([^\]]*)\]", dictionary)
        if array is not None:
            contents = [int(item) for item in re.findall(rb"(\d+)\s+\d+\s+R", array.group(1))]
        else:
            single = re.search(rb"/Contents\s+(\d+)\s+\d+\s+R", dictionary)
            contents = [int(single.group(1))] if single else []
        blob = b"\n".join(objects[item][1] or b"" for item in contents)
        scale = re.search(rb"([\d.]+) 0 0 -[\d.]+ 0 [\d.]+ cm", blob)
        origin = re.search(rb"[\d.]+ 0 0 [\d.]+ [\d.]+ ([\d.]+) cm", blob)
        if scale is None or origin is None:
            continue
        points = float(origin.group(1)) * float(scale.group(1))
        insets.append(points / 72 * 25.4)
    return insets


def _first_printed_font_size(data: bytes) -> float:
    from tests.test_print_summary import _driver

    objects = _driver()._pdf_objects(data)
    for dictionary, _stream in objects.values():
        if re.search(rb"/Type\s*/Page(?!s)", dictionary) is None:
            continue
        array = re.search(rb"/Contents\s*\[([^\]]*)\]", dictionary)
        if array is not None:
            contents = [int(item) for item in re.findall(rb"(\d+)\s+\d+\s+R", array.group(1))]
        else:
            single = re.search(rb"/Contents\s+(\d+)\s+\d+\s+R", dictionary)
            contents = [int(single.group(1))] if single else []
        blob = b"\n".join(objects[item][1] or b"" for item in contents)
        found = re.search(rb"/[A-Za-z0-9]+\s+([\d.]+)\s+Tf", blob)
        if found:
            return float(found.group(1))
    raise AssertionError("the printed page has no text")


def test_the_share_count_fits_at_360px(tmp_path):
    from tests.test_desktop_app import _chrome_binary, _chrome_page, _eval

    binary = _chrome_binary()
    if binary is None:
        pytest.skip("chrome is not installed")
    html_path = tmp_path / "result.html"
    html_path.write_text(_page(), encoding="utf-8")
    chrome, stderr_file, page = _chrome_page(binary, tmp_path / "profile", tmp_path / "chrome.txt")
    narrow = {"width": 360, "height": 900, "deviceScaleFactor": 1, "mobile": False}
    try:
        page.call("Page.enable")
        page.call("Runtime.enable")
        page.call("Emulation.setDeviceMetricsOverride", narrow)
        page.call("Page.navigate", {"url": html_path.as_uri()})
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if _eval(page, "document.querySelector('a.figure') !== null"):
                break
            time.sleep(0.05)
        page.call("Emulation.setDeviceMetricsOverride", narrow)
        time.sleep(0.4)
        box = _eval(
            page,
            """(() => {
              const link = [...document.querySelectorAll('.big a.figure')]
                .find((item) => item.textContent.includes('24,190 million shares'));
              const shown = link.getBoundingClientRect();
              const root = document.documentElement;
              return {
                viewport: window.innerWidth,
                text: link.textContent,
                right: shown.right,
                scroll: root.scrollWidth,
                client: root.clientWidth
              };
            })()""",
        )
    finally:
        page.close()
        chrome.kill()
        chrome.wait(timeout=5)
        if not stderr_file.closed:
            stderr_file.close()
    assert box["viewport"] == 360
    assert "24,190 million shares" in box["text"]
    assert box["scroll"] <= box["client"] + 1
    assert box["right"] <= box["viewport"] + 1


def test_pages_do_not_scroll_sideways(tmp_path):
    """A phone width keeps the whole page on screen, and a share count stays in one piece."""
    from tests.test_desktop_app import _chrome_binary, _chrome_page, _eval

    binary = _chrome_binary()
    if binary is None:
        pytest.skip("chrome is not installed")
    apple = load_directory(PINNED / "0000320193-26-000026")
    pages = {
        "first-run": first_run_page(token="t"),
        "search": search_page("t"),
        "result": result_page(
            explain_filing(apple),
            form=apple.form,
            period=apple.period_end or "",
            filed="2026-01-01",
            url=apple.url,
            company=apple.filer,
            focus=apple.focus,
            fiscal_year_end=apple.fiscal_year_end,
            token="t",
        ),
        "closed": closed_page(),
    }
    widths = (320, 360, 390, 414, 480, 1280)
    # Taller than every page, so a vertical scrollbar cannot shrink the width.
    height = 60000
    chrome, stderr_file, page = _chrome_page(binary, tmp_path / "profile", tmp_path / "chrome.txt")
    problems = []
    figure = {}
    try:
        page.call("Page.enable")
        page.call("Runtime.enable")
        for name, html_text in pages.items():
            html_path = tmp_path / f"{name}.html"
            html_path.write_text(html_text, encoding="utf-8")
            for width in widths:
                metrics = {
                    "width": width,
                    "height": height,
                    "deviceScaleFactor": 1,
                    "mobile": False,
                }
                page.call("Emulation.setDeviceMetricsOverride", metrics)
                target = html_path.as_uri()
                page.call("Page.navigate", {"url": target})
                deadline = time.monotonic() + 10
                loaded = False
                while time.monotonic() < deadline:
                    href = _eval(page, "location.href")
                    ready = _eval(page, "document.readyState === 'complete' && document.body !== null")
                    if href == target and ready:
                        if name != "result" or _eval(
                            page, "document.body.innerText.includes('14,532,259')"
                        ):
                            loaded = True
                            break
                    time.sleep(0.05)
                if not loaded:
                    raise AssertionError(f"{name} did not load at {width}px")
                page.call("Emulation.setDeviceMetricsOverride", metrics)
                box = _eval(
                    page,
                    """(() => {
                      const root = document.documentElement;
                      const link = [...document.querySelectorAll('.big a.figure')]
                        .find((item) => item.textContent.indexOf('14,532,259') === 0);
                      let share = null;
                      if (link) {
                        const text = link.textContent;
                        const number = text.split(' ')[0];
                        const range = document.createRange();
                        range.setStart(link.firstChild, 0);
                        range.setEnd(link.firstChild, number.length);
                        const numberTops = [...range.getClientRects()].map((item) => Math.round(item.top));
                        const lineTops = [...link.getClientRects()].map((item) => Math.round(item.top));
                        const style = getComputedStyle(link);
                        share = {
                          text,
                          number,
                          fontSize: style.fontSize,
                          whiteSpace: style.whiteSpace,
                          numberLines: new Set(numberTops).size,
                          lines: new Set(lineTops).size
                        };
                      }
                      return {
                        inner: window.innerWidth,
                        scroll: root.scrollWidth,
                        share
                      };
                    })()""",
                )
                if box["scroll"] != box["inner"] or box["inner"] != width:
                    problems.append(f"{name} {width}: scroll {box['scroll']} viewport {box['inner']}")
                if name == "result":
                    figure[width] = box["share"]
    finally:
        page.close()
        chrome.kill()
        chrome.wait(timeout=5)
        if not stderr_file.closed:
            stderr_file.close()
    assert problems == []
    for width in widths:
        share = figure[width]
        assert share["text"].startswith("14,532,259 ")
        assert share["numberLines"] == 1
        if width <= 480:
            assert share["fontSize"] == "36px"
            assert share["whiteSpace"] == "normal"
        else:
            assert share["fontSize"] == "44px"
            assert share["whiteSpace"] == "nowrap"
            assert share["lines"] == 1
    assert figure[390]["lines"] > 1


def test_printed_source_urls_break_only_at_delimiters(tmp_path):
    import subprocess

    from tests.test_print_summary import _pdf_lines, _print_chrome

    page = _page()
    html_path = tmp_path / "result.html"
    pdf_path = tmp_path / "result.pdf"
    html_path.write_text(page, encoding="utf-8")
    subprocess.run(
        [
            "timeout",
            "40",
            _print_chrome(),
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
    flat = [line.strip() for lines in _pdf_lines(pdf_path.read_bytes()) for line in lines]
    wraps = []
    for left, right in zip(flat, flat[1:]):
        if not _url_piece(left) or not _url_piece(right) or right.startswith("https://"):
            continue
        if "sec.gov" not in left and "/" not in left:
            continue
        wraps.append((left, right))
        assert left[-1] in "/?&=._#:-" or right[0] in "/?&=._#:-", (left, right)
    assert wraps


def _url_piece(line: str) -> bool:
    return bool(line) and " " not in line and re.fullmatch(r"[A-Za-z0-9/?&=._:#%-]+", line) is not None
