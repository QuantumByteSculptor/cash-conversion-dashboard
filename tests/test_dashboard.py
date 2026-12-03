import io
import json
import unittest
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from cash_conversion import TAGS, build_dashboard
from edgar import EdgarError, annual_filings, get_annual_filings, latest_annual_filings, normalize_query, request_json, resolve_ticker

from presentation import sources
from revenue import verified_revenue_tag

FIXTURE = Path(__file__).parent / "fixtures" / "apple_2025.json"
INCOME_FIXTURE = FIXTURE.with_name("apple_2025_income.html")
CIK = "0000320193"
MILLION = 1_000_000


class ParsingAndCashConversionTests(unittest.TestCase):
    def setUp(self):
        fixture = json.loads(FIXTURE.read_text())
        self.payload = fixture["companyfacts"]
        self.concepts = self.payload["facts"]["us-gaap"]
        self.filings = latest_annual_filings(annual_filings(CIK, fixture["submissions"]))
        self.income_statement = INCOME_FIXTURE.read_text()

    def figures(self):
        tags = {self.filings[0].accession: verified_revenue_tag(self.income_statement)}
        return build_dashboard(self.payload, self.filings, tags)[0].figures

    def test_selects_original_annual_fiscal_periods(self):
        self.assertEqual([filing.end.isoformat() for filing in self.filings], ["2025-09-27", "2024-09-28", "2023-09-30"])
        self.assertEqual(self.filings[0].label, "10-K · 2025-10-31 · 0000320193-25-000079")
        self.assertEqual(self.filings[0].url, "https://www.sec.gov/Archives/edgar/data/320193/000032019325000079/aapl-20250927.htm")

    def test_keeps_latest_five_and_opening_comparison_period(self):
        filing = self.filings[0]
        older = [replace(filing, end=date(year, 9, 30)) for year in range(2015, 2025)]
        selected = latest_annual_filings([*older, filing])
        years = build_dashboard(self.payload, selected, {})
        self.assertEqual(len(selected), 6)
        self.assertEqual([year.filing.end.year for year in years], [2025, 2024, 2023, 2022, 2021])

    def test_selects_exact_annual_duration_and_accession(self):
        tag = TAGS["Operating cash flow"][0].split(":")[1]
        annual = self.concepts[tag]["units"]["USD"][0]
        self.concepts[tag]["units"]["USD"].extend((
            {**annual, "start": "2025-06-29", "val": 1},
            {**annual, "accn": "0000320193-26-000077", "filed": "2026-10-30", "val": 2},
            {**annual, "form": "10-Q", "val": 3},
            {**annual, "filed": "2025-11-01", "val": 4},
            {**annual, "start": "2023-10-01", "end": "2024-09-28", "val": 5},
            dict(annual, frame="CY2025"),
        ))
        cash = self.figures()["Operating cash flow"]
        self.assertEqual(cash.value, 111482 * MILLION)
        self.assertEqual(cash.inputs[0].tag, f"us-gaap:{tag}")
        self.assertEqual(cash.inputs[0].start, date(2024, 9, 29))

    def test_fcf_and_margin_tie_to_apple_filing(self):
        figures = self.figures()
        self.assertEqual(figures["Free cash flow"].value, 98767 * MILLION)
        margin = figures["FCF margin"]
        self.assertEqual(margin.value, Decimal(98767) / Decimal(416161))
        self.assertEqual(len(margin.inputs), 3)
        self.assertTrue(all(fact.filing == self.filings[0] for fact in margin.inputs))

    def test_bridge_ties_to_both_balance_sheets(self):
        figures = self.figures()
        expected = {
            "Opening NWC": -23405,
            "Closing NWC": -17674,
            "Receivables contribution": 6367,
            "Inventory contribution": -1568,
            "Payables contribution": -900,
            "Other current items, net": 1832,
            "Change in NWC": 5731,
        }
        for label, amount in expected.items():
            with self.subTest(label=label):
                self.assertEqual(figures[label].value, amount * MILLION)
        components = ("Receivables contribution", "Inventory contribution", "Payables contribution", "Other current items, net")
        self.assertEqual(sum(figures[label].value for label in components), figures["Change in NWC"].value)
        self.assertEqual(len(figures["Other current items, net"].inputs), 10)

    def test_missing_values_do_not_become_zero(self):
        del self.concepts[TAGS["CapEx"][0].split(":")[1]]
        self.concepts[TAGS["Inventory"][0].split(":")[1]]["units"]["USD"].pop(0)
        figures = self.figures()
        for label in ("CapEx", "Free cash flow", "FCF margin", "Inventory contribution", "Other current items, net"):
            self.assertIsNone(figures[label].value)
        self.assertEqual(figures["Change in NWC"].value, 5731 * MILLION)

    def test_zero_disclosures_and_zero_revenue(self):
        for label in ("CapEx", "Revenue"):
            tag = next(concept for _, concept in (tag.split(":") for tag in TAGS[label]) if concept in self.concepts)
            self.concepts[tag]["units"]["USD"][0]["val"] = 0
        figures = self.figures()
        self.assertEqual(figures["Free cash flow"].value, 111482 * MILLION)
        self.assertIsNone(figures["FCF margin"].value)

    def test_conflicting_context_and_mismatched_currencies(self):
        capex = self.concepts[TAGS["CapEx"][0].split(":")[1]]["units"]
        capex["CAD"] = capex.pop("USD")
        self.assertEqual(self.figures()["CapEx"].unit, "CAD")
        self.assertIsNone(self.figures()["Free cash flow"].value)
        capex["CAD"].append({**capex["CAD"][0], "val": 2})
        self.assertIsNone(self.figures()["CapEx"].value)

    def test_new_issuer_can_get_opening_date_from_exact_duration(self):
        self.filings[:] = self.filings[:1]
        self.assertEqual(self.figures()["Change in NWC"].value, 5731 * MILLION)


    def test_short_income_statement_heading_supports_microsoft_layout(self):
        heading = "CONSOLIDATED STATEMENTS OF OPERATIONS"
        statement = self.income_statement
        for short_heading in ("Income Statements", "INC OME STATEMENTS", "Income Statements (In millions)"):
            with self.subTest(heading=short_heading):
                self.income_statement = statement.replace(heading, short_heading)
                self.assertEqual(self.figures()["FCF margin"].value, Decimal(98767) / Decimal(416161))
        self.income_statement = statement.replace(
            f"<div>{heading}</div>\n<table>", "<table>\n<tr><th>Income Statements</th></tr>",
        )
        self.assertEqual(self.figures()["FCF margin"].value, Decimal(98767) / Decimal(416161))
        comprehensive = statement.replace(heading, "COMPREHENSIVE IN COME STATEMENTS")
        self.assertIsNone(verified_revenue_tag(comprehensive))

    def test_productive_asset_capex_fallback_keeps_the_filed_tag_and_scope(self):
        ppe_tag = "PaymentsToAcquirePropertyPlantAndEquipment"
        broad_tag = "PaymentsToAcquireProductiveAssets"
        ppe = self.concepts.pop(ppe_tag)
        annual_capex = ppe["units"]["USD"][0]
        self.concepts[broad_tag] = {"units": {"USD": [{**annual_capex, "val": 6042 * MILLION}]}}

        figures = self.figures()
        capex = figures["CapEx"]
        self.assertEqual(capex.value, 6042 * MILLION)
        self.assertEqual(capex.inputs[0].tag, f"us-gaap:{broad_tag}")
        self.assertEqual(capex.inputs[0].filing, self.filings[0])
        self.assertIn("intangibles", capex.method)
        self.assertEqual(figures["Free cash flow"].value, (111482 - 6042) * MILLION)

        self.concepts[ppe_tag] = ppe
        self.assertEqual(self.figures()["CapEx"].inputs[0].tag, f"us-gaap:{ppe_tag}")

    def test_partial_contract_revenue_never_substitutes_for_total(self):
        self.income_statement = self.income_statement.replace(
            'name="us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax">416,161',
            'name="custom:TotalNetSales">416,161',
        )
        self.assertIsNone(self.figures()["Revenue"].value)
        self.assertIsNone(self.figures()["FCF margin"].value)
        self.assertEqual(self.figures()["Free cash flow"].value, 98767 * MILLION)

    def test_note_with_revenue_label_cannot_verify_otherwise_missing_top_line(self):
        statement = self.income_statement.replace("Total net sales", "Subscription revenue")
        note = self.income_statement.replace("CONSOLIDATED STATEMENTS OF OPERATIONS", "Note: Segment information")
        self.assertIsNone(verified_revenue_tag(statement + note))

    def test_ifrs_facts_with_eur_and_exact_capex_tag(self):
        # Reuse the amounts to isolate namespace, currency and compatible-concept selection.
        ifrs = {}
        for label, alternatives in TAGS.items():
            source_tag = next((tag.split(":")[1] for tag in alternatives if tag.split(":")[1] in self.concepts))
            target_tag = next(tag.split(":")[1] for tag in alternatives if tag.startswith("ifrs-full:"))
            ifrs[target_tag] = {"units": {"EUR": self.concepts[source_tag]["units"]["USD"]}}
        self.payload["facts"] = {"ifrs-full": ifrs}
        self.income_statement = self.income_statement.replace(
            "us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax", "ifrs-full:Revenue"
        ).replace(
            "<span>Total net sales</span></td>", "<span>Total revenue</span></td><td>(A.1), (C.2)</td>"
        ).replace(
            "CONSOLIDATED STATEMENTS OF OPERATIONS", "Consolidated Income Statements"
        ).replace("us-gaap:GrossProfit", "ifrs-full:GrossProfit").replace(
            "us-gaap:OperatingIncomeLoss", "ifrs-full:ProfitLossFromOperatingActivities"
        )
        figures = self.figures()
        self.assertEqual(figures["FCF margin"].value, Decimal(98767) / Decimal(416161))
        self.assertEqual(figures["Free cash flow"].unit, "EUR")
        self.assertEqual(figures["Change in NWC"].value, 5731 * MILLION)
        self.assertEqual(figures["CapEx"].inputs[0].tag, "ifrs-full:PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities")

        capex = ifrs.pop("PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities")
        ifrs["PurchaseOfPropertyPlantAndEquipmentIntangibleAssetsOtherThanGoodwillInvestmentPropertyAndOtherNoncurrentAssets"] = capex
        self.assertIsNone(self.figures()["Free cash flow"].value)


