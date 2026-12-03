# Cash Conversion Dashboard

A Streamlit dashboard for one US-listed company at a time. Enter a ticker or CIK to see operating cash flow, capital expenditures, free cash flow, FCF margin, and changes in net working capital for up to five completed fiscal years. The default ticker is AAPL.

## Run locally

Use Python 3.11 or later and an internet connection with access to SEC EDGAR. Run these commands from this directory.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Enter a real contact email in the app. It sends a User-Agent in the form `Cash Conversion Dashboard/1.0 analyst@example.org`. To supply an organization and contact address ahead of time, set `SEC_USER_AGENT` to a descriptive value such as `Example Research Cash Conversion/1.0 analyst@example.org` before starting Streamlit. The endpoints are public and require no API key. [SEC fair access guidance](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data)

## Sources and calculations

- **Company Facts** supplies the financial values at `https://data.sec.gov/api/xbrl/companyfacts/CIK##########.json`. The app uses the SEC ticker directory for ticker lookups and the Submissions API for fiscal period ends, filing dates, accessions, and primary document URLs. Requests are cached for one hour per process. [SEC API documentation](https://www.sec.gov/search-filings/edgar-application-programming-interfaces)
- **Fiscal years** are identified by their reported period-end dates. The app uses each period's original annual filing (10-K, 20-F, or 40-F) and matches observations to its accession, form, filing date, and fiscal period. Opening and closing balances come from that filing's comparative balance sheets. Subsequent amendments and restatements are outside this as-filed view.
- **Free cash flow** equals `NetCashProvidedByUsedInOperatingActivities` minus `PaymentsToAcquirePropertyPlantAndEquipment`. FCF margin divides free cash flow by consolidated revenue in the same currency. The app confirms the revenue tag against the top line of the filing’s inline XBRL consolidated income statement. Contract revenue can be used when the statement identifies it as the total. If the total cannot be verified or the matching Company Facts observation is missing, revenue and FCF margin appear as “not disclosed.” The source view shows the tag used for each period.
- **Net working capital (NWC)** equals total current assets minus total current liabilities. Receivables and inventory contribute closing minus opening balances. Payables contribute opening minus closing balances. Other current items are the change in all remaining current balances, calculated as the residual after the three named contributions. The residual includes items such as cash, short-term investments, accrued liabilities, and current debt. The bridge measures balance-sheet movements. A cash-flow-statement working-capital adjustment uses a different set of accounts and can reflect noncash adjustments.
- **Missing facts** appear as “not disclosed” when a supported consolidated XBRL fact is unavailable or ambiguous. The app supports standard US GAAP and IFRS tags for these metrics. Company-specific extensions and combined PP&E and intangible purchases can leave gaps. IFRS receivables and payables may include other current receivables and payables when the source uses the combined standard tag. The bridge requires the same tag at both dates for each contribution. Calculations require all of their inputs in the same currency. A zero revenue denominator leaves the margin unavailable.
- **Filing sources** shows each figure at full monetary precision next to its EDGAR link, calculation or input tag, filing form, filing date, and accession number. The dashboard shows monetary values in millions and links each value to the same primary annual report.

## History, bridges, and CSV export

**History** compares disclosed values across fiscal years on a shared zero baseline. Select a date or figure to open the annual filing. When the filing currency changes, the view lists the values and units directly.

**Bridges** shows two waterfall charts for the selected year. The first subtracts CapEx from operating cash flow. The second runs from opening to closing net working capital through the receivables, inventory, payables, and other current items contributions. A bridge with unavailable or non-reconciling inputs lists the individual amounts without plotting the waterfall.

In **Filing sources**, **Download CSV** exports all displayed years and the balance-sheet inputs, including units, calculation descriptions, XBRL tags, form, filing date, accession number, and direct EDGAR URL. Monetary figures are in filing units, without rounding to millions. Margins use percentage units. Missing figures have a blank numeric field and a `not disclosed` status.

## Manual reconciliation

[Apple FY2025 line-by-line reconciliation](reconciliation.md) ties the dashboard to the Consolidated Statements of Operations, Cash Flows, and Balance Sheets in the 10-K.

## Tests

```sh
python -m unittest discover -s tests -v
```

The tests use a small Company Facts-shaped fixture transcribed from the 10-K and run offline with Python's standard library. The fixture uses synthetic amendment metadata to exercise filtering.

## macOS launcher

Double-click **Cash Conversion.app** in the Portfolio folder. Keep the launcher next to the `cash-conversion-dashboard` directory. On first launch it uses Python 3.11 or later to create the project’s virtual environment and installs the dependencies if needed. The dashboard opens in your default browser. Enter your SEC contact email when prompted. Click the Dock icon to reopen the dashboard and quit the app to stop its local server.

## License

The dashboard source code is available under the [MIT License](LICENSE).
