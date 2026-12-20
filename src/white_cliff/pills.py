"""Neutral arithmetic pills. Each label is a threshold on a computed change."""

from __future__ import annotations

from decimal import Decimal


def growth_pill(change_pct: Decimal) -> str:
    if change_pct > Decimal("2"):
        return "Growing"
    if change_pct < Decimal("-2"):
        return "Shrinking"
    return "Flat"


def margin_pill(change_pp: Decimal, *, years: int) -> tuple[str, str]:
    """Margin direction. The caller passes a multi-year annualized change, or YoY."""
    basis = "multi-year" if years >= 2 else "YoY"
    if change_pp > Decimal("0.5"):
        return "Growing", basis
    if change_pp < Decimal("-0.5"):
        return "Shrinking", basis
    return "Flat", basis


def debt_equity_pill(change_pct: Decimal) -> str:
    if change_pct > Decimal("2"):
        return "Rising"
    if change_pct < Decimal("-2"):
        return "Falling"
    return "Flat"


def sign_pill(value: Decimal) -> str:
    if value > 0:
        return "Positive"
    if value < 0:
        return "Negative"
    return "Zero"


def share_pill(change_pct: Decimal) -> str:
    if change_pct < Decimal("-1"):
        return "Share count down"
    if change_pct > Decimal("1"):
        return "Share count up"
    return "Flat"


def cash_debt_pill(cash: Decimal, debt: Decimal) -> str:
    if cash >= debt:
        return "Net cash"
    return "Net debt"
