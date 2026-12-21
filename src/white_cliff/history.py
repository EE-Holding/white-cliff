"""Three-to-five year annual figures from a filing and optional company facts."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal

from white_cliff.facts import Fact
from white_cliff.pipeline import Filing

_ANNUAL_MIN = 350
_ANNUAL_MAX = 380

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
                unit=row.operating_cash_flow.unit if row.operating_cash_flow else "USD millions",
                href=row.operating_cash_flow.href if row.operating_cash_flow else filing_url,
                concept="FreeCashFlow",
                period_end=end,
            )
        rows.append(row)
    rows = rows[-5:]
    return History(
        years=rows,
        cik=cik,
        form=form,
        filing_url=filing_url,
        filing_text=filing_text,
        company=company,
    )


def _index_url(cik: str, accession: str) -> str:
    digits = "".join(char for char in cik if char.isdigit()).lstrip("0") or "0"
    compact = accession.replace("-", "")
    return f"https://www.sec.gov/Archives/edgar/data/{digits}/{compact}/{accession}-index.htm"


def merge_companyfacts(history: History, payload: dict, *, cik: str) -> History:
    """Add earlier 10-K years from company facts. Filing figures stay in place."""
    facts = payload.get("facts") or {}
    gaap = facts.get("us-gaap") or {}
    by_end = {row.period_end: row for row in history.years}

    def annual_points(concept: str) -> list[dict]:
        block = gaap.get(concept) or {}
        units = block.get("units") or {}
        found: list[dict] = []
        for unit_name, rows in units.items():
            if unit_name not in {"USD", "USD/shares", "shares"}:
                continue
            for item in rows:
                if str(item.get("form", "")).upper() != "10-K":
                    continue
                if str(item.get("fp", "")).upper() not in {"FY", ""}:
                    continue
                end = str(item.get("end") or "")
                if len(end) != 10:
                    continue
                found.append({**item, "unit": unit_name})
        return found

    revenue_points = []
    for concept in _REVENUE:
        revenue_points.extend(annual_points(concept))
    for item in revenue_points:
        end = str(item["end"])
        if end in by_end:
            continue
        accession = str(item.get("accn") or "")
        href = _index_url(cik, accession) if accession else history.filing_url
        value = Decimal(str(item["val"])) / Decimal("1000000")
        row = YearRow(
            period_end=end,
            fy=_fy_label(end),
            source_url=href,
            revenue=Amount(value, "USD millions", href, "Revenue", end),
        )
        by_end[end] = row

    def fill(concept: str, field: str, *, millions: bool = True, shares: bool = False) -> None:
        for item in annual_points(concept):
            end = str(item["end"])
            row = by_end.get(end)
            if row is None or getattr(row, field) is not None:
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
            setattr(row, field, amount)

    fill("GrossProfit", "gross_profit")
    fill("OperatingIncomeLoss", "operating_income")
    fill("NetIncomeLoss", "net_income")
    fill("EarningsPerShareDiluted", "diluted_eps", millions=False)
    fill("NetCashProvidedByUsedInOperatingActivities", "operating_cash_flow")
    fill("PaymentsToAcquirePropertyPlantAndEquipment", "capex")
    fill("WeightedAverageNumberOfDilutedSharesOutstanding", "diluted_shares", shares=True)
    fill("CashAndCashEquivalentsAtCarryingValue", "cash")
    fill("LongTermDebt", "debt")
    fill("AssetsCurrent", "current_assets")
    fill("LiabilitiesCurrent", "current_liabilities")
    fill("StockholdersEquity", "equity")
    years = [by_end[end] for end in sorted(by_end)][-5:]
    for row in years:
        ocf = _usd_millions(row.operating_cash_flow)
        capex = _usd_millions(row.capex)
        if row.fcf is None and ocf is not None and capex is not None:
            row.fcf = Amount(
                ocf - abs(capex),
                "USD millions",
                row.operating_cash_flow.href if row.operating_cash_flow else row.source_url,
                "FreeCashFlow",
                row.period_end,
            )
    return replace(history, years=years, cik=cik or history.cik)


def companyfacts_url(cik: str) -> str:
    digits = "".join(char for char in cik if char.isdigit()).zfill(10)
    return f"https://data.sec.gov/api/xbrl/companyfacts/CIK{digits}.json"
