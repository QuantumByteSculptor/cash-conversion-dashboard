"""Streamlit entry point for the cash conversion dashboard."""

import base64
import os
import re
from functools import partial
from pathlib import Path

import streamlit as st

from cash_conversion import FiscalYear, build_dashboard
from edgar import DATA, TICKERS, EdgarError, get_annual_filings, normalize_query, request_body, request_json, resolve_ticker
from filing_export import filings_csv
from presentation import (
    bridge_chart, company_heading, comparison, header, headline, historical_chart, readable_date, sources,
)
from revenue import verified_revenue_tag

ASSETS = Path(__file__).with_name("assets")


@st.cache_data(ttl=3600, max_entries=64, show_spinner=False)
def get_json(url: str, user_agent: str) -> dict:
    return request_json(url, user_agent)


@st.cache_data(ttl=3600, max_entries=64, show_spinner=False)
def get_revenue_tag(url: str, user_agent: str) -> str | None:
    document = request_body(url, user_agent, "text/html").decode("utf-8", errors="replace")
    return verified_revenue_tag(document)


def select_fiscal_year(years: list[FiscalYear], *, key: str) -> FiscalYear:
    by_end = {year.filing.end: year for year in years}
    end = st.selectbox("Fiscal year ended", list(by_end), format_func=readable_date, key=key)
    return by_end[end]


def source_view(years: list[FiscalYear]) -> None:
    st.download_button(
        "Download CSV",
        data=filings_csv(years),
        file_name=f"cash-conversion-CIK{years[0].filing.cik}.csv",
        mime="text/csv",
        help="Exports all displayed fiscal years, including balance-sheet inputs and filing links.",
        on_click="ignore",
    )
    for table in sources(select_fiscal_year(years, key="source_year")):
        st.html(table)


def main() -> None:
    st.set_page_config(page_title="Cash Conversion", page_icon=str(ASSETS / "cash-conversion.png"), layout="wide")
    st.html(ASSETS / "dashboard.css")
    logo = base64.b64encode((ASSETS / "cash-conversion.png").read_bytes()).decode("ascii")
    st.html(header(f"data:image/png;base64,{logo}"))

    configured_agent = os.environ.get("SEC_USER_AGENT", "").strip()
    with st.form("company"):
        contact = ""
        if configured_agent:
            company_field, submit = st.columns([3, 1], vertical_alignment="bottom")
        else:
            company_field, contact_field, submit = st.columns([1.2, 2, 1], vertical_alignment="bottom")
            with contact_field:
                contact = st.text_input("SEC contact email", help="Included in the User-Agent sent to SEC EDGAR.")
        with company_field:
            query = st.text_input("Ticker or CIK", value="AAPL")
        with submit:
            st.form_submit_button("Load filings", type="primary", use_container_width=True)

    if not configured_agent:
        if not contact.strip():
            st.info("Enter a contact email to load SEC filings, or set SEC_USER_AGENT before starting the app.")
            return
        if not re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", contact.strip()):
            st.error("Enter a valid contact email for SEC EDGAR.")
            return
    user_agent = configured_agent or f"Cash Conversion Dashboard/1.0 {contact.strip()}"

    try:
        company = normalize_query(query)
        fetch = partial(get_json, user_agent=user_agent)
        with st.spinner("Loading SEC filings…"):
            cik = company if company.isdigit() else resolve_ticker(company, fetch(TICKERS))
            filings = get_annual_filings(cik, fetch)
            if not filings:
                st.info("No completed fiscal years with original annual filings were found.")
                return
            facts = fetch(f"{DATA}/api/xbrl/companyfacts/CIK{cik}.json")
            revenue_tags = {}
            income_statement_errors = False
            for filing in filings[:5]:
                try:
                    revenue_tags[filing.accession] = get_revenue_tag(filing.url, user_agent)
                except EdgarError:
                    income_statement_errors = True
            years = build_dashboard(facts, filings, revenue_tags)
    except EdgarError as exc:
        st.error(str(exc))
        return

    st.html(company_heading(facts.get("entityName") or company, years[0].filing))
    if income_statement_errors:
        st.warning("EDGAR could not deliver some annual reports. Revenue and FCF margin are unavailable for those years.")
    if len(years) < 5:
        st.info("EDGAR has fewer than five original annual filings for this company.")
    dashboard, history, bridges, filing_sources = st.tabs(("Dashboard", "History", "Bridges", "Filing sources"))
    with dashboard:
        st.html(headline(years[0]))
        st.html(comparison(years))
        st.html(comparison(years, bridge=True))
    with history:
        metric = st.selectbox("Metric", ("Free cash flow", "FCF margin", "Operating cash flow", "Change in NWC"))
        st.html(historical_chart(years, metric))
    with bridges:
        year = select_fiscal_year(years, key="bridge_year")
        st.html(bridge_chart(year))
        st.html(bridge_chart(year, working_capital=True))
    with filing_sources:
        source_view(years)


if __name__ == "__main__":
    main()