class NvidiaLegacyCapexTests(unittest.TestCase):
    def setUp(self):
        fixture = json.loads(FIXTURE.with_name("nvda_legacy_capex.json").read_text())
        self.filings = latest_annual_filings(annual_filings("0001045810", fixture["submissions"]))
        self.payload = fixture["companyfacts"]
        self.revenue_tags = {filing.accession: "us-gaap:Revenues" for filing in self.filings}

    def assert_legacy_capex_missing(self):
        years = build_dashboard(self.payload, self.filings, self.revenue_tags)
        legacy = [year for year in years if year.filing.end.year in (2022, 2023)]
        self.assertEqual(len(legacy), 2)
        for year in legacy:
            with self.subTest(fiscal_year=year.filing.end.year):
                self.assertIsNotNone(year.figures["Operating cash flow"].value)
                self.assertIsNotNone(year.figures["Revenue"].value)
                for label in ("CapEx", "Free cash flow", "FCF margin"):
                    self.assertIsNone(year.figures[label].value)
                source_table, _ = sources(year)
                self.assertIn("not disclosed", source_table)
                self.assertIn(year.filing.url, source_table)

    def test_company_facts_leaves_custom_tagged_capex_undisclosed(self):
        self.assert_legacy_capex_missing()

    def test_recent_nvidia_standard_capex_preserves_fcf_and_source_scope(self):
        filing = replace(self.filings[0], end=date(2026, 1, 25), filed=date(2026, 2, 25),
                         accession="0001045810-26-000021", document="nvda-20260125.htm")
        values = {
            "NetCashProvidedByUsedInOperatingActivities": 102718,
            "PaymentsToAcquireProductiveAssets": 6042,
            "Revenues": 215938,
        }
        concepts = {
            tag: {"units": {"USD": [
                {"start": "2025-01-27", "end": str(filing.end), "val": amount * MILLION,
                 "form": filing.form, "filed": str(filing.filed), "accn": filing.accession},
            ]}}
            for tag, amount in values.items()
        }
        year, = build_dashboard({"facts": {"us-gaap": concepts}}, [filing], {filing.accession: "us-gaap:Revenues"})
        self.assertEqual(year.figures["CapEx"].value, 6042 * MILLION)
        self.assertEqual(year.figures["Free cash flow"].value, 96676 * MILLION)
        self.assertEqual(year.figures["FCF margin"].value, Decimal(96676) / Decimal(215938))
        source_table, _ = sources(year)
        self.assertIn("us-gaap:PaymentsToAcquireProductiveAssets", source_table)
        self.assertIn("can include intangibles", source_table)
        self.assertIn(filing.url, source_table)

    def test_later_standard_tag_cannot_backfill_original_filing(self):
        later = replace(self.filings[0], end=date(2025, 1, 26), filed=date(2025, 2, 26),
                        accession="0001045810-25-000023", document="nvda-20250126.htm")
        self.filings.insert(0, later)
        facts = self.payload["facts"]["us-gaap"]
        # Simulate later comparative observations with a supported concept.
        facts["PaymentsToAcquireProductiveAssets"] = {"units": {"USD": [
            {"start": "2022-01-31", "end": "2023-01-29", "val": 1833 * MILLION,
             "form": later.form, "filed": str(later.filed), "accn": later.accession},
            {"start": "2021-02-01", "end": "2022-01-30", "val": 976 * MILLION,
             "form": later.form, "filed": str(later.filed), "accn": later.accession},
        ]}}
        self.assert_legacy_capex_missing()


