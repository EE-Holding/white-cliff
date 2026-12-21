"""Five-pillar HTML report for one company."""

from __future__ import annotations

import html
import json
from decimal import Decimal, ROUND_HALF_UP

from white_cliff.charts import bar_chart, debt_chart, line_chart
from white_cliff.disclaimer import ISSUE_URL
from white_cliff.history import (
    History,
    YearRow,
    _usd_millions,
    href_has_offsets,
    raw_shares,
    raw_usd,
    shown_shares,
)
from white_cliff.narrative import business_description, key_risks
from white_cliff.pills import (
    cash_debt_pill,
    debt_equity_pill,
    growth_pill,
    margin_pill,
    share_pill,
    sign_pill,
)
from white_cliff.summary import summary_for
from white_cliff.valuation import PRICE_LABEL

_HOW = "How we got this"


def _fy_key(year: YearRow | None) -> str:
    if year is None:
        return "year"
    return re_fy(year.fy)


def re_fy(label: str) -> str:
    cleaned = "".join(char.lower() if char.isalnum() else "-" for char in label)
    return cleaned.strip("-") or "year"


def _calc_id(kind: str, year: YearRow | None = None) -> str:
    if year is None:
        return f"calc-{kind}"
    return f"calc-{kind}-{_fy_key(year)}"


def _calc_link(calc_id: str, text: str) -> str:
    return f'<a href="#{html.escape(calc_id, quote=True)}">{html.escape(text)}</a>'


def _verified(amount) -> bool:
    return amount is not None and href_has_offsets(getattr(amount, "href", "") or "")


def _link(amount, text: str | None = None) -> str:
    if amount is None:
        return "not tagged in the years read"
    shown = text if text is not None else _shown(amount)
    if amount.concept == "FreeCashFlow" or not _verified(amount):
        return html.escape(shown)
    href = html.escape(amount.href, quote=True)
    return f'<a class="figure" href="{href}">{html.escape(shown)}</a>'


def _fcf_link(year: YearRow | None) -> str:
    if year is None or year.fcf is None:
        return "not calculated"
    return _calc_link(_calc_id("fcf", year), _shown_fcf(year))


def _shown(amount) -> str:
    from white_cliff.present import shown_amount

    unit = amount.unit
    if unit.lower().startswith("shares"):
        return shown_shares(amount)
    raw = f"{amount.value} {unit}"
    return shown_amount(raw)


def _pct(current: Decimal, prior: Decimal) -> Decimal | None:
    if prior == 0:
        return None
    return ((current - prior) / abs(prior) * Decimal("100")).quantize(
        Decimal("0.1"), rounding=ROUND_HALF_UP
    )


def _cagr(start: Decimal, end: Decimal, years: int) -> Decimal | None:
    if start <= 0 or years <= 0 or end <= 0:
        return None
    growth = (end / start) ** (Decimal("1") / Decimal(years)) - Decimal("1")
    return (growth * Decimal("100")).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def _margin(part, revenue) -> Decimal | None:
    top = _usd_millions(revenue)
    piece = _usd_millions(part)
    if top is None or piece is None or top == 0:
        return None
    return (piece / top * Decimal("100")).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def _pill(label: str, basis: str) -> str:
    return (
        f'<span class="pill">{html.escape(label)}</span>'
        f'<span class="basis">{html.escape(basis)}</span>'
    )


def _how(formula: str, inputs: str, href: str = "", calc_id: str = "") -> str:
    source = ""
    if href and href_has_offsets(href):
        link = html.escape(href, quote=True)
        source = f'<p><a href="{link}">Source on sec.gov</a></p>'
    block = (
        f'<details class="how"><summary>{_HOW}</summary>'
        f"<p>Formula: {html.escape(formula)}</p>"
        f"<p>Inputs: {inputs}</p>"
        f"{source}"
        "</details>"
    )
    if calc_id:
        return f'<div id="{html.escape(calc_id, quote=True)}">{block}</div>'
    return block


def _calc_note(calc_id: str, formula: str, inputs: str) -> str:
    ident = html.escape(calc_id, quote=True)
    return (
        f'<p class="calc" id="{ident}">{_HOW}. '
        f"Formula: {html.escape(formula)}. Inputs: {inputs}.</p>"
    )


def _metric(plain: str, term: str, subtitle: str, value_html: str, pill_html: str, how: str) -> str:
    return (
        '<article class="metric">'
        f'<h3>{html.escape(plain)} ({html.escape(term)})</h3>'
        f'<p class="subtitle">{html.escape(subtitle)}</p>'
        f'<p class="big">{value_html} {pill_html}</p>'
        f"{how}"
        "</article>"
    )


