"""Render the dashboard's filing-linked cards and accessible tables."""

from dataclasses import replace
from datetime import date
from decimal import Decimal
from html import escape
from typing import AbstractSet

from cash_conversion import Figure, FiscalYear
from edgar import Filing

CASH_ROWS = ("Operating cash flow", "CapEx", "Free cash flow", "Revenue", "FCF margin")
BRIDGE_ROWS = (
    "Opening NWC", "Receivables contribution", "Inventory contribution",
    "Payables contribution", "Other current items, net", "Change in NWC", "Closing NWC",
)
HIGHLIGHT_ROWS = {"Free cash flow", "FCF margin", "Change in NWC"}
CHANGE_ROWS = set(BRIDGE_ROWS[1:-1])


def readable_date(day: date) -> str:
    return f"{day:%b} {day.day}, {day:%Y}"


def filing_link(filing: Filing, content: str, *, title: str = "", classes: str = "") -> str:
    tooltip = f"{filing.label} · {title}" if title else filing.label
    return (
        f'<a class="{classes}" href="{escape(filing.url)}" '
        f'target="_blank" rel="noopener noreferrer" title="{escape(tooltip)}">{content}</a>'
    )


def figure_value(
    figure: Figure, filing: Filing, *, mode: str = "table", signed: bool = False,
) -> str:
    value = figure.value
    if value is None:
        return '<span class="cc-missing">not disclosed</span>'

    sign = "+" if signed and value > 0 else ""
    unit = figure.unit or ""
    if unit == "%":
        amount, unit = f"{value:.2%}", ""
    elif mode == "exact":
        amount = f"{value:,f}"
    elif mode == "headline":
        if abs(value) >= 1_000_000_000:
            amount, unit = f"{value.scaleb(-9):,.2f}", f"{unit} bn"
        elif abs(value) >= 1_000_000:
            amount, unit = f"{value.scaleb(-6):,.2f}", f"{unit} m"
        else:
            amount = f"{value:,f}"
    else:
        amount = f"{value.scaleb(-6):,.3f}"

    content = f'<span>{sign}{escape(amount.replace("-", "−"))}</span>'
    if unit:
        content += f' <span class="cc-unit">{escape(unit)}</span>'
    tags = ", ".join(dict.fromkeys(fact.tag for fact in figure.inputs))
    return filing_link(filing, content, title=tags, classes="cc-value")


def header(logo_url: str) -> str:
    return f'''
<header class="cc-hero">
  <img src="{logo_url}" alt="" width="58" height="58">
  <div>
    <h1>Cash conversion</h1>
    <p>Annual cash flow and working capital from SEC filings</p>
  </div>
</header>'''


def company_heading(name: str, filing: Filing) -> str:
    end_link = filing_link(filing, escape(readable_date(filing.end)), classes="cc-period-link")
    return f'''
<header class="cc-issuer">
  <h2>{escape(name)}</h2>
  <div class="cc-period"><span>Latest fiscal year ended</span>{end_link}</div>
</header>'''


def headline(year: FiscalYear) -> str:
    cards = []
    for label in ("Free cash flow", "FCF margin", "Change in NWC"):
        value = figure_value(year.figures[label], year.filing, mode="headline", signed=label == "Change in NWC")
        classes = "cc-metric cc-featured" if label == "Free cash flow" else "cc-metric"
        cards.append(f'<div class="{classes}"><div class="cc-metric-label">{label}</div><div class="cc-metric-value">{value}</div></div>')
    return '<div class="cc-metrics" aria-label="Latest fiscal year highlights">' + "".join(cards) + "</div>"


def data_table(
    table_id: str, title: str, description: str, headers: list[str], rows: list[list[str]],
    *, variant: str, highlights: AbstractSet[str] = frozenset(),
) -> str:
    headings = "".join(f'<th scope="col">{label}</th>' for label in headers)
    body = []
    for label, *cells in rows:
        row_class = ' class="cc-total"' if label in highlights else ""
        values = "".join(f"<td>{value}</td>" for value in cells)
        body.append(f'<tr{row_class}><th scope="row">{escape(label)}</th>{values}</tr>')
    return f'''
<section class="cc-sheet">
  <header class="cc-sheet-heading">
    <h3 id="{table_id}">{escape(title)}</h3>
    <p id="{table_id}-desc">{escape(description)}</p>
  </header>
  <div class="cc-scroll" role="region" aria-labelledby="{table_id}" tabindex="0">
    <table class="cc-table {variant}" aria-labelledby="{table_id}" aria-describedby="{table_id}-desc">
      <thead><tr>{headings}</tr></thead>
      <tbody>{"".join(body)}</tbody>
    </table>
  </div>
</section>'''


