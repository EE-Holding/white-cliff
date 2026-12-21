"""Every filing number links to verified source bytes or a derivation."""

from __future__ import annotations

import html
import json
import re
from html.parser import HTMLParser
from pathlib import Path

from white_cliff.history import history_from_filing, merge_companyfacts
from white_cliff.pipeline import explain_filing, load_directory
from white_cliff.present import result_page
from white_cliff.report import render_report

ROOT = Path(__file__).resolve().parents[1]
PINNED = ROOT / "pinned" / "filings"
PRIOR = ROOT / "tests" / "fixtures" / "filings"
APPLE = "0000320193-26-000026"
APPLE_PRIOR = "0000320193-24-000123"
FACTS = ROOT / "tests" / "fixtures" / "companyfacts" / "aapl_10k_history.json"

_FIGURE = re.compile(
    r'<a class="figure" href="([^"]*)"[^>]*>(.*?)</a>',
    flags=re.S,
)
_CALC = re.compile(
    r'<a(?![^>]*class="figure")[^>]*href="#(calc-[^"]+)"[^>]*>(.*?)</a>',
    flags=re.S,
)
_OFFSET = re.compile(r"[#&]start=(\d+)&end=(\d+)")
_FINANCIAL = re.compile(
    r"\$[\d,]+(?:\.\d+)?(?:\s+(?:million|billion|thousand))?"
    r"|[\d,]+(?:\.\d+)?%"
    r"|\d+\.\d+x"
    r"|[\d,]+(?:\.\d+)?\s+billion shares"
    r"|(?<![\w.])\d{1,3}(?:,\d{3})+(?:\.\d+)?(?![\w%])"
)


def _apple_filing():
    return load_directory(PINNED / APPLE)


def _prior_filing():
    return load_directory(PRIOR / APPLE_PRIOR)


def _page(filing, history=None) -> str:
    explained = explain_filing(filing)
    return result_page(
        explained,
        form=filing.form,
        period=filing.period_end or "",
        filed="2026-10-31",
        url=filing.url,
        company=filing.filer,
        focus=filing.focus,
        fiscal_year_end=filing.fiscal_year_end,
        filing=filing,
        history=history,
    )


def _history_five_year():
    from white_cliff.history import bind_filing_offsets

    current = _apple_filing()
    prior = _prior_filing()
    history = history_from_filing(current)
    payload = json.loads(FACTS.read_text(encoding="utf-8"))
    history = merge_companyfacts(history, payload, cik=current.cik)
    return bind_filing_offsets(history, [current, prior]), current, prior


def _filing_texts() -> dict[str, str]:
    texts = {}
    for path in (PINNED / APPLE, PRIOR / APPLE_PRIOR):
        filing = load_directory(path)
        texts[filing.url] = filing.text
    return texts


def _figures(page: str) -> list[tuple[str, str]]:
    found = []
    for match in _FIGURE.finditer(page):
        href = html.unescape(match.group(1))
        label = html.unescape(re.sub(r"<[^>]+>", "", match.group(2)))
        found.append((label, href))
    return found


def _slice_digits(text: str) -> str:
    return re.sub(r"[^0-9.]", "", text)


def _label_digits(label: str) -> str:
    cleaned = label.replace("−", "-")
    return re.sub(r"[^0-9.]", "", cleaned)


