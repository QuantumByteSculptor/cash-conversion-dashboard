"""Select matching Company Facts contexts and compute filing-backed figures."""

import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from operator import add, sub, truediv

from edgar import Filing

PRODUCTIVE_ASSETS_CAPEX = "us-gaap:PaymentsToAcquireProductiveAssets"


# Ordered alternatives with explicitly supported taxonomy namespaces.
TAGS = {
    "Operating cash flow": ("us-gaap:NetCashProvidedByUsedInOperatingActivities", "ifrs-full:CashFlowsFromUsedInOperatingActivities"),
    "CapEx": (
        "us-gaap:PaymentsToAcquirePropertyPlantAndEquipment",
        "ifrs-full:PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
        PRODUCTIVE_ASSETS_CAPEX,
    ),
    "Revenue": (
        "us-gaap:Revenues", "us-gaap:SalesRevenueNet",
        "us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax",
        "us-gaap:RevenueFromContractWithCustomerIncludingAssessedTax",
        "ifrs-full:Revenue",
    ),
    "Current assets": ("us-gaap:AssetsCurrent", "ifrs-full:CurrentAssets"),
    "Current liabilities": ("us-gaap:LiabilitiesCurrent", "ifrs-full:CurrentLiabilities"),
    "Receivables": (
        "us-gaap:AccountsReceivableNetCurrent",
        "ifrs-full:CurrentTradeReceivables", "ifrs-full:TradeAndOtherCurrentReceivables",
    ),
    "Inventory": ("us-gaap:InventoryNet", "ifrs-full:Inventories"),
    "Payables": (
        "us-gaap:AccountsPayableCurrent",
        "ifrs-full:TradeAndOtherCurrentPayablesToTradeSuppliers", "ifrs-full:TradeAndOtherCurrentPayables",
    ),
}
FLOW_LABELS = ("Operating cash flow", "CapEx", "Revenue")
BALANCE_LABELS = tuple(label for label in TAGS if label not in FLOW_LABELS)


@dataclass(frozen=True)
class Fact:
    value: Decimal
    tag: str
    unit: str
    start: date | None
    end: date
    filing: Filing


@dataclass(frozen=True)
class Figure:
    value: Decimal | None
    unit: str | None = None
    inputs: tuple[Fact, ...] = ()
    method: str = ""


@dataclass(frozen=True)
class FiscalYear:
    filing: Filing
    figures: dict[str, Figure]
    balances: dict[str, tuple[Figure, Figure]]


def index_facts(payload: dict, filings: list[Filing]) -> dict[str, list[Fact]]:
    """Retain only matching accession, original annual form, date and monetary unit."""
    by_accession = {filing.accession: filing for filing in filings}
    taxonomies = payload.get("facts", {})
    by_accession_facts = defaultdict(list)
    for tag in {tag for alternatives in TAGS.values() for tag in alternatives}:
        namespace, concept = tag.split(":")
        for unit, observations in taxonomies.get(namespace, {}).get(concept, {}).get("units", {}).items():
            if not re.fullmatch(r"[A-Z]{3}", unit):
                continue
            for row in observations:
                filing = by_accession.get(row.get("accn"))
                if not filing or row.get("form") != filing.form or row.get("filed") != filing.filed.isoformat():
                    continue
                value = row.get("val")
                if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
                    continue
                value = Decimal(str(value))
                if not value.is_finite():
                    continue
                try:
                    end = date.fromisoformat(row.get("end"))
                    start = date.fromisoformat(row["start"]) if "start" in row else None
                except (TypeError, ValueError):
                    continue
                by_accession_facts[filing.accession].append(Fact(value, tag, unit, start, end, filing))
    return by_accession_facts


def annual_start(facts: list[Fact], end: date, prior_end: date | None) -> date | None:
    if prior_end and 350 <= (end - prior_end).days <= 380:
        return prior_end + timedelta(days=1)
    # A newly reporting issuer may have no earlier annual submission.
    flow_tags = {tag for label in FLOW_LABELS for tag in TAGS[label]}
    starts = {
        fact.start for fact in facts
        if fact.tag in flow_tags and fact.end == end and fact.start
        and 349 <= (end - fact.start).days < 380
    }
    return next(iter(starts)) if len(starts) == 1 else None


