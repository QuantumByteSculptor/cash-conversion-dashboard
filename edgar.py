"""SEC transport and annual filing metadata."""

import json
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

DATA = "https://data.sec.gov"
TICKERS = "https://www.sec.gov/files/company_tickers.json"
ANNUAL_FORMS = {"10-K", "20-F", "40-F"}
ACCESSION = re.compile(r"[0-9]{10}-[0-9]{2}-[0-9]{6}")


class EdgarError(RuntimeError):
    pass


@dataclass(frozen=True)
class Filing:
    cik: str
    end: date
    filed: date
    form: str
    accession: str
    document: str

    @property
    def url(self) -> str:
        root = f"https://www.sec.gov/Archives/edgar/data/{int(self.cik)}/{self.accession.replace('-', '')}"
        name = self.document or f"{self.accession}-index.htm"
        return f"{root}/{quote(name, safe='')}"

    @property
    def label(self) -> str:
        return f"{self.form} · {self.filed} · {self.accession}"


def request_body(url: str, user_agent: str, accept: str) -> bytes:
    request = Request(url, headers={"User-Agent": user_agent, "Accept": accept})
    try:
        with urlopen(request, timeout=20) as response:
            return response.read()
    except HTTPError as exc:
        if exc.code in (403, 429):
            raise EdgarError(f"EDGAR refused the request (HTTP {exc.code}). Check your SEC User-Agent and try again later.") from exc
        if exc.code == 404:
            raise EdgarError("EDGAR could not find this SEC resource. Check the ticker or CIK.") from exc
        raise EdgarError(f"EDGAR returned HTTP {exc.code}.") from exc
    except (URLError, TimeoutError, OSError, ValueError) as exc:
        raise EdgarError(f"Could not read the EDGAR response ({exc}).") from exc


def request_json(url: str, user_agent: str) -> dict:
    content = request_body(url, user_agent, "application/json")
    try:
        payload = json.loads(content, parse_float=Decimal)
    except ValueError as exc:
        raise EdgarError("EDGAR returned invalid JSON.") from exc
    if not isinstance(payload, dict):
        raise EdgarError("EDGAR returned an unexpected response.")
    return payload


def normalize_query(query: str) -> str:
    query = query.strip().upper().replace(".", "-")
    if re.fullmatch(r"[0-9]{1,10}", query) and int(query):
        return query.zfill(10)
    if not re.fullmatch(r"[A-Z][A-Z0-9-]{0,14}", query):
        raise EdgarError("Enter a ticker such as AAPL or a valid numeric CIK.")
    return query


def resolve_ticker(ticker: str, directory: dict) -> str:
    for company in directory.values():
        if company["ticker"].upper().replace(".", "-") == ticker:
            return str(company["cik_str"]).zfill(10)
    raise EdgarError(f"Ticker {ticker} was not found in the SEC directory. Try its numeric CIK.")


def annual_filings(cik: str, records: dict) -> list[Filing]:
    columns = ("form", "reportDate", "filingDate", "accessionNumber", "primaryDocument")
    filings = []
    for form, end, filed, accession, document in zip(*(records.get(key, []) for key in columns)):
        if form not in ANNUAL_FORMS or not ACCESSION.fullmatch(accession):
            continue
        try:
            end_date = date.fromisoformat(end)
            filed_date = date.fromisoformat(filed)
        except (TypeError, ValueError):
            continue
        if end_date <= filed_date:
            filings.append(Filing(cik, end_date, filed_date, form, accession, document))
    return filings


def latest_annual_filings(filings: list[Filing], count: int = 6) -> list[Filing]:
    # Keep the first original annual filing per period, including for dual-form filers.
    by_end = {}
    for filing in sorted(filings, key=lambda item: (item.filed, item.accession)):
        by_end.setdefault(filing.end, filing)
    return [by_end[end] for end in sorted(by_end, reverse=True)[:count]]


def get_annual_filings(cik: str, get_json) -> list[Filing]:
    submissions = get_json(f"{DATA}/submissions/CIK{cik}.json")["filings"]
    filings = annual_filings(cik, submissions["recent"])
    # The sixth period supplies the opening date for the oldest displayed year.
    for archive in sorted(submissions.get("files", []), key=lambda item: item["filingTo"], reverse=True):
        if len(latest_annual_filings(filings)) == 6:
            break
        records = get_json(f"{DATA}/submissions/{quote(archive['name'], safe='')}")
        filings.extend(annual_filings(cik, records))
    return latest_annual_filings(filings)