def comparison(years: list[FiscalYear], *, bridge: bool = False) -> str:
    headers = ["Fiscal year ended"]
    for year in years:
        filing = year.filing
        headers.append(filing_link(filing, escape(readable_date(filing.end)), classes="cc-year"))
    labels = BRIDGE_ROWS if bridge else CASH_ROWS
    rows = [
        [label, *(figure_value(year.figures[label], year.filing, signed=label in CHANGE_ROWS) for year in years)]
        for label in labels
    ]
    if bridge:
        return data_table(
            "wc-bridge", "Working-capital bridge",
            "In millions. Current assets less current liabilities. Other current items include cash and short-term financing.",
            headers, rows, variant="cc-history", highlights=HIGHLIGHT_ROWS,
        )
    return data_table(
        "cash-flow", "Cash flow and free cash flow",
        "In millions, except margin. Select any value to open its annual filing.",
        headers, rows, variant="cc-history", highlights=HIGHLIGHT_ROWS,
    )


def sources(year: FiscalYear) -> tuple[str, str]:
    filing = year.filing
    filing_content = f'<span>{filing.form} · {filing.filed}</span><small>{escape(filing.accession)}</small>'
    link = filing_link(filing, filing_content, classes="cc-source-link")
    rows = []
    for label in (*CASH_ROWS, *BRIDGE_ROWS):
        figure = year.figures[label]
        tags = dict.fromkeys(fact.tag for fact in figure.inputs)
        codes = "".join(f"<code>{escape(tag)}</code>" for tag in tags)
        method = "" if figure.method in tags else f'<span class="cc-formula">{escape(figure.method)}</span>'
        rows.append([label, figure_value(figure, filing, mode="exact"), method + codes, link])

    balances = []
    for label, (opening, closing) in year.balances.items():
        for point, figure in (("Opening", opening), ("Closing", closing)):
            date_text = escape(readable_date(figure.inputs[0].end)) if figure.inputs else "—"
            balances.append([
                f"{point} {label.lower()}", date_text, figure_value(figure, filing, mode="exact"),
                f"<code>{escape(figure.method)}</code>", link,
            ])

    return (
        data_table(
            "figure-sources", "Dashboard figures", "Full monetary amounts, with the XBRL facts used in each calculation.",
            ["Figure", "Value", "Calculation and XBRL tags", "EDGAR filing"], rows, variant="cc-audit",
        ),
        data_table(
            "balance-sources", "Balance-sheet inputs", "Opening and closing values from the same annual filing.",
            ["Figure", "Balance date", "Filed value", "XBRL tag", "EDGAR filing"], balances,
            variant="cc-audit cc-balances",
        ),
    )


def bar_segment(start: Decimal, end: Decimal, low: Decimal, span: Decimal, classes: str) -> str:
    offset = (min(start, end) - low) / span if span else 0
    size = abs(end - start) / span if span else 0
    return f'<span class="cc-trend-bar {classes}" style="left:{offset:.6%};width:{size:.6%}"></span>'