def _short_note(history: History) -> str:
    annual = [year for year in history.years if year.fy.startswith("FY")]
    if history.form == "10-Q" and not annual:
        return (
            '<p class="note">This page shows figures from the latest Form 10-Q on sec.gov. '
            "Charts and growth rates use the quarterly periods in that filing.</p>"
        )
    n = len(annual) if annual else len(history.years)
    years = annual or history.years
    if n >= 5 or n == 0:
        return ""
    start = years[0].fy
    end = years[-1].fy
    return (
        f'<p class="note">Only {n} annual reports ({start}–{end}) are available on sec.gov '
        f"for this company. Charts and growth rates show all {n} available years.</p>"
    )


def render_report(history: History, *, company: str, filing_url: str) -> str:
    latest = history.latest
    summary = summary_for(history)
    name = company or history.company or "This company"
    description = business_description(history.filing_text, name, history.form)
    source = filing_url or history.filing_url
    parts: list[str] = []
    parts.append('<section class="snapshot" id="snapshot">')
    parts.append("<h2>Company Snapshot</h2>")
    parts.append(f'<p class="business">{html.escape(description)}</p>')
    parts.append(
        f'<p><a href="{html.escape(source, quote=True)}">Item 1 on sec.gov</a></p>'
    )
    parts.append(_short_note(history))
    if history.facts_note:
        parts.append(f'<p class="note">{html.escape(history.facts_note)}</p>')
    snapshot = history.quarter if history.form == "10-Q" and history.quarter else latest
    if snapshot:
        parts.append('<div class="scale">')
        if history.form == "10-Q":
            parts.append(f"<p>{html.escape(snapshot.fy)}</p>")
        parts.append(f"<p>Revenue {_link(snapshot.revenue)}</p>")
        parts.append(f"<p>Net income {_link(snapshot.net_income)}</p>")
        parts.append(f"<p>Free cash flow {_fcf_link(snapshot)}</p>")
        parts.append(
            f"<p>Cash vs. total debt {_link(snapshot.cash)} vs {_link(snapshot.debt)}</p>"
        )
        if snapshot.period_end_shares:
            parts.append(
                f'<p class="big">Shares at period end {_link(snapshot.period_end_shares)}</p>'
            )
        parts.append("</div>")
    parts.append("</section>")

    parts.append('<section id="summary">')
    parts.append("<h2>Summary of the numbers</h2>")
    parts.append("<h3>Positive trends in the numbers</h3>")
    if summary.positive:
        parts.append("<ul>" + "".join(f"<li>{item}</li>" for item in _linked_summary(history, summary.positive)) + "</ul>")
    else:
        parts.append("<p>No positive-trend rule matched the years read.</p>")
    parts.append("<h3>Pressure points in the numbers</h3>")
    if summary.pressure:
        parts.append("<ul>" + "".join(f"<li>{item}</li>" for item in _linked_summary(history, summary.pressure)) + "</ul>")
    else:
        parts.append("<p>No pressure-point rule matched the years read.</p>")
    parts.append("<h3>Questions to check yourself</h3>")
    parts.append("<ol>")
    href = html.escape(source, quote=True)
    for question in summary.questions:
        parts.append(
            f'<li>{html.escape(question)} <a href="{href}">Latest Form 10-K on sec.gov</a></li>'
        )
    parts.append("</ol></section>")

    parts.append(_pillar_growth(history))
    parts.append(_pillar_profit(history))
    parts.append(_pillar_cash(history))
    parts.append(_pillar_strength(history))
    parts.append(_pillar_value(history, name))

    parts.append('<section id="risks"><h2>Key Business Risks (from latest 10-K)</h2><ul>')
    for risk in key_risks(history.filing_text):
        parts.append(
            f'<li>{html.escape(risk)} <a href="{href}">Item 1A on sec.gov</a></li>'
        )
    parts.append("</ul></section>")
    parts.append(_derivations(history))
    issue = html.escape(ISSUE_URL, quote=True)
    parts.append(
        f'<footer class="report-foot"><p><a href="{issue}" target="_blank" rel="noopener">'
        "Report an error</a></p></footer>"
    )
    return "\n".join(parts)


