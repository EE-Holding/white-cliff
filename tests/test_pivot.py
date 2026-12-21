"""Pivot v1.0: five-pillar report, history, pills, Path A price, and copy rules."""

from __future__ import annotations

import html
import re
from decimal import Decimal
from pathlib import Path

from white_cliff.advice import advice_reason
from white_cliff.desktop_copy import (
    DISCLAIMER,
    FETCHING,
    HOME_HEADING,
    HOME_LEAD,
    NO_INTERNET,
    READY,
    TRENDS,
)
from white_cliff.disclaimer import ISSUE_URL, ensure_safe_output
from white_cliff.history import history_from_filing, merge_companyfacts
from white_cliff.pipeline import explain_filing, load_directory
from white_cliff.pills import (
    cash_debt_pill,
    growth_pill,
    margin_pill,
    share_pill,
    sign_pill,
)
from white_cliff.present import result_page, search_page
from white_cliff.summary import summary_for
from white_cliff.valuation import NEGATIVE_EARNINGS, valuation_for

ROOT = Path(__file__).resolve().parents[1]
PINNED = ROOT / "pinned" / "filings"
APPLE = "0000320193-26-000026"
KO = "0001628280-26-010047"

BLOCKED = (
    "buy",
    "sell",
    "hold",
    "avoid",
    "you should",
    "good investment",
    "attractive",
    "cheap",
    "expensive",
    "undervalued",
    "overvalued",
    "fair value",
    "bargain",
    "healthy",
    "strong business",
    "safe",
    "red flag",
    "a narrow short-term ratio",
)


def _apple():
    filing = load_directory(PINNED / APPLE)
    explained = explain_filing(filing)
    page = result_page(
        explained,
        form=filing.form,
        period=filing.period_end or "",
        filed="2026-10-31",
        url=filing.url,
        company=filing.filer,
        focus=filing.focus,
        fiscal_year_end=filing.fiscal_year_end,
        filing=filing,
    )
    return filing, explained, page