class _Unlinked(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.in_a = 0
        self.in_script = 0
        self.in_style = 0
        self.skip = 0
        self.hits: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        names = dict(attrs)
        if tag == "a":
            self.in_a += 1
        if tag == "script":
            self.in_script += 1
        if tag == "style":
            self.in_style += 1
        if tag in {"h1", "h2", "h3"}:
            self.skip += 1
        if names.get("class") in {"business", "quiet", "filing", "note"}:
            self.skip += 1

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self.in_a:
            self.in_a -= 1
        if tag == "script" and self.in_script:
            self.in_script -= 1
        if tag == "style" and self.in_style:
            self.in_style -= 1
        if tag in {"h1", "h2", "h3"} and self.skip:
            self.skip -= 1

    def handle_data(self, data: str) -> None:
        if self.in_a or self.in_script or self.in_style or self.skip:
            return
        for match in _FINANCIAL.finditer(data):
            token = match.group(0)
            if token.startswith("FY"):
                continue
            self.hits.append(token)


def _report_chunk(page: str) -> str:
    start = page.find('<section class="snapshot"')
    end = page.find('<section class="sources">')
    if start < 0:
        start = 0
    if end < 0:
        end = len(page)
    return page[start:end]


def test_free_cash_flow_is_not_linked_to_operating_cash_flow_bytes():
    filing = _apple_filing()
    history = history_from_filing(filing)
    latest = history.latest
    assert latest is not None and latest.fcf is not None
    assert latest.operating_cash_flow is not None
    assert latest.fcf.value == latest.operating_cash_flow.value - abs(latest.capex.value)
    page = _page(filing, history)
    fcf_links = [
        (label, href)
        for label, href in _figures(page)
        if "136,056" in label
    ]
    assert fcf_links == []
    assert 'href="#calc-fcf-fy2026"' in page or 'href="#calc-fcf-' in page
    assert "$136,056 million" in page
    ocf = latest.operating_cash_flow.href
    assert "start=718369" in ocf and "end=718376" in ocf
    text = filing.text
    assert text[718369:718376] == "145,097"
    assert "145,097" not in "$136,056 million"


def test_every_direct_figure_matches_primary_document_bytes():
    history, current, prior = _history_five_year()
    page = _page(current, history)
    texts = {current.url: current.text, prior.url: prior.text}
    figures = _figures(page)
    assert figures
    for label, href in figures:
        assert href.startswith("https://www.sec.gov/"), href
        assert "-index.htm" not in href, href
        assert "/Archives/edgar/data/" in href, href
        found = _OFFSET.search(href)
        assert found is not None, href
        start, end = int(found.group(1)), int(found.group(2))
        base = href.split("#", 1)[0]
        assert base in texts, href
        piece = texts[base][start:end]
        assert piece, (label, href)
        shown = _label_digits(label)
        source = _slice_digits(piece)
        assert source, (label, piece)
        assert source in shown or shown in source or _scaled_match(label, piece), (
            label,
            piece,
            href,
        )
        if "136,056" in label:
            raise AssertionError("computed free cash flow used a figure link")
        if "145,097" in piece and "136,056" in label:
            raise AssertionError("free cash flow pointed at operating cash flow")


def _scaled_match(label: str, piece: str) -> bool:
    from decimal import Decimal

    source = _slice_digits(piece)
    shown = _label_digits(label)
    if not source or not shown:
        return False
    if "billion shares" in label:
        target = Decimal(shown)
        raw = Decimal(source)
        for scale in (Decimal(1), Decimal(1000), Decimal(1_000_000), Decimal(1_000_000_000)):
            billions = (raw * scale) / Decimal("1000000000")
            if abs(billions - target) <= Decimal("0.015"):
                return True
    return False


def test_computed_figures_link_to_how_we_got_this_derivations():
    history, current, _prior = _history_five_year()
    page = _page(current, history)
    report = _report_chunk(page)
    calc_links = list(_CALC.finditer(report))
    assert calc_links
    ids = set()
    for match in calc_links:
        calc_id = match.group(1)
        ids.add(calc_id)
        assert f'id="{calc_id}"' in page
        block = _block_for(page, calc_id)
        assert "How we got this" in block
        assert 'class="figure"' in block
        for _label, href in _figures(block):
            assert href.startswith("https://www.sec.gov/")
            assert _OFFSET.search(href)
            assert "-index.htm" not in href
    assert any(item.startswith("calc-fcf-") for item in ids)
    assert "calc-net-debt" in ids
    assert "$41,809 million" in report
    net = re.search(
        r'<a(?![^>]*class="figure")[^>]*href="#calc-net-debt"[^>]*>\$41,809 million</a>',
        report,
    )
    assert net is not None
    block = _block_for(page, "calc-net-debt")
    assert "$78,114 million" in block
    assert "$36,305 million" in block
    fcf_block = None
    for calc_id in ids:
        if calc_id.startswith("calc-fcf-fy2026") or calc_id == "calc-fcf-fy2026":
            fcf_block = _block_for(page, calc_id)
            break
    if fcf_block is None:
        fcf_ids = [item for item in ids if item.startswith("calc-fcf-")]
        assert fcf_ids
        fcf_block = _block_for(page, fcf_ids[-1])
    assert "$145,097 million" in fcf_block
    assert "$9,041 million" in fcf_block


def _block_for(page: str, calc_id: str) -> str:
    marker = f'id="{calc_id}"'
    at = page.find(marker)
    assert at >= 0, calc_id
    start = page.rfind("<", 0, at)
    # Take a generous window through the derivation.
    window = page[start : start + 2500]
    return window


def test_no_financial_number_sits_outside_a_link():
    history, current, _prior = _history_five_year()
    page = _page(current, history)
    parser = _Unlinked()
    parser.feed(_report_chunk(page))
    leftovers = [
        token
        for token in parser.hits
        if token not in {"10-K", "1", "2", "3", "4"}
        and not re.fullmatch(r"FY20\d\d", token)
    ]
    assert leftovers == [], leftovers


def test_prior_year_companyfacts_figures_use_prior_10k_offsets():
    history, current, prior = _history_five_year()
    years = {row.fy: row for row in history.years}
    assert set(years) >= {"FY2022", "FY2023", "FY2024", "FY2025", "FY2026"}
    fields = (
        "revenue",
        "net_income",
        "operating_cash_flow",
        "capex",
        "diluted_eps",
        "gross_profit",
        "operating_income",
        "diluted_shares",
    )
    texts = {current.url: current.text, prior.url: prior.text}
    for fy in ("FY2022", "FY2023", "FY2024", "FY2025", "FY2026"):
        row = years[fy]
        for field in fields:
            amount = getattr(row, field)
            assert amount is not None, (fy, field)
            href = amount.href
            assert "-index.htm" not in href, (fy, field, href)
            found = _OFFSET.search(href)
            assert found is not None, (fy, field, href)
            base = href.split("#", 1)[0]
            assert base in texts, (fy, field, href)
            piece = texts[base][int(found.group(1)) : int(found.group(2))]
            source = _slice_digits(piece)
            shown = _label_digits(str(amount.value))
            assert source, (fy, field, piece)
            if field == "diluted_shares":
                assert source.replace(".", "")[:4] in shown.replace(".", "") or shown[:4] in source
            elif field == "diluted_eps":
                assert source == shown or source == shown.rstrip("0").rstrip(".")
            else:
                millions = str(int(amount.value))
                assert source == millions or millions in source or source in millions
    assert years["FY2022"].diluted_eps.value == __import__("decimal").Decimal("6.11")
    assert years["FY2023"].diluted_eps.value == __import__("decimal").Decimal("6.13")
    page = render_report(history, company=current.filer, filing_url=current.url)
    assert "$6.11" in page
    assert "$6.13" in page
    for label, href in _figures(page):
        if "6.11" in label or "6.13" in label:
            assert "-index.htm" not in href
            assert _OFFSET.search(href)
            assert prior.url in href or current.url in href


def test_missing_offset_does_not_emit_index_figure_link():
    filing = _apple_filing()
    history = history_from_filing(filing)
    payload = json.loads(FACTS.read_text(encoding="utf-8"))
    merged = merge_companyfacts(history, payload, cik=filing.cik)
    page = render_report(merged, company=filing.filer, filing_url=filing.url)
    for label, href in _figures(page):
        assert "-index.htm" not in href, (label, href)
        assert _OFFSET.search(href), (label, href)
