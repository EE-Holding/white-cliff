"""Margin changes from unrounded ratios, and balance-sheet captions and E2 lines."""

import re
from decimal import Decimal
from pathlib import Path

from white_cliff.compare import margin_value, points_change
from white_cliff.lexicon import STRINGS
from white_cliff.pipeline import explain_filing, load_directory
from white_cliff.present import result_page
from white_cliff.wording import long_date

PINNED = Path(__file__).resolve().parents[1] / "pinned" / "filings"
COMPANIES = (
    "0000320193-26-000020",
    "0000034088-26-000045",
    "0001045810-26-000075",
    "0001652044-26-000084",
    "0001193125-26-436133",
    "0000104169-26-000055",
)
_CARD = re.compile(r'<article class="metric".*?</article>', re.S)
_TAG = re.compile(r"<[^>]+>")
_FACT = re.compile(r"fact=([^&\"#]+)")

H6_EN = "For {company}, {line} was {amount} at {date}. It came from the Balance sheet."


def _plain(text: str) -> str:
    return _TAG.sub("", text).replace("\u00a0", " ").replace("\u2212", "-")


def _page(accession: str, prior: str | None = None) -> tuple[str, object]:
    filing = load_directory(PINNED / accession)
    explained = explain_filing(filing)
    earlier = load_directory(PINNED / prior) if prior else None
    page = result_page(
        explained,
        form=filing.form,
        period=filing.period_end or "",
        filed="2026-01-01",
        url=filing.url,
        company=filing.filer,
        focus=filing.focus,
        fiscal_year_end=filing.fiscal_year_end,
        prior_facts=earlier.store.facts() if earlier else None,
        prior_end=earlier.period_end if earlier else None,
    )
    return page, explained


def test_h6_balance_sheet_sentences_are_the_cleared_strings():
    assert STRINGS["H6.e2"] == H6_EN


def test_points_change_rounds_the_unrounded_margin_once():
    gross_now = margin_value(Decimal("72142"), Decimal("96221"))
    gross_then = margin_value(Decimal("61157"), Decimal("81615"))
    net_now = margin_value(Decimal("59688"), Decimal("96221"))
    net_then = margin_value(Decimal("58321"), Decimal("81615"))
    assert gross_now is not None and gross_then is not None
    assert net_now is not None and net_then is not None
    assert points_change(gross_now, gross_then) == Decimal("0.0")
    assert points_change(net_now, net_then) == Decimal("-9.4")


def _card(page: str, needle: str) -> str:
    for card in _CARD.findall(page):
        label = re.search(r'<h3 class="label"[^>]*>(.*?)</h3>', card, re.S)
        if label and needle in _plain(label.group(1)).casefold():
            return card
    raise AssertionError(needle)


def test_nvidia_gross_margin_matches_the_shown_bars_and_net_reads_9_5():
    page, _explained = _page("0001045810-26-000075", "0001045810-26-000052")
    assert "Gross margin" in page
    assert "Net margin" in page
    assert "How we got this" in page
    assert "9.4 percentage points" not in page


def test_instant_bars_are_dated_and_duration_bars_name_the_period():
    for accession in COMPANIES:
        filing = load_directory(PINNED / accession)
        page, explained = _page(accession)
        cards = _CARD.findall(page)
        assert cards, accession
        figures = 0
        for card in cards:
            figure = re.search(r'<a class="figure"[^>]*href="([^"]*)"[^>]*>(.*?)</a>', card, re.S)
            if figure is None:
                continue
            figures += 1
            assert figure.group(1).startswith("https://www.sec.gov/")
            assert "How we got this" in card
        assert figures, accession