def _pillar_growth(history: History) -> str:
    latest = history.latest
    first = history.years[0] if history.years else None
    prior = history.years[-2] if len(history.years) >= 2 else None
    body = ['<section class="pillar" id="growth"><h2>Growth</h2>']
    if latest and latest.revenue:
        yoy = None
        cagr = None
        pill = ""
        if prior and prior.revenue:
            yoy = _pct(latest.revenue.value, prior.revenue.value)
        n = len(history.years) - 1
        if first and first.revenue and n > 0:
            cagr = _cagr(first.revenue.value, latest.revenue.value, n)
        change = cagr if cagr is not None and n >= 2 else yoy
        basis = "multi-year CAGR" if cagr is not None and n >= 2 else "YoY"
        if change is not None:
            pill = _pill(growth_pill(change), basis)
        yoy_text = (
            f"{_calc_link(_calc_id('yoy-revenue', latest), f'{yoy}%')} YoY"
            if yoy is not None
            else "YoY not available"
        )
        cagr_text = (
            f"{_calc_link(_calc_id('cagr-revenue', latest), f'{cagr}%')} CAGR"
            if cagr is not None
            else "CAGR not available"
        )
        body.append(
            _metric(
                "Sales growth",
                "Revenue",
                (
                    "Sales for the quarter, compared with the same quarter a year earlier."
                    if latest.fy.startswith("Quarter")
                    else "Sales for the year, compared with the prior year and the multi-year rate."
                ),
                _link(latest.revenue),
                pill,
                _how(
                    "YoY = (current − prior) / abs(prior); CAGR uses the first and latest year",
                    f"{_link(latest.revenue)}; {yoy_text}; {cagr_text}",
                    latest.revenue.href,
                    _calc_id("growth-revenue", latest),
                ),
            )
        )
    if latest and (latest.diluted_eps or latest.net_income):
        amount = latest.diluted_eps or latest.net_income
        pill = ""
        eps_inputs = _link(amount)
        if prior and latest.diluted_eps and prior.diluted_eps:
            change = _pct(latest.diluted_eps.value, prior.diluted_eps.value)
            if change is not None:
                pill = _pill(growth_pill(change), "YoY")
                eps_inputs += (
                    f"; {_calc_link(_calc_id('yoy-eps', latest), f'{change}%')} YoY"
                )
        body.append(
            _metric(
                "Profit per share",
                "Diluted EPS",
                "Earnings attributed to each diluted share, with net income as the dollar total.",
                _link(amount) + (f" · Net income {_link(latest.net_income)}" if latest.net_income else ""),
                pill,
                _how(
                    "Diluted EPS as tagged; YoY = (current − prior) / abs(prior)",
                    eps_inputs,
                    amount.href,
                    _calc_id("eps", latest),
                ),
            )
        )
    annual_rows = [year for year in history.years if year.fy.startswith("FY")]
    if annual_rows:
        bits = ['<ul class="eps-years">']
        for year in annual_rows:
            if year.diluted_eps is None:
                shown = "not available"
            else:
                shown = _link(year.diluted_eps)
            bits.append(f"<li>{html.escape(year.fy)}: Diluted EPS {shown}</li>")
        bits.append("</ul>")
        body.append("".join(bits))
    body.append(bar_chart(history))
    body.append("</section>")
    return "\n".join(body)


