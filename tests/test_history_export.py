import csv
import json
import unittest
from dataclasses import replace
from datetime import date
from decimal import Decimal
from io import StringIO
from pathlib import Path

from cash_conversion import Figure, build_dashboard
from edgar import annual_filings, latest_annual_filings
from filing_export import filings_csv
from presentation import bridge_chart, historical_chart, waterfall_segments

FIXTURES = Path(__file__).parent / "fixtures"


class HistoryAndExportTests(unittest.TestCase):
    def setUp(self):
        fixture = json.loads((FIXTURES / "apple_2025.json").read_text())
        filings = latest_annual_filings(annual_filings("0000320193", fixture["submissions"]))
        self.years = build_dashboard(
            fixture["companyfacts"], filings,
            {filings[0].accession: "us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax"},
        )

    def test_history_uses_one_zero_baseline_and_links_values(self):
        latest, earlier, missing = self.years
        label = "Change in NWC"
        latest = replace(latest, figures={label: Figure(Decimal(6_000_000), "USD")})
        earlier = replace(earlier, figures={label: Figure(Decimal(-3_000_000), "USD")})
        output = historical_chart([latest, earlier, missing], label)
        self.assertIn("--cc-zero:33.333333%", output)
        self.assertIn("left:0.000000%;width:33.333333%", output)
        self.assertIn("left:33.333333%;width:66.666667%", output)
        self.assertIn("+6.000", output)
        self.assertIn("−3.000", output)
        self.assertIn("not disclosed", output)
        self.assertLess(output.index(earlier.filing.url), output.index(latest.filing.url))
        self.assertEqual(output.count(latest.filing.url), 2)

    def test_history_does_not_scale_different_currencies_or_invent_disclosures(self):
        a, b, _ = self.years
        label = "Free cash flow"
        eur = replace(b, figures={label: Figure(Decimal(100_000_000), "EUR")})
        output = historical_chart([a, eur], label)
        self.assertIn("currencies differ", output)
        self.assertNotIn("cc-trend-track", output)
        self.assertIn("EUR", output)
        self.assertIn("USD", output)

    def test_csv_has_raw_values_filing_attribution_and_missing_status(self):
        rows = list(csv.DictReader(StringIO(filings_csv(self.years))))
        latest = self.years[0].filing
        latest_rows = {row["figure"]: row for row in rows if row["accession"] == latest.accession}
        fcf = latest_rows["Free cash flow"]
        self.assertEqual(fcf["value"], "98767000000")
        self.assertEqual(fcf["unit"], "USD")
        self.assertEqual(fcf["filed"], str(latest.filed))
        self.assertEqual(fcf["filing_url"], latest.url)
        self.assertEqual(fcf["fact_start"], "2024-09-29")
        self.assertIn("us-gaap:PaymentsToAcquirePropertyPlantAndEquipment", fcf["xbrl_tags"])

        margin = latest_rows["FCF margin"]
        self.assertEqual(margin["unit"], "%")
        self.assertEqual(Decimal(margin["value"]).quantize(Decimal(".01")), Decimal("23.73"))

        opening = latest_rows["Opening current assets"]
        self.assertEqual(opening["section"], "balance_sheet")
        self.assertEqual(opening["fact_end"], str(date(2024, 9, 28)))
        self.assertEqual(opening["value"], "152987000000")
        missing = next(row for row in rows if row["status"] == "not disclosed")
        self.assertEqual(missing["value"], "")
        self.assertTrue(missing["filing_url"])
        self.assertEqual(len({row["fiscal_year_end"] for row in rows}), len(self.years))


    def test_waterfall_reconciles_negative_opening_working_capital(self):
        year = self.years[0]
        labels = ("Opening NWC", "Receivables contribution", "Inventory contribution",
                  "Payables contribution", "Other current items, net", "Closing NWC")
        scale = Decimal(1_000_000)
        segments = waterfall_segments([year.figures[label] for label in labels])
        self.assertEqual(
            [(start / scale, end / scale) for start, end in segments],
            [(0, -23405), (-23405, -17038), (-17038, -18606),
             (-18606, -19506), (-19506, -17674), (0, -17674)],
        )
        output = bridge_chart(year, working_capital=True)
        self.assertEqual(output.count(year.filing.url), 6)
        self.assertIn("−17,674.000", output)
        self.assertIn("cc-waterfall-decrease", output)

    def test_cash_waterfall_uses_a_capex_deduction_and_suppresses_incomplete_bars(self):
        year = self.years[0]
        output = bridge_chart(year)
        self.assertIn("−12,715.000", output)
        self.assertIn("98,767.000", output)
        self.assertEqual(output.count('class="cc-trend-track"'), 3)

        missing = replace(year, figures={**year.figures, "CapEx": Figure(None), "Free cash flow": Figure(None)})
        output = bridge_chart(missing)
        self.assertIn("not disclosed", output)
        self.assertIn("complete and reconciling figures", output)
        self.assertNotIn("cc-trend-track", output)

    def test_waterfall_rejects_mixed_currency_and_non_reconciling_endpoints(self):
        start = Figure(Decimal(10), "USD")
        movement = Figure(Decimal(-3), "USD")
        end = Figure(Decimal(8), "USD")
        self.assertEqual(waterfall_segments([start, movement, end]), [])
        self.assertEqual(waterfall_segments([start, movement, Figure(Decimal(7), "EUR")]), [])