def _visible(page: str) -> str:
    text = re.sub(r"<style\b[^>]*>.*?</style>", " ", page, flags=re.I | re.S)
    text = re.sub(r"<script\b[^>]*>.*?</script>", " ", text, flags=re.I | re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    return html.unescape(text).replace(DISCLAIMER, " ")


def _visible_all(page: str) -> str:
    return _visible(page).replace(DISCLAIMER, " ")


def test_growth_pills_use_two_percent_bands():
    assert growth_pill(Decimal("2.1")) == "Growing"
    assert growth_pill(Decimal("2.0")) == "Flat"
    assert growth_pill(Decimal("-2.0")) == "Flat"
    assert growth_pill(Decimal("-2.1")) == "Shrinking"


def test_margin_pills_use_half_point_bands_and_name_the_basis():
    label, basis = margin_pill(Decimal("0.6"), years=4)
    assert label == "Growing"
    assert basis == "multi-year"
    label, basis = margin_pill(Decimal("0.5"), years=4)
    assert label == "Flat"
    label, basis = margin_pill(Decimal("-0.6"), years=1)
    assert label == "Shrinking"
    assert basis == "YoY"


def test_sign_share_and_cash_debt_pills():
    assert sign_pill(Decimal("1")) == "Positive"
    assert sign_pill(Decimal("0")) == "Zero"
    assert sign_pill(Decimal("-1")) == "Negative"
    assert share_pill(Decimal("-1.1")) == "Share count down"
    assert share_pill(Decimal("0.5")) == "Flat"
    assert share_pill(Decimal("1.1")) == "Share count up"
    assert cash_debt_pill(Decimal("10"), Decimal("10")) == "Net cash"
    assert cash_debt_pill(Decimal("9"), Decimal("10")) == "Net debt"


def test_apple_history_has_three_annual_years_from_the_10k():
    filing = load_directory(PINNED / APPLE)
    history = history_from_filing(filing)
    assert history.years
    assert len(history.years) >= 3
    latest = history.years[-1]
    assert latest.fy == "FY2026"
    assert latest.revenue is not None
    assert latest.revenue.value == Decimal("478834")
    assert latest.net_income is not None
    assert latest.fcf is not None
    assert latest.fcf.value == Decimal("145097") - Decimal("9041")
    assert latest.cash is not None
    assert latest.debt is not None
    assert latest.source_url.startswith("https://www.sec.gov/")


def test_companyfacts_merge_adds_earlier_years_without_dropping_the_filing():
    filing = load_directory(PINNED / APPLE)
    history = history_from_filing(filing)
    payload = {
        "facts": {
            "us-gaap": {
                "RevenueFromContractWithCustomerExcludingAssessedTax": {
                    "units": {
                        "USD": [
                            {
                                "fy": 2022,
                                "fp": "FY",
                                "form": "10-K",
                                "start": "2021-09-26",
                                "end": "2022-09-24",
                                "filed": "2022-10-28",
                                "val": 394328000000,
                                "accn": "0000320193-22-000108",
                            }
                        ]
                    }
                }
            }
        }
    }
    merged = merge_companyfacts(history, payload, cik="0000320193")
    ends = [year.period_end for year in merged.years]
    assert "2022-09-24" in ends
    assert history.years[-1].period_end in ends
    assert len(merged.years) <= 5


def test_summary_rules_are_deterministic_and_plain():
    filing = load_directory(PINNED / APPLE)
    history = history_from_filing(filing)
    summary = summary_for(history)
    joined = " ".join(summary.positive + summary.pressure)
    assert "Revenue rose" in joined or "Revenue declined" in joined or summary.positive or summary.pressure
    for sentence in summary.positive + summary.pressure + summary.questions:
        assert advice_reason(sentence) is None
        lowered = sentence.casefold()
        for word in BLOCKED:
            assert word not in lowered
    assert any("10-K" in item or "sec.gov" in item or "filing" in item.casefold() for item in summary.questions)


def test_negative_earnings_are_explained_without_a_negative_pe():
    note = valuation_for(
        price=Decimal("10"),
        diluted_eps=Decimal("-2"),
        period_end_shares=Decimal("100"),
        fcf=Decimal("50"),
        revenue=Decimal("200"),
        fy="FY2026",
        net_income=Decimal("-420000000"),
    )
    assert note.pe is None
    assert "not meaningful" in note.pe_note
    assert "N/A" not in note.pe_note
    assert NEGATIVE_EARNINGS.split("{")[0] in note.pe_note or "Price-to-Earnings" in note.pe_note
    assert note.market_cap == Decimal("1000")
    assert note.price_sales is not None


def test_home_page_uses_the_pivot_heading_and_examples():
    page = search_page("t")
    ensure_safe_output(page)
    shown = html.unescape(page)
    assert HOME_HEADING in shown
    assert HOME_LEAD in shown
    assert "Or start with one of these examples:" in shown
    for label in ("Apple (AAPL)", "Microsoft (MSFT)", "Coca-Cola (KO)", "Costco (COST)"):
        assert label in shown
    assert FETCHING in shown
    assert TRENDS in shown
    assert READY in shown
    visible = _visible(page)
    assert visible.find(HOME_HEADING) > 0
    for word in BLOCKED:
        assert word not in visible.casefold()


def test_result_page_is_the_five_pillar_report():
    filing, _explained, page = _apple()
    ensure_safe_output(page)
    assert page.find(DISCLAIMER) < page.find("$")
    visible = _visible(page)
    for heading in (
        "Company Snapshot",
        "Summary of the numbers",
        "Positive trends in the numbers",
        "Pressure points in the numbers",
        "Questions to check yourself",
        "Growth",
        "Profitability",
        "Cash Generation",
        "Financial Strength",
        "Valuation Context",
        "Key Business Risks",
    ):
        assert heading in visible
    assert "Sales growth (Revenue)" in visible
    assert "Profit per share (Diluted EPS)" in visible
    assert "Profit after production costs (Gross margin)" in visible
    assert "Cash left over (Free cash flow)" in visible
    assert "Cash vs. long-term debt" in visible
    assert "More numbers in this section" in page
    assert "How we got this" in page
    assert "$478,834 million" in page
    assert "14.53 billion shares" in page
    assert "Calculated from the price you entered; not a live quote or valuation opinion." in page
    assert "Optional: enter any share price above to see Market Cap, P/E, P/FCF, and Price/Sales" in page
    assert "Enter a share price to see ratios" in page
    assert "<svg" in page
    assert page.count("<svg") >= 3
    assert "Report an error" in page
    assert ISSUE_URL in page
    assert "yfinance" not in page.casefold()
    assert "yahoo" not in page.casefold()
    for word in BLOCKED:
        assert re.search(rf"(?<![a-z]){re.escape(word)}(?![a-z])", visible.casefold()) is None
    visible = visible.replace(DISCLAIMER, " ")
    assert advice_reason(visible, filing.text) is None
    assert "max-width: 760px" in page
    assert "font-size: 18px" in page
    assert "tabular-nums" in page
    assert "--bar-1: #0a4b8f" in page
    if len(history_from_filing(filing).years) < 5:
        n = len(history_from_filing(filing).years)
        assert f"Only {n} annual reports" in visible


def test_offline_sentence_is_the_pivot_copy():
    assert "Could not reach sec.gov" in NO_INTERNET
    assert "Your name and email stay saved on this computer." in NO_INTERNET


def test_a_10q_page_does_not_call_quarter_sales_a_full_year():
    filing = load_directory(PINNED / "0001045810-26-000075")
    history = history_from_filing(filing)
    assert history.form == "10-Q"
    assert history.latest is not None
    assert history.latest.revenue is not None
    assert history.latest.revenue.value == Decimal("96221")
    assert not history.latest.fy.startswith("FY")
    explained = explain_filing(filing)
    page = result_page(
        explained,
        form=filing.form,
        period=filing.period_end or "",
        filed="2026-08-26",
        url=filing.url,
        company=filing.filer,
        filing=filing,
    )
    assert "Sales for the year" not in page
    assert "$96,221 million" in page
    assert "FY2026" not in page or "Quarter ended" in page


def test_coca_cola_short_history_note_when_fewer_than_five_years():
    filing = load_directory(PINNED / KO)
    history = history_from_filing(filing)
    explained = explain_filing(filing)
    page = result_page(
        explained,
        form=filing.form,
        period=filing.period_end or "",
        filed="2026-02-01",
        url=filing.url,
        company=filing.filer,
        filing=filing,
    )
    if len(history.years) < 5:
        assert f"Only {len(history.years)} annual reports" in page
