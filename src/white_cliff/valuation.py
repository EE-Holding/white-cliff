"""Path A ratios from a share price the reader typed. Not a live quote."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

PRICE_LABEL = (
    "Calculated from the price you entered; not a live quote or valuation opinion."
)
NEGATIVE_EARNINGS = (
    "Net income was {ni} in {fy}, so Price-to-Earnings (P/E) is not meaningful "
    "and is not calculated. Price-to-Sales and cash-flow figures remain available below."
)
NEGATIVE_FCF = (
    "Free cash flow was {fcf} in {fy}, so Price per $1 of free cash flow (P/FCF) "
    "is not meaningful and is not calculated."
)


@dataclass(frozen=True)
class Valuation:
    market_cap: Decimal | None
    pe: Decimal | None
    pfcf: Decimal | None
    price_sales: Decimal | None
    pe_note: str
    pfcf_note: str


def _ratio(numer: Decimal, denom: Decimal) -> Decimal | None:
    if denom == 0:
        return None
    return (numer / denom).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def valuation_for(
    *,
    price: Decimal,
    diluted_eps: Decimal | None,
    period_end_shares: Decimal | None,
    fcf: Decimal | None,
    revenue: Decimal | None,
    fy: str,
    net_income: Decimal | None,
    shares_unit: str = "shares",
    money_unit: str = "USD millions",
) -> Valuation:
    shares = period_end_shares
    if shares is not None and "thousand" in shares_unit:
        shares = shares * Decimal("1000")
    elif shares is not None and "million" in shares_unit:
        shares = shares * Decimal("1000000")
    market = price * shares if shares is not None and price > 0 else None
    pe = None
    pe_note = ""
    if diluted_eps is None or diluted_eps <= 0 or (net_income is not None and net_income <= 0):
        if net_income is None:
            pe_note = (
                f"Net income was not tagged in {fy}, so Price-to-Earnings (P/E) "
                "is not calculated."
            )
        else:
            shown = (
                f"−${abs(net_income):,.0f} million"
                if net_income < 0
                else f"${net_income:,.0f} million"
            )
            pe_note = NEGATIVE_EARNINGS.format(ni=shown, fy=fy)
    elif price > 0:
        pe = _ratio(price, diluted_eps)
    pfcf = None
    pfcf_note = ""
    money_fcf = fcf
    if money_fcf is not None:
        unit = money_unit.lower()
        if "billion" in unit:
            money_fcf = money_fcf * Decimal("1000000000")
        elif "million" in unit:
            money_fcf = money_fcf * Decimal("1000000")
        elif "thousand" in unit:
            money_fcf = money_fcf * Decimal("1000")
    if fcf is None or fcf <= 0:
        if fcf is None:
            shown = "not tagged"
        elif fcf < 0:
            shown = f"−${abs(fcf):,.0f} million"
        else:
            shown = f"${fcf:,.0f} million"
        pfcf_note = NEGATIVE_FCF.format(fcf=shown, fy=fy)
    elif market is not None and money_fcf:
        pfcf = _ratio(market, money_fcf)
    sales = None
    money_rev = revenue
    if money_rev is not None:
        unit = money_unit.lower()
        if "billion" in unit:
            money_rev = money_rev * Decimal("1000000000")
        elif "million" in unit:
            money_rev = money_rev * Decimal("1000000")
        elif "thousand" in unit:
            money_rev = money_rev * Decimal("1000")
    if market is not None and money_rev:
        sales = _ratio(market, money_rev)
    return Valuation(market, pe, pfcf, sales, pe_note, pfcf_note)
