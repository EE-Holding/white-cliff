"""Review fixes: annual 10-Q ratios, company facts, shares, quotes, and copy."""

from __future__ import annotations

import json
import re
import time
from decimal import Decimal
from pathlib import Path

import pytest

from white_cliff.history import History, YearRow, history_from_filing, merge_companyfacts
from white_cliff.history import Amount
from white_cliff.narrative import business_description, key_risks
from white_cliff.pipeline import explain_filing, load_directory
from white_cliff.present import result_page, search_page
from white_cliff.report import render_report
from white_cliff.summary import summary_for
from white_cliff.valuation import valuation_for

ROOT = Path(__file__).resolve().parents[1]
PINNED = ROOT / "pinned" / "filings"
NVDA_Q = "0001045810-26-000075"
FACTS = ROOT / "tests" / "fixtures" / "companyfacts" / "nvda_10q_mix.json"
TTM_FACTS = ROOT / "tests" / "fixtures" / "companyfacts" / "nvda_10q_ttm.json"


def _amount(value: str, unit: str, end: str = "2026-01-25") -> Amount:
    return Amount(Decimal(value), unit, "https://www.sec.gov/Archives/edgar/data/1/x", "X", end)


def _page(filing, history=None) -> str:
    explained = explain_filing(filing)
    return result_page(
        explained,
        form=filing.form,
        period=filing.period_end or "",
        filed="2026-08-26",
        url=filing.url,
        company=filing.filer,
        filing=filing,
        history=history,
    )


def test_10q_valuation_uses_the_annual_10k_not_one_quarter():
    filing = load_directory(PINNED / NVDA_Q)
    history = merge_companyfacts(
        history_from_filing(filing),
        json.loads(FACTS.read_text(encoding="utf-8")),
        cik=filing.cik,
    )
    page = _page(filing, history)
    blob = re.search(r'id="price-inputs">(.*?)</script>', page)
    assert blob is not None
    data = json.loads(blob.group(1).replace("&quot;", '"'))
    assert data["eps"] != "2.46"
    assert Decimal(data["eps"]) == Decimal("4.90")
    assert "FY2026" in data["fy"]
    assert "10-K" in data["fy"] or "10-K" in page
    assert Decimal(data["revenue"]) == Decimal("215938")
    quarter_only = history_from_filing(filing)
    bare = render_report(quarter_only, company=filing.filer, filing_url=filing.url)
    assert "full-year" in bare.casefold() or "full year" in bare.casefold()
    bare_blob = re.search(r'id="price-inputs">(.*?)</script>', bare)
    assert bare_blob is not None
    bare_data = json.loads(bare_blob.group(1).replace("&quot;", '"'))
    assert bare_data.get("annual") is False
    assert "2.46" not in bare_data.get("eps", "")


def test_companyfacts_merge_keeps_annual_rows_and_the_latest_filed_values():
    filing = load_directory(PINNED / NVDA_Q)
    history = history_from_filing(filing)
    assert any(row.fy.startswith("Quarter") for row in history.years)
    merged = merge_companyfacts(
        history,
        json.loads(FACTS.read_text(encoding="utf-8")),
        cik=filing.cik,
    )
    labels = [row.fy for row in merged.years]
    assert labels
    assert all(label.startswith("FY") for label in labels)
    assert "Quarter ended 2026-07-26" not in labels
    by_end = {row.period_end: row for row in merged.years}
    fy2026 = by_end["2026-01-25"]
    assert fy2026.revenue is not None
    assert fy2026.revenue.value == Decimal("215938")
    assert fy2026.net_income is not None
    assert fy2026.net_income.value == Decimal("120067")
    fy2024 = by_end["2024-01-28"]
    assert fy2024.diluted_eps is not None
    assert fy2024.diluted_eps.value == Decimal("1.19")
    assert fy2024.diluted_eps.value != Decimal("11.93")
    page = _page(filing, merged)
    assert "$215,938 million" in page
    assert "$120,067 million" in page
    assert "Quarter ended" in page
    assert "annual reports" in page
    assert "Sales for the year" in page
    assert "$215,938 million" in page
    summary = " ".join(summary_for(merged).positive + summary_for(merged).pressure)
    assert "Quarter ended" not in summary
    assert "over 4 years" not in summary or "FY" in summary


