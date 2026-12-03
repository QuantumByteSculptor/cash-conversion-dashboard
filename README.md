# Cash Conversion Dashboard

A Streamlit dashboard for up to five completed fiscal years of cash flow and working capital. Enter a US-listed company's ticker or CIK. Each disclosed figure links to its annual SEC filing.

[Run locally](#run-locally) · [Research note (PDF)](figures/research-note.pdf) · [Apple reconciliation](reconciliation.md) · [Data and calculations](METHODOLOGY.md) · [MIT license](LICENSE)

## What you can explore

| View | What it shows |
| --- | --- |
| **Dashboard** | Operating cash flow, CapEx, free cash flow, FCF margin, and the working-capital bridge |
| **History** | Year-by-year comparisons of cash flow, margin, and the change in net working capital |
| **Bridges** | Waterfalls from operating cash flow to FCF and from opening to closing net working capital |
| **Filing sources** | XBRL tags, formulas, filing dates, accession numbers, and a CSV export across all displayed years |

## Example — Apple FY2025

| Figure | Amount |
| --- | ---: |
| Operating cash flow | $111.482 billion |
| Capital expenditures | $12.715 billion |
| Free cash flow | **$98.767 billion** |
| Free cash flow margin | **23.73%** |
| Change in net working capital | **+$5.731 billion** |

[Line-by-line tie-out](reconciliation.md) · [Apple's Form 10-K](https://www.sec.gov/Archives/edgar/data/320193/000032019325000079/aapl-20250927.htm)

## Run locally

Use Python 3.11 or later and run these commands from the repository root.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

The default ticker is AAPL. Enter a contact email in the app for the SEC User-Agent or set `SEC_USER_AGENT` before launch. The app needs internet access to EDGAR. [SEC fair access guidance](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data)

## Filing data and calculations

Financial values come from SEC Company Facts and match the original annual filing for each period. Missing or ambiguous facts display as “not disclosed.” The [methodology](METHODOLOGY.md) explains the XBRL selection, currency checks, balance-sheet bridge, and export format.

## Tests

```sh
python -m unittest discover -s tests -v
```

The offline fixtures check annual-period selection, filing attribution, FCF, working capital, and CSV export.

## License

[MIT](LICENSE)