class EdgarTests(unittest.TestCase):
    def test_query_resolution(self):
        self.assertEqual(normalize_query(" 320193 "), CIK)
        self.assertEqual(resolve_ticker(normalize_query("brk.b"), {
            "0": {"ticker": "BRK-B", "cik_str": 1067983},
        }), "0001067983")
        with self.assertRaises(EdgarError):
            normalize_query("0")

    def test_sends_configured_user_agent(self):
        with patch("edgar.urlopen", return_value=io.BytesIO(b'{"value": 2.5}')) as open_url:
            result = request_json("https://data.sec.gov/test", "Dashboard analyst@example.org")
        self.assertEqual(result["value"], Decimal("2.5"))
        self.assertEqual(open_url.call_args.args[0].get_header("User-agent"), "Dashboard analyst@example.org")

    def test_reads_historical_submissions_if_recent_has_too_few(self):
        recent = {key: items[:1] for key, items in json.loads(FIXTURE.read_text())["submissions"].items()}
        older = {key: items[3:] for key, items in json.loads(FIXTURE.read_text())["submissions"].items()}
        urls = []

        def fetch(url):
            urls.append(url)
            if url.endswith("archive.json"):
                return older
            return {"filings": {"recent": recent, "files": [{"name": "archive.json", "filingTo": "2024-11-01"}]}}

        filings = get_annual_filings(CIK, fetch)
        self.assertEqual([filing.end.year for filing in filings], [2025, 2024, 2023])
        self.assertEqual(len(urls), 2)