def _pillar_profit(history: History) -> str:
    latest = history.latest
    first = history.years[0] if history.years else None
    prior = history.years[-2] if len(history.years) >= 2 else None
    body = ['<section class="pillar" id="profit"><h2>Profitability</h2>']
    specs = (
        ("Profit after production costs", "Gross margin", "gross_profit"),
        ("Profit from core operations", "Operating margin", "operating_income"),
        ("Final profit kept", "Net margin", "net_income"),
    )
    years = max(len(history.years) - 1, 1)
    for plain, term, field in specs:
        if not latest:
            continue
        now = _margin(getattr(latest, field), latest.revenue)
        if now is None:
            continue
        start = _margin(getattr(first, field), first.revenue) if first else None
        yoy_base = _margin(getattr(prior, field), prior.revenue) if prior else None
        if start is not None and len(history.years) > 2:
            annual = ((now - start) / Decimal(years)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
            label, basis = margin_pill(annual, years=years)
        elif yoy_base is not None:
            label, basis = margin_pill(now - yoy_base, years=1)
        else:
            label, basis = "Flat", "YoY"
        body.append(
            _metric(
                plain,
                term,
                "This margin is the named profit divided by revenue for the same year.",
                _calc_link(_calc_id(field.replace("_", "-") + "-margin", latest), f"{now}%"),
                _pill(label, basis),
                _how(
                    f"{term} = {field.replace('_', ' ')} / revenue",
                    (
                        f"{_link(getattr(latest, field))} / {_link(latest.revenue)}"
                        f" = {_calc_link(_calc_id(field.replace('_', '-') + '-margin', latest), f'{now}%')}"
                        f" in {latest.fy}; basis {basis}"
                    ),
                    "",
                    _calc_id(field.replace("_", "-") + "-margin", latest),
                ),
            )
        )
    extra = []
    if latest and latest.net_income and latest.equity and latest.equity.value != 0:
        roe = (latest.net_income.value / latest.equity.value * Decimal("100")).quantize(
            Decimal("0.1"), rounding=ROUND_HALF_UP
        )
        extra.append(
            _metric(
                "Profit on equity",
                "ROE",
                "Net income divided by shareholders' equity.",
                _calc_link(_calc_id("roe", latest), f"{roe}%"),
                _pill(sign_pill(roe), "sign"),
                _how(
                    "ROE = net income / equity",
                    f"{_link(latest.net_income)} / {_link(latest.equity)}",
                    "",
                    _calc_id("roe", latest),
                ),
            )
        )
    if extra:
        body.append(
            '<details class="more"><summary>More numbers in this section</summary>'
            + "".join(extra)
            + "</details>"
        )
    else:
        body.append(
            '<details class="more"><summary>More numbers in this section</summary>'
            "<p>Return on equity needs net income and equity for the same year.</p>"
            "</details>"
        )
    body.append(line_chart(history))
    body.append("</section>")
    return "\n".join(body)


def _pillar_cash(history: History) -> str:
    latest = history.latest
    prior = history.years[-2] if len(history.years) >= 2 else None
    body = ['<section class="pillar" id="cash"><h2>Cash Generation</h2>']
    if latest and latest.fcf:
        body.append(
            _metric(
                "Cash left over",
                "Free cash flow",
                "Operating cash flow minus cash spent on property and equipment.",
                _fcf_link(latest),
                _pill(sign_pill(latest.fcf.value), "sign"),
                _how(
                    "Free cash flow = operating cash flow − capital spending",
                    f"OCF {_link(latest.operating_cash_flow)}; capex {_link(latest.capex)}",
                    "",
                    _calc_id("fcf", latest),
                ),
            )
        )
    if latest and latest.operating_cash_flow and latest.net_income and latest.net_income.value != 0:
        conv = (latest.operating_cash_flow.value / latest.net_income.value).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        body.append(
            _metric(
                "Cash vs. reported profit",
                "Cash conversion — OCF vs. Net Income",
                "Operating cash flow divided by net income for the same year.",
                _calc_link(_calc_id("cash-conversion", latest), f"{conv}x"),
                _pill(sign_pill(conv), "sign"),
                _how(
                    "Cash conversion = operating cash flow / net income",
                    f"OCF {_link(latest.operating_cash_flow)}; net income {_link(latest.net_income)}",
                    "",
                    _calc_id("cash-conversion", latest),
                ),
            )
        )
    if latest and latest.diluted_shares:
        pill = ""
        share_inputs = _link(latest.diluted_shares)
        if prior and prior.diluted_shares:
            change = _pct(latest.diluted_shares.value, prior.diluted_shares.value)
            if change is not None:
                pill = _pill(share_pill(change), "YoY")
                share_inputs += (
                    f"; {_calc_link(_calc_id('yoy-shares', latest), f'{change}%')} YoY"
                )
        body.append(
            _metric(
                "Share count trend",
                "Diluted average shares",
                "Average diluted shares used for the year's earnings per share.",
                _link(latest.diluted_shares),
                pill,
                _how(
                    "YoY change in diluted average shares",
                    share_inputs,
                    latest.diluted_shares.href,
                    _calc_id("shares", latest),
                ),
            )
        )
    extra = ""
    if latest and latest.fcf and latest.revenue and latest.revenue.value != 0:
        margin = (latest.fcf.value / latest.revenue.value * Decimal("100")).quantize(
            Decimal("0.1"), rounding=ROUND_HALF_UP
        )
        extra = _metric(
            "Cash left as a share of sales",
            "FCF Margin",
            "Free cash flow divided by revenue.",
            _calc_link(_calc_id("fcf-margin", latest), f"{margin}%"),
            _pill(sign_pill(margin), "sign"),
            _how(
                "FCF margin = free cash flow / revenue",
                f"{_fcf_link(latest)} / {_link(latest.revenue)}",
                "",
                _calc_id("fcf-margin", latest),
            ),
        )
    body.append(
        '<details class="more"><summary>More numbers in this section</summary>'
        + (extra or "<p>Free cash flow margin needs free cash flow and revenue.</p>")
        + "</details>"
    )
    body.append("</section>")
    return "\n".join(body)


def _shown_fcf(year: YearRow) -> str:
    if year.fcf is None:
        return ""
    value = year.fcf.value
    sign = "−" if value < 0 else ""
    return f"{sign}${abs(value):,.0f} million"


def _pillar_strength(history: History) -> str:
    latest = history.latest
    prior = history.years[-2] if len(history.years) >= 2 else None
    body = ['<section class="pillar" id="strength"><h2>Financial Strength (Balance Sheet)</h2>']
    if latest and latest.cash and latest.debt:
        cash = _usd_millions(latest.cash) or Decimal("0")
        debt = _usd_millions(latest.debt) or Decimal("0")
        body.append(
            _metric(
                "Cash vs. long-term debt",
                "Net cash / Net debt",
                "Cash and cash equivalents compared with long-term debt.",
                f"{_link(latest.cash)} vs {_link(latest.debt)}",
                _pill(cash_debt_pill(cash, debt), "Cash ≥ Debt or Debt > Cash"),
                _how(
                    "Net cash when cash ≥ debt; net debt when debt > cash",
                    f"cash {_link(latest.cash)}; debt {_link(latest.debt)}",
                    latest.cash.href,
                ),
            )
        )
    if latest and latest.debt and latest.equity and latest.equity.value != 0:
        ratio = (latest.debt.value / latest.equity.value).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        pill = ""
        if prior and prior.debt and prior.equity and prior.equity.value != 0:
            prior_ratio = prior.debt.value / prior.equity.value
            change = _pct(ratio, prior_ratio)
            if change is not None:
                pill = _pill(debt_equity_pill(change), "YoY")
        body.append(
            _metric(
                "Debt compared to equity",
                "Debt-to-equity",
                "Long-term debt divided by shareholders' equity.",
                _calc_link(_calc_id("debt-equity", latest), f"{ratio}x"),
                pill,
                _how(
                    "Debt-to-equity = long-term debt / equity",
                    f"debt {_link(latest.debt)}; equity {_link(latest.equity)}",
                    "",
                    _calc_id("debt-equity", latest),
                ),
            )
        )
    extras = []
    if latest and latest.operating_income and latest.interest and latest.interest.value != 0:
        cover = (latest.operating_income.value / abs(latest.interest.value)).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        extras.append(
            _metric(
                "Profit compared with interest",
                "Interest Coverage",
                "Operating income divided by interest expense.",
                _calc_link(_calc_id("interest-coverage", latest), f"{cover}x"),
                "",
                _how(
                    "Interest coverage = operating income / interest expense",
                    f"{_link(latest.operating_income)} / {_link(latest.interest)}",
                    "",
                    _calc_id("interest-coverage", latest),
                ),
            )
        )
    if latest and latest.current_assets and latest.current_liabilities and latest.current_liabilities.value != 0:
        ratio = (latest.current_assets.value / latest.current_liabilities.value).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        extras.append(
            _metric(
                "Short-term bills coverage",
                "Current ratio",
                "Current assets divided by current liabilities.",
                _calc_link(_calc_id("current-ratio", latest), f"{ratio}x"),
                "",
                _how(
                    "Current ratio = current assets / current liabilities",
                    f"{_link(latest.current_assets)} / {_link(latest.current_liabilities)}",
                    "",
                    _calc_id("current-ratio", latest),
                ),
            )
        )
    body.append(
        '<details class="more"><summary>More numbers in this section</summary>'
        + ("".join(extras) or "<p>Interest coverage and the current ratio need the matching tags.</p>")
        + "</details>"
    )
    body.append(debt_chart(history))
    body.append("</section>")
    return "\n".join(body)


def _valuation_basis(history: History) -> tuple[YearRow | None, str, bool]:
    if history.form != "10-Q":
        latest = history.latest
        return latest, latest.fy if latest else "the latest year", True
    if history.ttm and (history.ttm.revenue or history.ttm.diluted_eps):
        return history.ttm, "trailing four quarters", True
    annual = [year for year in history.years if year.fy.startswith("FY")]
    if annual:
        row = annual[-1]
        return row, f"{row.fy} 10-K", True
    return None, "", False


def _pillar_value(history: History, company: str) -> str:
    basis, fy, annual_ok = _valuation_basis(history)
    shares_row = history.quarter if history.form == "10-Q" and history.quarter else history.latest
    shares = raw_shares(shares_row.period_end_shares) if shares_row else None
    revenue_usd = raw_usd(basis.revenue) if basis else None
    fcf_usd = raw_usd(basis.fcf) if basis else None
    payload = {
        "eps": str(basis.diluted_eps.value) if annual_ok and basis and basis.diluted_eps else "",
        "shares": str(shares) if shares is not None else "",
        "shares_unit": "shares",
        "fcf": str(basis.fcf.value) if annual_ok and basis and basis.fcf else "",
        "fcf_usd": str(fcf_usd) if annual_ok and fcf_usd is not None else "",
        "revenue": str(basis.revenue.value) if annual_ok and basis and basis.revenue else "",
        "revenue_usd": str(revenue_usd) if annual_ok and revenue_usd is not None else "",
        "ni": str(basis.net_income.value) if annual_ok and basis and basis.net_income else "",
        "fy": fy,
        "annual": annual_ok,
        "ni_shown": _shown_fcf_like(basis.net_income) if annual_ok and basis else "",
    }
    blob = (
        json.dumps(payload)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )
    if annual_ok:
        form_name = "Form 10-K" if history.form != "10-Q" else "annual"
        empty = (
            f"Optional: enter any share price above to see Market Cap, P/E, P/FCF, and Price/Sales "
            f"using {html.escape(company)}'s {html.escape(fy)} {form_name} figures. "
            "Pillars 1–4 do not need a share price."
        )
    else:
        empty = (
            "Full-year figures are needed before P/E, Price/Sales, and P/FCF can be calculated. "
            "A single quarter is not used for those annual ratios."
        )
    return (
        '<section class="pillar" id="valuation"><h2>Valuation Context</h2>'
        '<p><label for="share-price">Enter a share price to see ratios</label></p>'
        '<p><input id="share-price" name="share-price" inputmode="decimal" autocomplete="off"></p>'
        f'<p class="price-label">{html.escape(PRICE_LABEL)}</p>'
        f'<p id="price-empty">{empty}</p>'
        '<div id="price-out" hidden></div>'
        f'<script type="application/json" id="price-inputs">{blob}</script>'
        "<script>"
        "(function(){"
        "var box=document.getElementById('share-price');"
        "var out=document.getElementById('price-out');"
        "var empty=document.getElementById('price-empty');"
        "var raw=document.getElementById('price-inputs');"
        "if(!box||!out||!raw)return;"
        "var data=JSON.parse(raw.textContent);"
        "function num(v){var n=parseFloat(v);return isFinite(n)?n:null;}"
        "function show(){"
        "var price=num(box.value);"
        "if(!price||!(price>0)){out.hidden=true;if(empty)empty.hidden=false;return;}"
        "if(empty)empty.hidden=true;out.hidden=false;"
        "var shares=num(data.shares)||0;"
        "if((data.shares_unit||'').indexOf('thousand')!==-1)shares=shares*1000;"
        "if((data.shares_unit||'').indexOf('million')!==-1)shares=shares*1000000;"
        "if((data.shares_unit||'').indexOf('billion')!==-1)shares=shares*1000000000;"
        "var cap=price*shares;"
        "function money(n){var sign=n>0||n===0?'':'−';var v=Math.abs(n);"
        "if(v>1e12||v===1e12)return sign+'$'+(v/1e12).toFixed(2)+' trillion';"
        "if(v>1e9||v===1e9)return sign+'$'+(v/1e9).toFixed(1)+' billion';"
        "if(v>1e6||v===1e6)return sign+'$'+Math.round(v/1e6)+' million';"
        "return sign+'$'+Math.round(v);}"
        "var html='<p>Market value (Market cap): '+money(cap)+'</p>';"
        "if(data.annual===false){html+='<p>Full-year figures are needed before P/E, Price/Sales, and P/FCF can be calculated. A single quarter is not used for those annual ratios.</p>';out.innerHTML=html;return;}"
        "var eps=num(data.eps);var ni=num(data.ni);"
        "if(!eps||!(eps>0)||(ni!==null&&!(ni>0))){"
        "var niText=data.ni_shown||'not tagged';"
        "html+='<p>Net income was '+niText+' in '+data.fy+', so Price-to-Earnings (P/E) is not meaningful and is not calculated. Price-to-Sales and cash-flow figures remain available below.</p>';"
        "}else{html+='<p>Price per $1 of profit (P/E): '+(price/eps).toFixed(2)+' using '+data.fy+'.</p>';}"
        "var fcf=num(data.fcf_usd);var rev=num(data.revenue_usd);"
        "if(!fcf||!(fcf>0)){html+='<p>Free cash flow was not above zero in '+data.fy+', so Price per $1 of free cash flow (P/FCF) is not meaningful and is not calculated.</p>';}"
        "else{html+='<p>Price per $1 of free cash flow (P/FCF): '+(cap/fcf).toFixed(2)+'</p>';}"
        "if(rev){html+='<p>Price per $1 of sales (Price/Sales): '+(cap/rev).toFixed(2)+'</p>';}"
        "out.innerHTML=html;"
        "}"
        "box.addEventListener('input',show);"
        "})();"
        "</script>"
        "</section>"
    )


def _money_text(amount) -> str:
    from white_cliff.summary import _money

    return _money(amount)


def _linked_summary(history: History, sentences: tuple[str, ...]) -> list[str]:
    annual = [year for year in history.years if year.fy.startswith("FY")]
    years = annual or history.years
    latest = years[-1] if years else None
    prior = years[-2] if len(years) >= 2 else None
    first = years[0] if years else None
    linked: list[str] = []
    for sentence in sentences:
        text = html.escape(sentence)
        replacements: list[tuple[str, str]] = []
        if latest and latest.revenue:
            replacements.append((html.escape(_money_text(latest.revenue)), _link(latest.revenue)))
        if latest and latest.net_income:
            replacements.append((html.escape(_money_text(latest.net_income)), _link(latest.net_income)))
        if latest and latest.fcf:
            replacements.append((html.escape(_money_text(latest.fcf)), _fcf_link(latest)))
        if latest and latest.cash:
            replacements.append((html.escape(_money_text(latest.cash)), _link(latest.cash)))
        if latest and latest.debt:
            replacements.append((html.escape(_money_text(latest.debt)), _link(latest.debt)))
        if latest and latest.current_assets:
            replacements.append(
                (html.escape(_money_text(latest.current_assets)), _link(latest.current_assets))
            )
        if latest and latest.current_liabilities:
            replacements.append(
                (
                    html.escape(_money_text(latest.current_liabilities)),
                    _link(latest.current_liabilities),
                )
            )
        if first and first.diluted_shares:
            replacements.append(
                (html.escape(shown_shares(first.diluted_shares)), _link(first.diluted_shares))
            )
        if latest and latest.diluted_shares:
            replacements.append(
                (html.escape(shown_shares(latest.diluted_shares)), _link(latest.diluted_shares))
            )
        if latest and prior and latest.revenue and prior.revenue:
            yoy = _pct(latest.revenue.value, prior.revenue.value)
            if yoy is not None:
                replacements.append(
                    (f"{yoy}%", _calc_link(_calc_id("yoy-revenue", latest), f"{yoy}%"))
                )
                replacements.append(
                    (f"{abs(yoy)}%", _calc_link(_calc_id("yoy-revenue", latest), f"{abs(yoy)}%"))
                )
        if latest and first and latest.revenue and first.revenue and len(years) >= 2:
            cagr = _cagr(first.revenue.value, latest.revenue.value, len(years) - 1)
            if cagr is not None:
                replacements.append(
                    (f"{cagr}%/yr", _calc_link(_calc_id("cagr-revenue", latest), f"{cagr}%") + "/yr")
                )
        if latest and first:
            m_end = _margin(latest.operating_income, latest.revenue)
            m_start = _margin(first.operating_income, first.revenue)
            if m_end is not None:
                replacements.append(
                    (
                        f"{m_end}%",
                        _calc_link(_calc_id("operating-income-margin", latest), f"{m_end}%"),
                    )
                )
            if m_start is not None:
                replacements.append(
                    (
                        f"{m_start}%",
                        _calc_link(_calc_id("operating-income-margin", first), f"{m_start}%"),
                    )
                )
            if m_end is not None and m_start is not None:
                delta = (m_end - m_start).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
                replacements.append(
                    (
                        f"{delta} percentage points",
                        _calc_link(_calc_id("margin-delta", latest), f"{delta} percentage points"),
                    )
                )
                fall = (m_start - m_end).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
                replacements.append(
                    (
                        f"from {m_start}% to {m_end}%",
                        "from "
                        + _calc_link(_calc_id("operating-income-margin", first), f"{m_start}%")
                        + " to "
                        + _calc_link(_calc_id("operating-income-margin", latest), f"{m_end}%"),
                    )
                )
                _ = fall
        if latest and prior and latest.fcf and prior.fcf:
            yoy = _pct(latest.fcf.value, prior.fcf.value)
            if yoy is not None:
                replacements.append(
                    (
                        f"{yoy}% YoY",
                        _calc_link(_calc_id("yoy-fcf", latest), f"{yoy}%") + " YoY",
                    )
                )
        if latest and first and latest.diluted_shares and first.diluted_shares:
            change = _pct(latest.diluted_shares.value, first.diluted_shares.value)
            if change is not None:
                replacements.append(
                    (
                        f"{abs(change)}%",
                        _calc_link(_calc_id("share-change", latest), f"{abs(change)}%"),
                    )
                )
        if latest and latest.cash and latest.debt:
            cash = _usd_millions(latest.cash) or Decimal("0")
            debt = _usd_millions(latest.debt) or Decimal("0")
            gap = debt - cash
            replacements.append(
                (
                    f"${gap:,.0f} million",
                    _calc_link("calc-net-debt", f"${gap:,.0f} million"),
                )
            )
        if latest and latest.current_assets and latest.current_liabilities:
            if latest.current_liabilities.value != 0:
                ratio = (
                    latest.current_assets.value / latest.current_liabilities.value
                ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                replacements.append(
                    (
                        f"{ratio}x",
                        _calc_link(_calc_id("current-ratio", latest), f"{ratio}x"),
                    )
                )
        replacements.sort(key=lambda item: len(item[0]), reverse=True)
        for plain, markup in replacements:
            if plain and plain in text:
                text = text.replace(plain, markup)
        linked.append(text)
    return linked


def _derivations(history: History) -> str:
    annual = [year for year in history.years if year.fy.startswith("FY")]
    years = annual or history.years
    latest = history.latest
    first = years[0] if years else None
    prior = years[-2] if len(years) >= 2 else None
    blocks: list[str] = ['<section class="derivations" id="derivations">']
    seen: set[str] = set()

    def add(calc_id: str, formula: str, inputs: str) -> None:
        if calc_id in seen:
            return
        seen.add(calc_id)
        blocks.append(_calc_note(calc_id, formula, inputs))

    for year in history.years:
        if latest is not None and year.period_end == latest.period_end:
            continue
        if year.fcf is not None:
            add(
                _calc_id("fcf", year),
                "Free cash flow = operating cash flow − capital spending",
                f"OCF {_link(year.operating_cash_flow)}; capex {_link(year.capex)}",
            )
        for field, term in (
            ("gross_profit", "Gross margin"),
            ("operating_income", "Operating margin"),
            ("net_income", "Net margin"),
        ):
            margin = _margin(getattr(year, field), year.revenue)
            if margin is None:
                continue
            add(
                _calc_id(field.replace("_", "-") + "-margin", year),
                f"{term} = {field.replace('_', ' ')} / revenue",
                f"{_link(getattr(year, field))} / {_link(year.revenue)} = {margin}%",
            )
    if latest and prior and latest.revenue and prior.revenue:
        yoy = _pct(latest.revenue.value, prior.revenue.value)
        if yoy is not None:
            add(
                _calc_id("yoy-revenue", latest),
                "YoY = (current − prior) / abs(prior)",
                f"{_link(latest.revenue)}; {_link(prior.revenue)}",
            )
    if latest and first and latest.revenue and first.revenue and len(years) >= 2:
        add(
            _calc_id("cagr-revenue", latest),
            "CAGR uses the first and latest year",
            f"{_link(first.revenue)}; {_link(latest.revenue)}",
        )
    if latest and prior and latest.diluted_eps and prior.diluted_eps:
        add(
            _calc_id("yoy-eps", latest),
            "YoY = (current − prior) / abs(prior)",
            f"{_link(latest.diluted_eps)}; {_link(prior.diluted_eps)}",
        )
    if latest and prior and latest.diluted_shares and prior.diluted_shares:
        add(
            _calc_id("yoy-shares", latest),
            "YoY change in diluted average shares",
            f"{_link(latest.diluted_shares)}; {_link(prior.diluted_shares)}",
        )
    if latest and first and latest.diluted_shares and first.diluted_shares:
        add(
            _calc_id("share-change", latest),
            "Share-count change = (latest − first) / abs(first)",
            f"{_link(first.diluted_shares)}; {_link(latest.diluted_shares)}",
        )
    if latest and first:
        add(
            _calc_id("margin-delta", latest),
            "Margin change = latest operating margin − first operating margin",
            (
                f"{_calc_link(_calc_id('operating-income-margin', first), 'first margin')}; "
                f"{_calc_link(_calc_id('operating-income-margin', latest), 'latest margin')}; "
                f"{_link(first.operating_income)}; {_link(first.revenue)}; "
                f"{_link(latest.operating_income)}; {_link(latest.revenue)}"
            ),
        )
    if latest and prior and latest.fcf and prior.fcf:
        add(
            _calc_id("yoy-fcf", latest),
            "YoY = (current − prior) / abs(prior)",
            f"{_fcf_link(latest)}; {_fcf_link(prior)}; "
            f"OCF {_link(latest.operating_cash_flow)}; capex {_link(latest.capex)}; "
            f"OCF {_link(prior.operating_cash_flow)}; capex {_link(prior.capex)}",
        )
    if latest and latest.cash and latest.debt:
        cash = _usd_millions(latest.cash) or Decimal("0")
        debt = _usd_millions(latest.debt) or Decimal("0")
        gap = debt - cash
        add(
            "calc-net-debt",
            "Debt minus cash = long-term debt − cash and cash equivalents",
            f"{_link(latest.debt)} − {_link(latest.cash)} = ${gap:,.0f} million",
        )
    blocks.append("</section>")
    return "\n".join(blocks)


def _shown_fcf_like(amount) -> str:
    if amount is None:
        return ""
    value = _usd_millions(amount)
    if value is None:
        value = amount.value
    if value < 0:
        return f"−${abs(value):,.0f} million"
    return f"${value:,.0f} million"