def test_share_counts_normalize_across_units_before_the_change():
    early = YearRow(
        period_end="2024-01-28",
        fy="FY2024",
        source_url="https://www.sec.gov/",
        revenue=_amount("100", "USD millions", "2024-01-28"),
        diluted_shares=_amount("24940000000", "shares", "2024-01-28"),
    )
    late = YearRow(
        period_end="2026-01-25",
        fy="FY2026",
        source_url="https://www.sec.gov/",
        revenue=_amount("200", "USD millions"),
        diluted_shares=_amount("24285", "shares millions"),
    )
    history = History(years=[early, late], form="10-K", filing_url="https://www.sec.gov/")
    from white_cliff.history import normalize_history

    fixed = normalize_history(history)
    assert fixed.years[0].diluted_shares.unit == "shares"
    assert fixed.years[1].diluted_shares.unit == "shares"
    assert fixed.years[1].diluted_shares.value == Decimal("24285000000")
    text = " ".join(summary_for(fixed).positive)
    assert "share count declined 100" not in text
    assert "billion shares" in text or "million shares" in text
    thousands = YearRow(
        period_end="2026-09-26",
        fy="FY2026",
        source_url="https://www.sec.gov/",
        diluted_shares=_amount("14720306", "shares thousands", "2026-09-26"),
        period_end_shares=_amount("14532259", "shares thousands", "2026-09-26"),
    )
    shown = render_report(
        normalize_history(History(years=[thousands], form="10-K")),
        company="Apple",
        filing_url="https://www.sec.gov/",
    )
    assert "14.72 billion shares" in shown
    assert "14,720,306 shares" not in shown


def test_narrative_drops_personal_data_from_business_and_risks():
    raw = (
        "Item 1. Business. The company designs graphics processors for data centers and games. "
        "The founder lives at 742 Evergreen Terrace and can be reached for product questions. "
        "Customers include cloud operators that buy accelerated computing systems each year. "
        "Item 1A. Risk Factors. Supply can tighten when a supplier delays a delivery date. "
        "A bank account number 123456789012 appears in an internal note about payroll. "
        "Export rules can limit sales of advanced chips into some countries. "
        "Demand can fall if customers delay large data center orders. "
        "Item 1B. Unresolved Staff Comments. None."
    )
    business = business_description(raw, "Example")
    risks = key_risks(raw)
    joined = business + " " + " ".join(risks)
    assert "742 Evergreen Terrace" not in joined
    assert "123456789012" not in joined
    assert "graphics processors" in business
    assert any("Supply can tighten" in item for item in risks)


def test_key_risks_stay_within_three_quotes():
    sentences = " ".join(
        f"Risk sentence number {index} describes a factor that can affect sales and costs."
        for index in range(1, 7)
    )
    raw = f"Item 1A. Risk Factors. {sentences} Item 1B. Unresolved Staff Comments."
    risks = key_risks(raw)
    assert len(risks) <= 3
    filing = load_directory(PINNED / "0000320193-26-000026")
    page = _page(filing)
    section = page.split('<section id="risks">', 1)[1].split("</section>", 1)[0]
    assert section.count("<li>") <= 3
    assert section.count("Item 1A on sec.gov") <= 3


def test_valuation_copy_handles_missing_income_negative_cash_and_units():
    missing = valuation_for(
        price=Decimal("10"),
        diluted_eps=Decimal("2"),
        period_end_shares=Decimal("100"),
        fcf=Decimal("5"),
        revenue=Decimal("20"),
        fy="FY2026",
        net_income=None,
    )
    assert "$0 million" not in missing.pe_note
    assert "Net income was  in" not in missing.pe_note
    negative = valuation_for(
        price=Decimal("10"),
        diluted_eps=Decimal("2"),
        period_end_shares=Decimal("100"),
        fcf=Decimal("-123"),
        revenue=Decimal("20"),
        fy="FY2026",
        net_income=Decimal("4"),
        money_unit="USD millions",
    )
    assert "−$123 million" in negative.pfcf_note
    assert "$-123" not in negative.pfcf_note
    filing = load_directory(PINNED / "0000320193-26-000026")
    page = _page(filing)
    assert "Item 1 on sec.gov" in page
    assert "trillion" in page or "billion" in page
    assert "rev*1000000" not in page
    assert "fcf*1000000" not in page
    home = search_page("token")
    assert "--pill-bg" in home
    assert ".examples button" in home


def test_failed_companyfacts_merge_leaves_a_note():
    from white_cliff.desktop import _history_for

    filing = load_directory(PINNED / NVDA_Q)
    history = _history_for(filing, {"facts": "broken"})
    assert history.facts_note
    page = render_report(history, company=filing.filer, filing_url=filing.url)
    assert history.facts_note in page


