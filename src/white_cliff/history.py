"""Three-to-five year annual figures from a filing and optional company facts."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal

from white_cliff.facts import Fact
from white_cliff.pipeline import Filing

_ANNUAL_MIN = 350
_ANNUAL_MAX = 380
_FACTS_ANNUAL_MIN = 330
_FACTS_ANNUAL_MAX = 400

_REVENUE = (
    "Revenues",
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "RevenueFromContractWithCustomerIncludingAssessedTax",
    "SalesRevenueNet",
)
_DEBT = (
    "LongTermDebt",
    "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities",
    "LongTermDebtAndCapitalLeaseObligations",
    "LongTermDebtNoncurrent",
)


@dataclass(frozen=True)
class Amount:
    value: Decimal
    unit: str
    href: str
    concept: str
    period_end: str
    fact_id: str = ""


@dataclass
class YearRow:
    period_end: str
    fy: str
    source_url: str
    revenue: Amount | None = None
    gross_profit: Amount | None = None
    operating_income: Amount | None = None
    net_income: Amount | None = None
    diluted_eps: Amount | None = None
    operating_cash_flow: Amount | None = None
    capex: Amount | None = None
    fcf: Amount | None = None
    diluted_shares: Amount | None = None
    period_end_shares: Amount | None = None
    cash: Amount | None = None
    marketable: Amount | None = None
    debt: Amount | None = None
    current_assets: Amount | None = None
    current_liabilities: Amount | None = None
    equity: Amount | None = None
    interest: Amount | None = None


@dataclass
class History:
    years: list[YearRow] = field(default_factory=list)
    cik: str = ""
    form: str = ""
    filing_url: str = ""
    filing_text: str = ""
    company: str = ""
    facts_note: str = ""
    quarter: YearRow | None = None
    ttm: YearRow | None = None

    @property
    def latest(self) -> YearRow | None:
        return self.years[-1] if self.years else None


def _days(start: str, end: str) -> int | None:
    try:
        return (date.fromisoformat(end) - date.fromisoformat(start)).days
    except ValueError:
        return None


def _href(fact: Fact) -> str:
    url = fact.source.url
    if fact.source.char_start is not None and fact.source.char_end is not None:
        return f"{url}#fact={fact.id}&start={fact.source.char_start}&end={fact.source.char_end}"
    return url


def _amount(fact: Fact) -> Amount:
    return Amount(
        value=fact.value,
        unit=fact.unit,
        href=_href(fact),
        concept=fact.concept,
        period_end=fact.period.end or "",
        fact_id=fact.id,
    )


def _annual_duration(fact: Fact) -> bool:
    if fact.period.kind != "duration" or not fact.period.start or not fact.period.end:
        return False
    span = _days(fact.period.start, fact.period.end)
    return span is not None and _ANNUAL_MIN <= span <= _ANNUAL_MAX


def _quarter_duration(fact: Fact) -> bool:
    if fact.period.kind != "duration" or not fact.period.start or not fact.period.end:
        return False
    span = _days(fact.period.start, fact.period.end)
    return span is not None and 80 <= span <= 100


def _prefer(facts: list[Fact]) -> Fact | None:
    visible = [fact for fact in facts if not fact.concealed]
    pool = visible or facts
    if not pool:
        return None
    return pool[0]


def _pick_duration(
    facts: list[Fact], concepts: tuple[str, ...], end: str, *, quarter: bool = False
) -> Fact | None:
    for concept in concepts:
        chosen = _prefer(
            [
                fact
                for fact in facts
                if fact.concept == concept and fact.period.end == end and _annual_duration(fact)
            ]
        )
        if chosen is not None:
            return chosen
    if quarter:
        for concept in concepts:
            chosen = _prefer(
                [
                    fact
                    for fact in facts
                    if fact.concept == concept
                    and fact.period.end == end
                    and _quarter_duration(fact)
                ]
            )
            if chosen is not None:
                return chosen
    return None


def _pick_instant(facts: list[Fact], concepts: tuple[str, ...], end: str) -> Fact | None:
    for concept in concepts:
        chosen = _prefer(
            [
                fact
                for fact in facts
                if fact.concept == concept
                and fact.period.kind == "instant"
                and fact.period.end == end
            ]
        )
        if chosen is not None:
            return chosen
    return None


def _fy_label(period_end: str) -> str:
    year = period_end[:4]
    return f"FY{year}"


def raw_shares(amount: Amount | None) -> Decimal | None:
    if amount is None:
        return None
    unit = amount.unit.lower()
    value = amount.value
    if "billion" in unit:
        return value * Decimal("1000000000")
    if "million" in unit:
        return value * Decimal("1000000")
    if "thousand" in unit:
        return value * Decimal("1000")
    return value


def shown_shares(amount: Amount | None) -> str:
    raw = raw_shares(amount)
    if raw is None:
        return ""
    sign = "−" if raw < 0 else ""
    value = abs(raw)
    if value >= Decimal("1000000000"):
        scaled = (value / Decimal("1000000000")).quantize(Decimal("0.01"))
        return f"{sign}{scaled} billion shares"
    if value >= Decimal("1000000"):
        scaled = (value / Decimal("1000000")).quantize(Decimal("0.01"))
        return f"{sign}{scaled} million shares"
    if value >= Decimal("1000"):
        scaled = (value / Decimal("1000")).quantize(Decimal("0.01"))
        return f"{sign}{scaled} thousand shares"
    return f"{sign}{value:,.0f} shares"


def raw_usd(amount: Amount | None) -> Decimal | None:
    millions = _usd_millions(amount)
    if millions is None:
        return None
    return millions * Decimal("1000000")


def _share_amount(amount: Amount | None) -> Amount | None:
    raw = raw_shares(amount)
    if amount is None or raw is None:
        return amount
    return Amount(raw, "shares", amount.href, amount.concept, amount.period_end, amount.fact_id)


def normalize_history(history: History) -> History:
    for row in list(history.years) + [item for item in (history.quarter, history.ttm) if item]:
        row.diluted_shares = _share_amount(row.diluted_shares)
        row.period_end_shares = _share_amount(row.period_end_shares)
    return history


def _usd_millions(amount: Amount | None) -> Decimal | None:
    if amount is None:
        return None
    unit = amount.unit.lower()
    value = amount.value
    if "billion" in unit:
        return value * Decimal("1000")
    if "thousand" in unit:
        return value / Decimal("1000")
    if "million" in unit:
        return value
    if unit.startswith("usd"):
        return value / Decimal("1000000")
    return value


def history_from_filing(filing: Filing) -> History:
    return history_from_parts(
        facts=list(filing.store.facts()),
        cik=filing.cik,
        form=filing.form,
        filing_url=filing.url,
        filing_text=filing.text,
        company=filing.filer,
        period_end=filing.period_end,
    )


def history_from_parts(
    *,
    facts: list[Fact],
    cik: str,
    form: str,
    filing_url: str,
    filing_text: str,
    company: str,
    period_end: str | None,
) -> History:
    ends: set[str] = set()
    for fact in facts:
        if fact.role == "revenue" and _annual_duration(fact) and fact.period.end:
            ends.add(fact.period.end)
    if not ends and period_end:
        ends.add(period_end)
    if form == "10-Q" and period_end:
        ends.add(period_end)
        for fact in facts:
            if fact.role == "revenue" and _quarter_duration(fact) and fact.period.end:
                ends.add(fact.period.end)
    if not ends:
        for fact in facts:
            if fact.role == "revenue" and fact.period.end:
                ends.add(fact.period.end)
    rows: list[YearRow] = []
    quarter_form = form == "10-Q"
    for end in sorted(ends):
        revenue = _pick_duration(facts, _REVENUE, end, quarter=quarter_form)
        if revenue is None:
            revenue = _prefer(
                [fact for fact in facts if fact.role == "revenue" and fact.period.end == end]
            )
        annual = revenue is not None and _annual_duration(revenue)
        label = _fy_label(end) if annual or not quarter_form else f"Quarter ended {end}"
        row = YearRow(
            period_end=end,
            fy=label,
            source_url=filing_url,
            revenue=_amount(revenue) if revenue else None,
        )
        mapping = {
            "gross_profit": (("GrossProfit",), False),
            "operating_income": (("OperatingIncomeLoss",), False),
            "net_income": (("NetIncomeLoss",), False),
            "diluted_eps": (("EarningsPerShareDiluted",), False),
            "operating_cash_flow": (("NetCashProvidedByUsedInOperatingActivities",), False),
            "capex": (
                (
                    "PaymentsToAcquirePropertyPlantAndEquipment",
                    "PaymentsToAcquireProductiveAssets",
                ),
                False,
            ),
            "diluted_shares": (("WeightedAverageNumberOfDilutedSharesOutstanding",), False),
            "period_end_shares": (
                ("CommonStockSharesOutstanding", "EntityCommonStockSharesOutstanding"),
                True,
            ),
            "cash": (("CashAndCashEquivalentsAtCarryingValue",), True),
            "debt": (_DEBT, True),
            "current_assets": (("AssetsCurrent",), True),
            "current_liabilities": (("LiabilitiesCurrent",), True),
            "equity": (
                (
                    "StockholdersEquity",
                    "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
                ),
                True,
            ),
            "interest": (
                (
                    "InterestExpense",
                    "InterestExpenseNonoperating",
                    "InterestPaidNet",
                    "InterestExpenseDebt",
                ),
                False,
            ),
        }
        for name, (concepts, instant) in mapping.items():
            picked = (
                _pick_instant(facts, concepts, end)
                if instant
                else _pick_duration(facts, concepts, end, quarter=quarter_form)
            )
            if picked is None and form == "10-Q" and not instant:
                picked = _prefer(
                    [
                        fact
                        for fact in facts
                        if fact.concept in concepts
                        and fact.period.end == end
                        and _quarter_duration(fact)
                    ]
                )
            if picked is None and name == "period_end_shares":
                later = [
                    fact
                    for fact in facts
                    if fact.concept in concepts
                    and fact.period.kind == "instant"
                    and fact.period.end
                    and fact.period.end >= end
                ]
                later.sort(key=lambda fact: fact.period.end or "")
                picked = later[0] if later else None
            if picked is not None:
                setattr(row, name, _amount(picked))
        current_m = _pick_instant(facts, ("MarketableSecuritiesCurrent",), end)
        noncurrent_m = _pick_instant(facts, ("MarketableSecuritiesNoncurrent",), end)
        if current_m or noncurrent_m:
            total = (current_m.value if current_m else Decimal("0")) + (
                noncurrent_m.value if noncurrent_m else Decimal("0")
            )
            base = current_m or noncurrent_m
            assert base is not None
            row.marketable = Amount(
                value=total,
                unit=base.unit,
                href=_href(base),
                concept="MarketableSecurities",
                period_end=end,
                fact_id=base.id,
            )
        ocf = _usd_millions(row.operating_cash_flow)
        capex = _usd_millions(row.capex)
        if ocf is not None and capex is not None:
            spent = abs(capex)
            row.fcf = Amount(
                value=ocf - spent,
                unit="USD millions",
                href="",
                concept="FreeCashFlow",
                period_end=end,
            )
        rows.append(row)
    quarter = None
    if form == "10-Q":
        quarters = [row for row in rows if row.fy.startswith("Quarter")]
        quarter = quarters[-1] if quarters else None
    rows = rows[-5:]
    return normalize_history(
        History(
            years=rows,
            cik=cik,
            form=form,
            filing_url=filing_url,
            filing_text=filing_text,
            company=company,
            quarter=quarter,
        )
    )


def _index_url(cik: str, accession: str) -> str:
    digits = "".join(char for char in cik if char.isdigit()).lstrip("0") or "0"
    compact = accession.replace("-", "")
    return f"https://www.sec.gov/Archives/edgar/data/{digits}/{compact}/{accession}-index.htm"


def _facts_span(item: dict) -> int | None:
    start = str(item.get("start") or "")
    end = str(item.get("end") or "")
    if len(start) != 10 or len(end) != 10 or start == end:
        return None
    return _days(start, end)


def _annual_fact(item: dict, *, instant: bool) -> bool:
    if str(item.get("form", "")).upper() != "10-K":
        return False
    if str(item.get("fp", "")).upper() not in {"FY", ""}:
        return False
    end = str(item.get("end") or "")
    if len(end) != 10:
        return False
    span = _facts_span(item)
    if instant:
        return span is None
    return span is not None and _FACTS_ANNUAL_MIN <= span <= _FACTS_ANNUAL_MAX


def _latest_by_end(points: list[dict]) -> dict[str, dict]:
    chosen: dict[str, dict] = {}
    for item in points:
        end = str(item["end"])
        previous = chosen.get(end)
        if previous is None or str(item.get("filed") or "") >= str(previous.get("filed") or ""):
            chosen[end] = item
    return chosen


def _eps_matches_income(row: YearRow) -> bool:
    if row.diluted_eps is None or row.net_income is None or row.diluted_shares is None:
        return True
    shares = raw_shares(row.diluted_shares)
    income = raw_usd(row.net_income)
    if shares is None or income is None or income == 0 or shares == 0:
        return True
    implied = row.diluted_eps.value * shares
    gap = abs(implied - income) / abs(income)
    return gap <= Decimal("0.35")


def _drop_mixed_eps(rows: list[YearRow]) -> None:
    for row in rows:
        if not _eps_matches_income(row):
            row.diluted_eps = None
    ordered = [row for row in rows if row.diluted_eps is not None]
    for earlier, later in zip(ordered, ordered[1:]):
        if earlier.diluted_eps is None or later.diluted_eps is None:
            continue
        if later.diluted_eps.value == 0:
            continue
        ratio = abs(earlier.diluted_eps.value / later.diluted_eps.value)
        share_ratio = Decimal("1")
        if earlier.diluted_shares and later.diluted_shares and later.diluted_shares.value:
            share_ratio = abs(earlier.diluted_shares.value / later.diluted_shares.value)
        if ratio >= Decimal("3") and share_ratio < Decimal("2"):
            earlier.diluted_eps = None


def _concept_points(gaap: dict, concept: str) -> list[dict]:
    block = gaap.get(concept) or {}
    found: list[dict] = []
    for unit_name, rows in (block.get("units") or {}).items():
        if unit_name not in {"USD", "USD/shares", "shares"}:
            continue
        for item in rows:
            found.append({**item, "unit": unit_name})
    return found


def _newest(items: list[dict]) -> dict | None:
    if not items:
        return None
    return max(items, key=lambda item: (str(item.get("filed") or ""), str(item.get("accn") or "")))


def _annual_before(gaap: dict, concept: str, before: str) -> dict | None:
    chosen: list[dict] = []
    for item in _concept_points(gaap, concept):
        if not _annual_fact(item, instant=False):
            continue
        end = str(item.get("end") or "")
        if end and end < before:
            chosen.append(item)
    if not chosen:
        return None
    latest_end = max(str(item["end"]) for item in chosen)
    return _newest([item for item in chosen if str(item["end"]) == latest_end])


def _ytd_on(gaap: dict, concept: str, end: str, fy_end: str) -> dict | None:
    chosen: list[dict] = []
    for item in _concept_points(gaap, concept):
        if str(item.get("form", "")).upper() != "10-Q":
            continue
        if str(item.get("end") or "") != end:
            continue
        start = str(item.get("start") or "")
        span = _facts_span(item)
        if span is None or span < 70 or span > 300:
            continue
        gap = _days(fy_end, start)
        if gap is None or gap < 1 or gap > 10:
            continue
        chosen.append(item)
    if not chosen:
        return None
    longest = max(_facts_span(item) or 0 for item in chosen)
    return _newest([item for item in chosen if (_facts_span(item) or 0) == longest])


def _prior_ytd(gaap: dict, concept: str, current: dict) -> dict | None:
    current_span = _facts_span(current)
    current_end = str(current.get("end") or "")
    if current_span is None or len(current_end) != 10:
        return None
    chosen: list[dict] = []
    for item in _concept_points(gaap, concept):
        if str(item.get("form", "")).upper() != "10-Q":
            continue
        span = _facts_span(item)
        end = str(item.get("end") or "")
        if span is None or abs(span - current_span) > 20:
            continue
        gap = _days(end, current_end)
        if gap is None or gap < 330 or gap > 400:
            continue
        chosen.append(item)
    if not chosen:
        return None
    closest = min(abs((_days(str(item["end"]), current_end) or 0) - 365) for item in chosen)
    matched = [
        item
        for item in chosen
        if abs((_days(str(item["end"]), current_end) or 0) - 365) == closest
    ]
    return _newest(matched)


def _ttm_amount(
    gaap: dict,
    concept: str,
    *,
    fy_end: str,
    ytd_end: str,
    filing_url: str,
    millions: bool,
) -> Amount | None:
    annual = _annual_before(gaap, concept, ytd_end)
    if annual is None or str(annual.get("end") or "") != fy_end:
        return None
    current = _ytd_on(gaap, concept, ytd_end, fy_end)
    if current is None:
        return None
    prior = _prior_ytd(gaap, concept, current)
    if prior is None:
        return None
    value = Decimal(str(annual["val"])) + Decimal(str(current["val"])) - Decimal(str(prior["val"]))
    if millions:
        return Amount(value / Decimal("1000000"), "USD millions", filing_url, concept, ytd_end)
    return Amount(value, "USD/shares", filing_url, concept, ytd_end)


def _ttm_row(gaap: dict, filing_url: str, quarter_end: str | None) -> YearRow | None:
    if not quarter_end:
        return None
    revenue = None
    fy_end = ""
    for concept in _REVENUE:
        annual = _annual_before(gaap, concept, quarter_end)
        if annual is None:
            continue
        fy_end = str(annual["end"])
        revenue = _ttm_amount(
            gaap,
            concept,
            fy_end=fy_end,
            ytd_end=quarter_end,
            filing_url=filing_url,
            millions=True,
        )
        if revenue is not None:
            break
    if revenue is None or not fy_end:
        return None
    row = YearRow(
        period_end=quarter_end,
        fy="trailing four quarters",
        source_url=filing_url,
        revenue=revenue,
        net_income=_ttm_amount(
            gaap,
            "NetIncomeLoss",
            fy_end=fy_end,
            ytd_end=quarter_end,
            filing_url=filing_url,
            millions=True,
        ),
        diluted_eps=_ttm_amount(
            gaap,
            "EarningsPerShareDiluted",
            fy_end=fy_end,
            ytd_end=quarter_end,
            filing_url=filing_url,
            millions=False,
        ),
        operating_cash_flow=_ttm_amount(
            gaap,
            "NetCashProvidedByUsedInOperatingActivities",
            fy_end=fy_end,
            ytd_end=quarter_end,
            filing_url=filing_url,
            millions=True,
        ),
        capex=_ttm_amount(
            gaap,
            "PaymentsToAcquirePropertyPlantAndEquipment",
            fy_end=fy_end,
            ytd_end=quarter_end,
            filing_url=filing_url,
            millions=True,
        ),
    )
    if row.operating_cash_flow and row.capex:
        row.fcf = Amount(
            row.operating_cash_flow.value - abs(row.capex.value),
            "USD millions",
            "",
            "FreeCashFlow",
            quarter_end,
        )
    return row


def merge_companyfacts(history: History, payload: dict, *, cik: str) -> History:
    """Add earlier 10-K years from company facts. Filing figures stay in place."""
    facts = payload.get("facts") or {}
    if not isinstance(facts, dict):
        raise ValueError("company facts were not a table")
    gaap = facts.get("us-gaap") or {}
    if not isinstance(gaap, dict):
        raise ValueError("company facts were not a table")
    by_end = {row.period_end: row for row in history.years}

    def annual_points(concept: str, *, instant: bool = False) -> list[dict]:
        block = gaap.get(concept) or {}
        units = block.get("units") or {}
        found: list[dict] = []
        for unit_name, rows in units.items():
            if unit_name not in {"USD", "USD/shares", "shares"}:
                continue
            for item in rows:
                if not _annual_fact(item, instant=instant):
                    continue
                found.append({**item, "unit": unit_name})
        return found

    revenue_points: list[dict] = []
    for concept in _REVENUE:
        revenue_points.extend(annual_points(concept))
    for end, item in _latest_by_end(revenue_points).items():
        if end in by_end and by_end[end].fy.startswith("FY"):
            continue
        if end in by_end and not by_end[end].fy.startswith("FY"):
            # A quarter end is not an annual year.
            pass
        accession = str(item.get("accn") or "")
        href = _index_url(cik, accession) if accession else history.filing_url
        value = Decimal(str(item["val"])) / Decimal("1000000")
        if end in by_end and by_end[end].revenue is not None and by_end[end].fy.startswith("FY"):
            continue
        row = by_end.get(end)
        if row is None or not row.fy.startswith("FY"):
            row = YearRow(
                period_end=end,
                fy=_fy_label(end),
                source_url=href,
                revenue=Amount(value, "USD millions", href, "Revenue", end),
            )
            by_end[end] = row
        elif row.revenue is None:
            row.revenue = Amount(value, "USD millions", href, "Revenue", end)

    def fill(concept: str, field: str, *, millions: bool = True, shares: bool = False, instant: bool = False) -> None:
        for end, item in _latest_by_end(annual_points(concept, instant=instant)).items():
            row = by_end.get(end)
            if row is None or not row.fy.startswith("FY"):
                continue
            if getattr(row, field) is not None and field != "diluted_eps":
                continue
            if field == "diluted_eps" and row.diluted_eps is not None and row.source_url == history.filing_url:
                continue
            accession = str(item.get("accn") or "")
            href = _index_url(cik, accession) if accession else row.source_url
            raw = Decimal(str(item["val"]))
            if shares:
                amount = Amount(raw, "shares", href, concept, end)
            elif millions and item.get("unit") == "USD":
                amount = Amount(raw / Decimal("1000000"), "USD millions", href, concept, end)
            else:
                amount = Amount(raw, str(item.get("unit") or "USD"), href, concept, end)
            if field == "diluted_eps" and row.diluted_eps is not None:
                # Prefer the newest 10-K comparative so a split stays on one basis.
                if str(item.get("filed") or "") < "0000":
                    continue
            setattr(row, field, amount)

    fill("GrossProfit", "gross_profit")
    fill("OperatingIncomeLoss", "operating_income")
    fill("NetIncomeLoss", "net_income")
    fill("EarningsPerShareDiluted", "diluted_eps", millions=False)
    fill("NetCashProvidedByUsedInOperatingActivities", "operating_cash_flow")
    fill("PaymentsToAcquirePropertyPlantAndEquipment", "capex")
    fill("WeightedAverageNumberOfDilutedSharesOutstanding", "diluted_shares", shares=True)
    fill("CashAndCashEquivalentsAtCarryingValue", "cash", instant=True)
    fill("LongTermDebt", "debt", instant=True)
    fill("AssetsCurrent", "current_assets", instant=True)
    fill("LiabilitiesCurrent", "current_liabilities", instant=True)
    fill("StockholdersEquity", "equity", instant=True)
    annual = [by_end[end] for end in sorted(by_end) if by_end[end].fy.startswith("FY")]
    quarter = history.quarter
    if history.form == "10-Q":
        quarters = [row for row in history.years if row.fy.startswith("Quarter")]
        quarter = quarters[-1] if quarters else quarter
        years = annual[-5:] if annual else history.years[-5:]
    else:
        years = [by_end[end] for end in sorted(by_end)][-5:]
    for row in years:
        ocf = _usd_millions(row.operating_cash_flow)
        capex = _usd_millions(row.capex)
        if row.fcf is None and ocf is not None and capex is not None:
            row.fcf = Amount(
                ocf - abs(capex),
                "USD millions",
                "",
                "FreeCashFlow",
                row.period_end,
            )
    _drop_mixed_eps(years)
    quarter_end = quarter.period_end if quarter is not None else None
    ttm = _ttm_row(gaap, history.filing_url, quarter_end) if history.form == "10-Q" else None
    merged = replace(
        history,
        years=years,
        cik=cik or history.cik,
        quarter=quarter,
        ttm=ttm,
    )
    return normalize_history(merged)


_FIELD_CONCEPTS = {
    "revenue": _REVENUE,
    "gross_profit": ("GrossProfit",),
    "operating_income": ("OperatingIncomeLoss",),
    "net_income": ("NetIncomeLoss",),
    "diluted_eps": ("EarningsPerShareDiluted",),
    "operating_cash_flow": ("NetCashProvidedByUsedInOperatingActivities",),
    "capex": (
        "PaymentsToAcquirePropertyPlantAndEquipment",
        "PaymentsToAcquireProductiveAssets",
    ),
    "diluted_shares": ("WeightedAverageNumberOfDilutedSharesOutstanding",),
    "period_end_shares": (
        "CommonStockSharesOutstanding",
        "EntityCommonStockSharesOutstanding",
    ),
    "cash": ("CashAndCashEquivalentsAtCarryingValue",),
    "debt": _DEBT,
    "current_assets": ("AssetsCurrent",),
    "current_liabilities": ("LiabilitiesCurrent",),
    "equity": (
        "StockholdersEquity",
        "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
    ),
    "interest": (
        "InterestExpense",
        "InterestExpenseNonoperating",
        "InterestPaidNet",
        "InterestExpenseDebt",
    ),
    "marketable": (
        "MarketableSecuritiesCurrent",
        "MarketableSecuritiesNoncurrent",
        "MarketableSecurities",
    ),
}

_AMOUNT_FIELDS = tuple(_FIELD_CONCEPTS)


def href_has_offsets(href: str) -> bool:
    return bool(href) and "start=" in href and "end=" in href and "-index.htm" not in href


def _values_match(amount: Amount, fact: Fact) -> bool:
    if amount.unit.lower().startswith("shares") or fact.unit.lower().startswith("shares"):
        left = raw_shares(amount)
        right = raw_shares(
            Amount(fact.value, fact.unit, "", fact.concept, amount.period_end, fact.id)
        )
        return left is not None and right is not None and left == right
    if amount.unit == "USD/shares" or fact.unit == "USD/shares" or "per share" in fact.unit:
        return amount.value == fact.value
    left = _usd_millions(amount)
    right = _usd_millions(
        Amount(fact.value, fact.unit, "", fact.concept, amount.period_end, fact.id)
    )
    if left is not None and right is not None:
        return left == right
    return amount.value == fact.value


def _match_fact(amount: Amount, facts: list[Fact], field: str) -> Fact | None:
    concepts = _FIELD_CONCEPTS.get(field, ())
    if amount.concept and amount.concept not in concepts and amount.concept != "Revenue":
        concepts = (amount.concept,) + concepts
    pool = [
        fact
        for fact in facts
        if not fact.concealed
        and fact.period.end == amount.period_end
        and (not concepts or fact.concept in concepts or fact.concept == amount.concept)
        and _values_match(amount, fact)
        and fact.source.char_start is not None
        and fact.source.char_end is not None
    ]
    if not pool and amount.concept == "Revenue":
        pool = [
            fact
            for fact in facts
            if not fact.concealed
            and fact.period.end == amount.period_end
            and fact.concept in _REVENUE
            and _values_match(amount, fact)
            and fact.source.char_start is not None
            and fact.source.char_end is not None
        ]
    return _prefer(pool)


def bind_filing_offsets(history: History, filings: list[Filing]) -> History:
    """Point company-facts amounts at primary-document byte offsets when a filing has them."""
    stores = [(filing, list(filing.store.facts())) for filing in filings if filing is not None]
    rows = list(history.years)
    if history.quarter is not None:
        rows.append(history.quarter)
    for row in rows:
        for field in _AMOUNT_FIELDS:
            amount = getattr(row, field)
            if amount is None or href_has_offsets(amount.href):
                continue
            matched = None
            for filing, facts in stores:
                matched = _match_fact(amount, facts, field)
                if matched is not None:
                    break
            if matched is None:
                if "-index.htm" in (amount.href or ""):
                    setattr(
                        row,
                        field,
                        Amount(
                            amount.value,
                            amount.unit,
                            "",
                            amount.concept,
                            amount.period_end,
                            amount.fact_id,
                        ),
                    )
                continue
            setattr(row, field, _amount(matched))
            if field == "diluted_shares":
                row.diluted_shares = _share_amount(row.diluted_shares)
        if row.fcf is not None:
            row.fcf = Amount(
                row.fcf.value,
                row.fcf.unit,
                "",
                "FreeCashFlow",
                row.fcf.period_end,
                "",
            )
    return history


def companyfacts_url(cik: str) -> str:
    digits = "".join(char for char in cik if char.isdigit()).zfill(10)
    return f"https://data.sec.gov/api/xbrl/companyfacts/CIK{digits}.json"
