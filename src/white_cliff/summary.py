"""Deterministic summary bullets from the annual history. No verdict words."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

from white_cliff.history import History, YearRow, _usd_millions, raw_shares, shown_shares


@dataclass(frozen=True)
class Summary:
    positive: tuple[str, ...]
    pressure: tuple[str, ...]
    questions: tuple[str, ...]


def _pct(current: Decimal, prior: Decimal) -> Decimal | None:
    if prior == 0:
        return None
    return ((current - prior) / abs(prior) * Decimal("100")).quantize(
        Decimal("0.1"), rounding=ROUND_HALF_UP
    )


def _cagr(start: Decimal, end: Decimal, years: int) -> Decimal | None:
    if start <= 0 or end <= 0 or years <= 0:
        return None
    ratio = end / start
    # Integer root via decimal power.
    growth = (ratio ** (Decimal("1") / Decimal(years)) - Decimal("1")) * Decimal("100")
    return growth.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def _money(amount) -> str:
    if amount is None:
        return ""
    value = _usd_millions(amount)
    if value is None:
        value = amount.value
    sign = "−" if value < 0 else ""
    return f"{sign}${abs(value):,.0f} million"


def _margin(part, revenue) -> Decimal | None:
    top = _usd_millions(revenue)
    piece = _usd_millions(part)
    if top is None or piece is None or top == 0:
        return None
    return (piece / top * Decimal("100")).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def summary_for(history: History) -> Summary:
    annual = [year for year in history.years if year.fy.startswith("FY")]
    years = annual or history.years
    positive: list[str] = []
    pressure: list[str] = []
    if len(years) >= 2:
        latest = years[-1]
        prior = years[-2]
        first = years[0]
        n = len(years) - 1
        rev_now = _usd_millions(latest.revenue)
        rev_then = _usd_millions(prior.revenue)
        if rev_now is not None and rev_then is not None:
            yoy = _pct(rev_now, rev_then)
            if yoy is not None and yoy > Decimal("2"):
                start_rev = _usd_millions(first.revenue)
                cagr = _cagr(start_rev, rev_now, n) if start_rev is not None else None
                cagr_text = f"{cagr}%" if cagr is not None else "the years shown"
                positive.append(
                    f"Revenue rose {yoy}% in {latest.fy} to {_money(latest.revenue)}, "
                    f"averaging {cagr_text}/yr from {first.fy} to {latest.fy}."
                )
            if yoy is not None and yoy < Decimal("-2"):
                pressure.append(f"Revenue declined {abs(yoy)}% in {latest.fy}.")
        m_end = _margin(latest.operating_income, latest.revenue)
        m_start = _margin(first.operating_income, first.revenue)
        if m_end is not None and m_start is not None:
            delta = (m_end - m_start).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
            if delta > Decimal("0.5"):
                positive.append(
                    f"Operating margin expanded by {delta} percentage points over {n} years, "
                    f"from {m_start}% in {first.fy} to {m_end}% in {latest.fy}."
                )
            if (m_start - m_end) > Decimal("0.5"):
                pressure.append(
                    f"Operating margin fell from {m_start}% to {m_end}%."
                )
        fcf = _usd_millions(latest.fcf)
        ni = _usd_millions(latest.net_income)
        if fcf is not None and ni is not None and fcf > 0 and fcf > ni:
            prior_fcf = _usd_millions(prior.fcf)
            yoy = _pct(fcf, prior_fcf) if prior_fcf is not None else None
            yoy_text = f"{yoy}% YoY" if yoy is not None else "year over year"
            positive.append(
                f"Free cash flow was positive at {_money(latest.fcf)} ({yoy_text}) "
                f"and exceeded reported net income ({_money(latest.net_income)})."
            )
        s_end = raw_shares(latest.diluted_shares)
        s_start = raw_shares(first.diluted_shares)
        if s_end is not None and s_start is not None and s_start != 0:
            change = _pct(s_end, s_start)
            if change is not None and change < Decimal("-1"):
                positive.append(
                    f"Diluted average share count declined {abs(change)}% over {n} years "
                    f"(from {shown_shares(first.diluted_shares)} to {shown_shares(latest.diluted_shares)})."
                )
        cash = _usd_millions(latest.cash)
        debt = _usd_millions(latest.debt)
        if cash is not None and debt is not None and debt > cash:
            gap = debt - cash
            pressure.append(
                f"Long-term debt ({_money(latest.debt)}, including current maturities) "
                f"exceeds cash and cash equivalents ({_money(latest.cash)}) by ${gap:,.0f} million."
            )
        ca = latest.current_assets.value if latest.current_assets else None
        cl = latest.current_liabilities.value if latest.current_liabilities else None
        if ca is not None and cl is not None and cl != 0:
            ratio = (ca / cl).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if ratio < Decimal("1.25"):
                pressure.append(
                    f"Current assets ({_money(latest.current_assets)}) equal {ratio}x "
                    f"current liabilities ({_money(latest.current_liabilities)})."
                )
    questions = (
        "How did segment mix change in the latest Form 10-K segment note?",
        "What debt maturities and interest rates does the latest Form 10-K debt footnote list?",
        "What marketable securities and other liquid reserves does the latest Form 10-K balance sheet show?",
    )
    return Summary(tuple(positive), tuple(pressure), questions)