def historical_chart(years: list[FiscalYear], label: str) -> str:
    """Draw filing-linked values against a shared zero baseline."""
    points = [(year.filing, year.figures[label]) for year in sorted(years, key=lambda year: year.filing.end)]
    values = [figure.value for _, figure in points if figure.value is not None]
    units = {figure.unit for _, figure in points if figure.value is not None}
    chart = bool(values) and len(units) == 1
    zero = Decimal(0)
    low = min(zero, *values) if chart else zero
    high = max(zero, *values) if chart else zero
    span = high - low
    origin = -low / span if span else 0

    if chart:
        unit_note = "Percent" if units == {"%"} else "Amounts in millions"
        description = f"{unit_note} on a shared zero baseline. Select a value to open the corresponding annual filing."
    elif values:
        description = "Reporting currencies differ across years. Amounts are shown in millions, each in its filing currency."
    else:
        description = "No filing values are available for this metric."

    rows = []
    for filing, figure in points:
        period = filing_link(filing, escape(readable_date(filing.end)), classes="cc-year")
        value = figure_value(figure, filing, signed=label in CHANGE_ROWS)
        bar = ""
        if chart and figure.value is not None:
            classes = "cc-trend-negative" if figure.value < 0 else ""
            bar = bar_segment(zero, figure.value, low, span, classes)
        track = f'<span class="cc-trend-track" aria-hidden="true">{bar}</span>' if chart else ""
        rows.append(f'<li>{period}{track}{value}</li>')
    chart_class = "cc-trend cc-trend-bars" if chart else "cc-trend"
    return f'''
<section class="cc-sheet" aria-labelledby="cc-trend-title">
  <header class="cc-sheet-heading">
    <h3 id="cc-trend-title">{escape(label)} by fiscal year</h3>
    <p>{escape(description)}</p>
  </header>
  <ul class="{chart_class}" style="--cc-zero:{origin:.6%}">
    {"".join(rows)}
  </ul>
</section>'''


def waterfall_segments(figures: list[Figure]) -> list[tuple[Decimal, Decimal]]:
    """Return each bar's endpoints after checking disclosures and reconciliation."""
    values = [figure.value for figure in figures if figure.value is not None]
    units = {figure.unit for figure in figures}
    if len(values) != len(figures) or len(units) != 1 or None in units:
        return []

    opening, *adjustments, closing = values
    zero = Decimal(0)
    segments = [(zero, opening)]
    running = opening
    for adjustment in adjustments:
        end = running + adjustment
        segments.append((running, end))
        running = end
    return [*segments, (zero, closing)] if running == closing else []


def bridge_chart(year: FiscalYear, *, working_capital: bool = False) -> str:
    figures = year.figures
    if working_capital:
        chart_id, title = "wc-waterfall", "Working capital bridge"
        steps = [(label, figures[label]) for label in BRIDGE_ROWS if label != "Change in NWC"]
    else:
        chart_id, title = "fcf-waterfall", "Free cash flow bridge"
        capex = figures["CapEx"]
        deduction = replace(capex, value=-capex.value) if capex.value is not None else capex
        steps = [
            ("Operating cash flow", figures["Operating cash flow"]),
            ("CapEx deduction", deduction),
            ("Free cash flow", figures["Free cash flow"]),
        ]

    segments = waterfall_segments([figure for _, figure in steps])
    if segments:
        positions = [amount for segment in segments for amount in segment]
        low, high = min(positions), max(positions)
    else:
        low = high = Decimal(0)
    span = high - low
    origin = -low / span if span else 0
    chart_class = "cc-trend cc-waterfall cc-trend-bars" if segments else "cc-trend cc-waterfall"
    explanation = (
        "Amounts in millions. Totals start at zero and floating bars show each adjustment."
        if segments else "Amounts in millions. A waterfall requires complete and reconciling figures in one currency."
    )
    rows = []
    for index, (label, figure) in enumerate(steps):
        is_total = index in (0, len(steps) - 1)
        value = figure_value(figure, year.filing, signed=not is_total)
        track = ""
        if segments:
            start, end = segments[index]
            modifier = "cc-waterfall-total" if is_total else "cc-waterfall-decrease" if end < start else ""
            bar = bar_segment(start, end, low, span, modifier)
            track = f'<span class="cc-trend-track" aria-hidden="true">{bar}</span>'
        rows.append(f'<li><span class="cc-step-name">{escape(label)}</span>{track}{value}</li>')
    return f'''
<section class="cc-sheet" aria-labelledby="{chart_id}">
  <header class="cc-sheet-heading">
    <h3 id="{chart_id}">{title}</h3>
    <p>{explanation} Select any value to open the filing.</p>
  </header>
  <ul class="{chart_class}" style="--cc-zero:{origin:.6%}">
    {"".join(rows)}
  </ul>
</section>'''
