"""Export the reported and calculated figures as a filing-linked CSV."""

import csv
from io import StringIO

from cash_conversion import Figure, FiscalYear
from edgar import Filing

COLUMNS = (
    "cik", "fiscal_year_end", "section", "figure", "status", "value", "unit",
    "fact_start", "fact_end", "calculation", "xbrl_tags", "form", "filed", "accession", "filing_url",
)


def export_row(filing: Filing, section: str, label: str, figure: Figure) -> tuple:
    value = figure.value
    unit = figure.unit or ""
    if unit == "%" and value is not None:
        value = value.scaleb(2)

    periods = {(fact.start, fact.end) for fact in figure.inputs}
    start, end = next(iter(periods)) if len(periods) == 1 else (None, None)
    tags = "; ".join(dict.fromkeys(fact.tag for fact in figure.inputs))
    return (
        filing.cik, filing.end, section, label, "not disclosed" if value is None else "available",
        "" if value is None else format(value, "f"), unit, start, end, figure.method, tags,
        filing.form, filing.filed, filing.accession, filing.url,
    )


def filings_csv(years: list[FiscalYear]) -> str:
    output = StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(COLUMNS)
    for year in years:
        for label, figure in year.figures.items():
            writer.writerow(export_row(year.filing, "dashboard", label, figure))
        for label, (opening, closing) in year.balances.items():
            writer.writerow(export_row(year.filing, "balance_sheet", f"Opening {label.lower()}", opening))
            writer.writerow(export_row(year.filing, "balance_sheet", f"Closing {label.lower()}", closing))
    return output.getvalue()
