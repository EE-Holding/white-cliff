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
_CARD = re.compile(r'<article class="card".*?</article>', re.S)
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
    gross_name, net_name = "gross margin", "net margin"
    higher = "rose 0.1 percentage points from the prior quarter"
    lower = "fell 9.5 percentage points from the prior quarter"
    wrong_gross = "was unchanged"
    wrong_net = "9.4 percentage points"
    page, _explained = _page("0001045810-26-000075", "0001045810-26-000052")
    gross = _plain(_card(page, gross_name))
    net = _plain(_card(page, net_name))
    assert higher in gross
    assert "unchanged" not in gross.casefold()
    assert wrong_gross not in gross
    assert lower in net
    assert wrong_net not in net
    for card in (_card(page, gross_name), _card(page, net_name)):
        label = re.search(r'aria-label="([^"]*)"', card)
        assert label is not None
        spoken = _plain(label.group(1))
        assert wrong_gross not in spoken
        assert wrong_net not in spoken


def test_instant_bars_are_dated_and_duration_bars_name_the_period():
    for accession in COMPANIES:
        filing = load_directory(PINNED / accession)
        page, explained = _page(accession)
        instants = durations = 0
        for card in _CARD.findall(page):
            figure = re.search(r'<a class="figure"[^>]*href="([^"]*)"[^>]*>(.*?)</a>', card, re.S)
            caption = re.search(r'<li class="bar-row cur"[^>]*>.*?<p class="bh">(.*?)</p>', card, re.S)
            label = re.search(r'<h3 class="label"[^>]*>(.*?)</h3>', card, re.S)
            explain = re.search(r'data-template="E2">(.*?)</p>', card, re.S)
            if caption is None:
                continue
            assert figure and label and explain, accession
            href = figure.group(1)
            fact_id = _FACT.search(href)
            calc_id = re.search(r"calc=([^&\"#]+)", href)
            if fact_id:
                period = explained.store.get(fact_id.group(1)).period
            else:
                assert calc_id, href
                period = explained.store.get_calc(calc_id.group(1)).period
            head = _plain(caption.group(1)).strip()
            line = _plain(label.group(1)).strip()
            amount = _plain(figure.group(2)).strip()
            sentence = _plain(explain.group(1)).strip()
            when = long_date(period.end or "").replace("\u00a0", " ")
            if period.kind == "instant":
                instants += 1
                assert head == when, (accession, line, head)
                folded = head.casefold()
                assert "ended" not in folded
                assert not head.startswith("As of")
                spoken = line
                if line == "Debt minus cash":
                    spoken = sentence.split(f"For {filing.filer}, ", 1)[1].split(" was ", 1)[0]
                    assert "minus cash and cash equivalents" in spoken
                expected = H6_EN.format(company=filing.filer, line=spoken, amount=amount, date=when)
                assert sentence == expected, (accession, sentence)
            else:
                durations += 1
                folded = head.casefold()
                assert "ended" in folded, (accession, line, head)
                assert " in the " in f" {sentence} "
                assert "It came from the Balance sheet." not in sentence
        assert instants, accession
        assert durations, accession
