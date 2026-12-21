"""Direct-labeled inline SVG charts. No script library."""

from __future__ import annotations

import html
from decimal import Decimal

from white_cliff.history import History, YearRow, _usd_millions, href_has_offsets


def _label(year) -> str:
    return html.escape(year.fy)


def _fy_key(year: YearRow) -> str:
    cleaned = "".join(char.lower() if char.isalnum() else "-" for char in year.fy)
    return cleaned.strip("-") or "year"


def _figure(amount, shown: str) -> str:
    text = html.escape(shown)
    if amount is None:
        return text
    href = getattr(amount, "href", "") or ""
    if getattr(amount, "concept", "") == "FreeCashFlow" or not href_has_offsets(href):
        return text
    return f'<a class="figure" href="{html.escape(href, quote=True)}">{text}</a>'


def _calc(calc_id: str, shown: str) -> str:
    return f'<a href="#{html.escape(calc_id, quote=True)}">{html.escape(shown)}</a>'


def bar_chart(history: History) -> str:
    years = history.years
    if not years:
        return ""
    series = []
    for year in years:
        series.append(
            (
                year.fy,
                _usd_millions(year.revenue) or Decimal("0"),
                _usd_millions(year.net_income) or Decimal("0"),
                _usd_millions(year.fcf) or Decimal("0"),
            )
        )
    peak = max((max(abs(a), abs(b), abs(c)) for _fy, a, b, c in series), default=Decimal("1"))
    if peak == 0:
        peak = Decimal("1")
    width = 680
    height = 220
    group = width / max(len(series), 1)
    parts = [
        f'<svg class="chart-svg" viewBox="0 0 {width} {height}" role="img" '
        f'aria-label="Revenue, net income, and free cash flow by year">'
    ]
    colors = ("#0a4b8f", "#4b6b8a", "#8c9baa")
    names = ("Revenue", "Net income", "Free cash flow")
    for index, (fy, rev, ni, fcf) in enumerate(series):
        base = index * group + 12
        for offset, value in enumerate((rev, ni, fcf)):
            bar_h = float(abs(value) / peak * Decimal("140"))
            x = base + offset * 18
            y = 160 - bar_h
            parts.append(
                f'<rect x="{x:.1f}" y="{y:.1f}" width="16" height="{bar_h:.1f}" '
                f'fill="{colors[offset]}"></rect>'
            )
    parts.append("</svg>")
    labels = ['<p class="chart-legend">Revenue · Net income · Free cash flow</p><ul class="chart-labels">']
    by_fy = {year.fy: year for year in years}
    for fy, rev, ni, fcf in series:
        year = by_fy[fy]
        fcf_shown = f"{fcf:,.0f}"
        fcf_html = (
            _calc(f"calc-fcf-{_fy_key(year)}", fcf_shown) if year.fcf is not None else html.escape(fcf_shown)
        )
        labels.append(
            f"<li>{html.escape(fy)}: Revenue {_figure(year.revenue, f'{rev:,.0f}')}; "
            f"Net income {_figure(year.net_income, f'{ni:,.0f}')}; "
            f"Free cash flow {fcf_html}</li>"
        )
    labels.append("</ul>")
    _ = names
    return "".join(parts) + "".join(labels)


def line_chart(history: History) -> str:
    years = history.years
    if not years:
        return ""
    width = 680
    height = 220
    parts = [
        f'<svg class="chart-svg" viewBox="0 0 {width} {height}" role="img" '
        f'aria-label="Gross, operating, and net margin by year">'
    ]
    colors = ("#0a4b8f", "#4b6b8a", "#8c9baa")
    labels = ("Gross margin", "Operating margin", "Net margin")

    def margin(part, revenue):
        top = _usd_millions(revenue)
        piece = _usd_millions(part)
        if top is None or piece is None or top == 0:
            return None
        return piece / top * Decimal("100")

    points = []
    for year in years:
        points.append(
            (
                year.fy,
                margin(year.gross_profit, year.revenue),
                margin(year.operating_income, year.revenue),
                margin(year.net_income, year.revenue),
            )
        )
    vals = [item for row in points for item in row[1:] if item is not None]
    peak = max(vals) if vals else Decimal("1")
    floor = min(vals) if vals else Decimal("0")
    span = peak - floor if peak != floor else Decimal("1")
    step = (width - 40) / max(len(points) - 1, 1)
    for series_i in range(3):
        coords = []
        for index, row in enumerate(points):
            value = row[series_i + 1]
            if value is None:
                continue
            x = 20 + index * step
            y = 180 - float((value - floor) / span * Decimal("140"))
            coords.append((x, y, value, row[0]))
        if len(coords) >= 2:
            path = " ".join(
                f"{'M' if i == 0 else 'L'}{x:.1f},{y:.1f}" for i, (x, y, _v, _fy) in enumerate(coords)
            )
            parts.append(
                f'<path d="{path}" fill="none" stroke="{colors[series_i]}" stroke-width="2"></path>'
            )
        for x, y, value, fy in coords:
            parts.append(
                f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3" fill="{colors[series_i]}"></circle>'
            )
    parts.append("</svg>")
    legend = ['<p class="chart-legend">Gross margin · Operating margin · Net margin</p><ul class="chart-labels">']
    by_fy = {year.fy: year for year in years}
    for fy, gross, operating, net in points:
        year = by_fy[fy]
        bits = [html.escape(fy)]
        if gross is not None:
            bits.append(
                "Gross margin "
                + _calc(f"calc-gross-profit-margin-{_fy_key(year)}", f"{gross:.1f}%")
            )
        if operating is not None:
            bits.append(
                "Operating margin "
                + _calc(f"calc-operating-income-margin-{_fy_key(year)}", f"{operating:.1f}%")
            )
        if net is not None:
            bits.append(
                "Net margin "
                + _calc(f"calc-net-income-margin-{_fy_key(year)}", f"{net:.1f}%")
            )
        legend.append("<li>" + "; ".join(bits) + "</li>")
    legend.append("</ul>")
    _ = labels
    return "".join(parts) + "".join(legend)


def debt_chart(history: History) -> str:
    latest = history.latest
    if latest is None:
        return ""
    cash = _usd_millions(latest.cash) or Decimal("0")
    debt = _usd_millions(latest.debt) or Decimal("0")
    peak = max(cash, debt, Decimal("1"))
    cash_w = float(cash / peak * Decimal("400"))
    debt_w = float(debt / peak * Decimal("400"))
    return (
        '<svg class="chart-svg" viewBox="0 0 680 120" role="img" '
        'aria-label="Cash compared with long-term debt">'
        f'<rect x="12" y="14" width="{cash_w:.1f}" height="18" fill="#0a4b8f"></rect>'
        f'<rect x="12" y="54" width="{debt_w:.1f}" height="18" fill="#4b6b8a"></rect>'
        "</svg>"
        f'<p class="chart-legend">Cash and cash equivalents {_figure(latest.cash, f"{cash:,.0f}")}; '
        f'Long-term debt {_figure(latest.debt, f"{debt:,.0f}")}</p>'
    )
