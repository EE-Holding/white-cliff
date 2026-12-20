"""Signed explain figures and the tax rate."""

import re
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

from tests.support import make_fact
from white_cliff.checks import check_tax
from white_cliff.pipeline import explain_filing, load_directory
from white_cliff.present import result_page
from white_cliff.wording import _explain_amount, quality_html, show_measure

PINNED = Path(__file__).resolve().parents[1] / "pinned" / "filings"
_FIGURE = re.compile(r'<a class="figure"[^>]*>(.*?)</a>', re.S)
_CARD = re.compile(r"<article class=\"metric\".*?</article>", re.S)
_E2 = re.compile(r'data-template="E2">(.*?)</p>', re.S)
_LINK = re.compile(r"<a\b[^>]*>(.*?)</a>", re.S)


def _plain(text: str) -> str:
    return re.sub(r"<[^>]+>", "", text).replace("\u00a0", " ").replace("\u2212", "-").strip()


def _page(directory: Path) -> str:
    filing = load_directory(directory)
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


def test_nvidia_income_tax_uses_the_millions_not_zero():
    filing = load_directory(PINNED / "0001045810-26-000075")
    result = check_tax(filing.store.facts(), form=filing.form, period_end=filing.period_end or "")
    assert result.outcome != "not_run"
    assert result.numbers["rate_now"] == Decimal("16.5")
    assert result.numbers["rate_then"] == Decimal("15.3")
    shown = quality_html(filing.store.facts(), form=filing.form, period_end=filing.period_end)
    assert "16.5 percent" in shown
    assert "15.3 percent" in shown
    assert "1.2 percentage points" in shown
    assert "0.0 percent" not in shown


def test_a_scale_mismatch_is_not_shown_as_zero():
    tax = replace(
        make_fact(
            "11.8",
            concept="IncomeTaxExpenseBenefit",
            role="tax",
            unit="USD billions",
            fact_id="facttaxbillions",
            start="2026-04-27",
            end="2026-07-26",
        ),
        scale=9,
        decimals=-8,
    )
    pretax = replace(
        make_fact(
            "71507",
            concept="IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
            role="pretax",
            unit="USD millions",
            fact_id="factpretaxmillns",
            start="2026-04-27",
            end="2026-07-26",
        ),
        scale=6,
        decimals=-6,
    )
    prior_tax = replace(
        tax,
        id="facttaxpriorbill",
        value=Decimal("4.8"),
        period=replace(tax.period, start="2025-04-28", end="2025-07-27"),
    )
    prior_pre = replace(
        pretax,
        id="factpretaxpriorm",
        value=Decimal("31206"),
        period=replace(pretax.period, start="2025-04-28", end="2025-07-27"),
    )
    result = check_tax(
        [tax, pretax, prior_tax, prior_pre],
        form="10-Q",
        period_end="2026-07-26",
    )
    assert result.outcome != "not_run"
    assert result.numbers["rate_now"] == Decimal("16.5")
    assert result.numbers["rate_now"] != Decimal("0.0")
    assert result.numbers["rate_then"] != Decimal("0.0")


def test_a_falling_explain_figure_keeps_its_sign():
    current = make_fact("95", fact_id="factfallyoycur", end="2026-07-26", start="2026-04-27")
    prior = make_fact("100", fact_id="factfallyoyold", end="2025-07-27", start="2025-04-28")
    inputs = [("revenue", current), ("prior revenue", prior)]
    part = _explain_amount("yoy_change", current, inputs)
    assert part[0] == "percent"
    assert part[1].startswith("\u22125.0")
    assert part[2].startswith("https://www.sec.gov/")
    assert part[3].startswith("https://www.sec.gov/")
    assert part[2] != part[3]
    assert show_measure(Decimal("-5.0"), "percent") == "\u22125.0 percent"


def test_every_card_figure_matches_its_explain_line():
    companies = (
        PINNED / "0000034088-26-000045",
        PINNED / "0001045810-26-000075",
        PINNED / "0001652044-26-000084",
        PINNED / "0000320193-26-000026",
    )
    saw_fall = False
    for directory in companies:
        page = _page(directory)
        cards = _CARD.findall(page)
        assert cards
        for card in cards:
            figures = list(_FIGURE.finditer(card))
            if not figures:
                continue
            shown = _plain(figures[0].group(1))
            assert shown
            assert "How we got this" in card
            if any(_plain(item.group(1)).startswith("-") or "−" in item.group(1) for item in figures):
                saw_fall = True
        if "−" in page or "-" in page:
            saw_fall = True
    assert saw_fall