def find_fact(
    facts: list[Fact], label: str, end: date | None, start: date | None = None,
    *, revenue_tag: str | None = None,
) -> Figure:
    tags = TAGS[label]
    if label == "Revenue":
        tags = tuple(tag for tag in tags if tag.casefold() == (revenue_tag or "").casefold())
        if not tags:
            return Figure(None, method="Total revenue could not be verified on the income statement")
    for tag in tags:
        matching = {
            fact for fact in facts
            if (fact.tag, fact.start, fact.end) == (tag, start, end)
        }
        if len(matching) == 1:
            fact = matching.pop()
            method = "Productive asset purchases, which can include intangibles" if tag == PRODUCTIVE_ASSETS_CAPEX else tag
            return Figure(fact.value, fact.unit, (fact,), method)
        if matching:
            break
    return Figure(None, method=" / ".join(tags))


def combine(method: str, operation, left: Figure, right: Figure, *, ratio: bool = False) -> Figure:
    inputs = tuple(dict.fromkeys((*left.inputs, *right.inputs)))
    if left.value is None or right.value is None or left.unit != right.unit:
        return Figure(None, inputs=inputs, method=method)
    if ratio and right.value == 0:
        return Figure(None, inputs=inputs, method=f"{method} (revenue is zero)")
    value = operation(left.value, right.value)
    return Figure(value, "%" if ratio else left.unit, inputs, method)


def calculate_year(
    filing: Filing, prior_end: date | None, facts: list[Fact], revenue_tag: str | None,
) -> FiscalYear:
    end = filing.end
    start = annual_start(facts, end, prior_end)
    opening_end = start - timedelta(days=1) if start else None
    figures = {
        label: find_fact(facts, label, end if start else None, start, revenue_tag=revenue_tag)
        for label in FLOW_LABELS
    }
    cash, capex, revenue = (figures[label] for label in FLOW_LABELS)
    fcf = combine("Operating cash flow − CapEx", sub, cash, capex)
    figures["Free cash flow"] = fcf
    figures["FCF margin"] = combine("Free cash flow ÷ revenue", truediv, fcf, revenue, ratio=True)

    balances = {
        label: (find_fact(facts, label, opening_end), find_fact(facts, label, end))
        for label in BALANCE_LABELS
    }
    assets, liabilities, receivables, inventory, payables = (
        balances[label] for label in BALANCE_LABELS
    )
    for label, (old, new) in zip(("Receivables", "Inventory", "Payables"), (receivables, inventory, payables)):
        # In a net-assets bridge, an increase in liabilities decreases NWC.
        if old.inputs and new.inputs and old.inputs[0].tag != new.inputs[0].tag:
            contribution = Figure(None, inputs=old.inputs + new.inputs, method="Opening and closing XBRL tags differ")
        elif label == "Payables":
            contribution = combine("Opening − closing payables", sub, old, new)
        else:
            contribution = combine(f"Closing − opening {label.lower()}", sub, new, old)
        figures[label + " contribution"] = contribution

    opening_nwc = combine("Opening current assets − opening current liabilities", sub, assets[0], liabilities[0])
    closing_nwc = combine("Closing current assets − closing current liabilities", sub, assets[1], liabilities[1])
    change = combine("Closing NWC − opening NWC", sub, closing_nwc, opening_nwc)
    listed = combine("Receivables + inventory contributions", add, figures["Receivables contribution"], figures["Inventory contribution"])
    listed = combine("Receivables + inventory + payables contributions", add, listed, figures["Payables contribution"])
    figures["Other current items, net"] = combine("Change in NWC − receivables − inventory − payables contributions", sub, change, listed)
    figures["Opening NWC"] = opening_nwc
    figures["Closing NWC"] = closing_nwc
    figures["Change in NWC"] = change
    return FiscalYear(filing, figures, balances)


def build_dashboard(
    payload: dict, filings: list[Filing], revenue_tags: dict[str, str | None],
) -> list[FiscalYear]:
    indexed = index_facts(payload, filings[:5])
    return [
        calculate_year(
            filing,
            filings[i + 1].end if i + 1 < len(filings) else None,
            indexed[filing.accession],
            revenue_tags.get(filing.accession),
        )
        for i, filing in enumerate(filings[:5])
    ]