def test_ttm_uses_latest_10k_plus_current_ytd_minus_prior_ytd():
    filing = load_directory(PINNED / NVDA_Q)
    history = merge_companyfacts(
        history_from_filing(filing),
        json.loads(TTM_FACTS.read_text(encoding="utf-8")),
        cik=filing.cik,
    )
    assert history.ttm is not None
    assert history.ttm.revenue is not None
    assert history.ttm.net_income is not None
    assert history.ttm.diluted_eps is not None
    assert history.ttm.revenue.value == Decimal("302970")
    assert history.ttm.net_income.value == Decimal("192880")
    assert history.ttm.diluted_eps.value == Decimal("7.91")
    assert history.ttm.revenue.value != Decimal("350686")
    page = _page(filing, history)
    blob = re.search(r'id="price-inputs">(.*?)</script>', page)
    assert blob is not None
    data = json.loads(blob.group(1))
    assert Decimal(data["eps"]) == Decimal("7.91")
    assert Decimal(data["revenue"]) == Decimal("302970")
    assert "trailing four quarters" in data["fy"]


def test_valuation_json_parses_without_html_entities():
    filing = load_directory(PINNED / "0000320193-26-000026")
    page = _page(filing)
    blob = re.search(r'id="price-inputs">(.*?)</script>', page)
    assert blob is not None
    assert "&quot;" not in blob.group(1)
    assert "<" not in blob.group(1)
    data = json.loads(blob.group(1))
    assert data["eps"] == "8.98"
    assert data["annual"] is True


def test_share_price_calculator_shows_path_a_ratios(tmp_path):
    from tests.test_desktop_app import _chrome_binary, _chrome_page, _eval
    from white_cliff.valuation import PRICE_LABEL

    binary = _chrome_binary()
    if binary is None:
        pytest.skip("chrome is not installed")
    filing = load_directory(PINNED / "0000320193-26-000026")
    html_path = tmp_path / "result.html"
    html_path.write_text(_page(filing), encoding="utf-8")
    chrome, stderr_file, page = _chrome_page(binary, tmp_path / "profile", tmp_path / "chrome.txt")
    try:
        page.call("Page.enable")
        page.call("Runtime.enable")
        page.call("Page.navigate", {"url": html_path.as_uri()})
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if _eval(page, "document.getElementById('share-price') !== null"):
                break
            time.sleep(0.05)
        shown = _eval(
            page,
            """(() => {
              const box = document.getElementById('share-price');
              const out = document.getElementById('price-out');
              box.value = '100';
              box.dispatchEvent(new Event('input', {bubbles: true}));
              const text = out ? out.innerText : '';
              return {
                hidden: out ? out.hidden : true,
                text,
                label: document.body.innerText.includes(%s)
              };
            })()"""
            % json.dumps(PRICE_LABEL),
        )
    finally:
        page.close()
        chrome.kill()
        chrome.wait(timeout=5)
        if not stderr_file.closed:
            stderr_file.close()
    assert shown["hidden"] is False
    assert "Market cap" in shown["text"] or "Market Cap" in shown["text"]
    assert "P/E" in shown["text"]
    assert "P/FCF" in shown["text"]
    assert "Price/Sales" in shown["text"]
    assert shown["label"] is True
    assert PRICE_LABEL in _page(filing)


def test_10q_snapshot_calls_the_filing_a_quarterly_report():
    filing = load_directory(PINNED / NVDA_Q)
    page = _page(filing)
    snapshot = page.split('id="snapshot"', 1)[1].split("</section>", 1)[0]
    assert "Quarter ended" in snapshot
    assert "quarterly report" in snapshot
    assert "figures below come from that annual report" not in snapshot
    apple = load_directory(PINNED / "0000320193-26-000026")
    annual = _page(apple)
    annual_snap = annual.split('id="snapshot"', 1)[1].split("</section>", 1)[0]
    if "figures below come from that" in annual_snap:
        assert "annual report" in annual_snap
        assert "quarterly report" not in annual_snap


def test_missing_older_diluted_eps_says_not_available():
    early = YearRow(
        period_end="2022-01-30",
        fy="FY2022",
        source_url="https://www.sec.gov/",
        revenue=_amount("26914", "USD millions", "2022-01-30"),
        net_income=_amount("9752", "USD millions", "2022-01-30"),
        diluted_eps=None,
    )
    late = YearRow(
        period_end="2023-01-29",
        fy="FY2023",
        source_url="https://www.sec.gov/",
        revenue=_amount("26974", "USD millions", "2023-01-29"),
        net_income=_amount("4368", "USD millions", "2023-01-29"),
        diluted_eps=_amount("0.17", "USD/shares", "2023-01-29"),
    )
    page = render_report(
        History(years=[early, late], form="10-K", filing_url="https://www.sec.gov/"),
        company="NVIDIA",
        filing_url="https://www.sec.gov/",
    )
    assert "FY2022" in page
    assert "not available" in page
    assert "FY2022" in page.split("not available", 1)[0][-80:] or "Diluted EPS" in page
    growth = page.split('id="growth"', 1)[1].split('id="profit"', 1)[0]
    assert "FY2022" in growth
    assert "not available" in growth
    assert "0.17" in growth
