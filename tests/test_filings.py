import json
from datetime import date
from pathlib import Path

from market_memory import sec
from market_memory.sec import Filing, Sec

FIXTURES = Path(__file__).parent / "fixtures"


def client_with(tmp_path, pages):
    def fetch(url, headers):
        return pages[url]

    return Sec(tmp_path, "Test Person test@example.com", fetch=fetch, sleep=lambda s: None)


def submissions(rows):
    form, items, filed, accession = zip(*rows, strict=True)
    return {
        "form": list(form),
        "items": list(items),
        "filingDate": list(filed),
        "accessionNumber": list(accession),
    }


RECENT = submissions(
    [
        ("8-K", "2.02,9.01", "2024-10-31", "0000320193-24-000120"),
        ("8-K", "5.07", "2024-09-02", "0000320193-24-000110"),
        ("8-K/A", "2.02", "2024-08-03", "0000320193-24-000100"),
        ("10-Q", "", "2024-08-02", "0000320193-24-000090"),
        ("8-K", "2.02,9.01", "2024-08-01", "0000320193-24-000080"),
        ("8-K", "2.02", "2021-12-01", "0000320193-21-000010"),
    ]
)
OLDER = submissions([("8-K", "2.02", "2020-05-01", "0000320193-20-000005")])


def submissions_pages(files):
    url = sec.SUBMISSIONS_URL.format
    return {
        url(name="CIK0000320193.json"): json.dumps(
            {"filings": {"recent": RECENT, "files": files}}
        ).encode(),
        url(name="CIK0000320193-submissions-001.json"): json.dumps(OLDER).encode(),
    }


def test_only_8k_filings_with_item_2_02_in_range_are_kept(tmp_path):
    client = client_with(tmp_path, submissions_pages([]))
    filings = sec.earnings_filings(client, 320193, date(2022, 1, 1), date(2024, 12, 31))
    assert filings == [
        Filing(320193, "0000320193-24-000080", date(2024, 8, 1)),
        Filing(320193, "0000320193-24-000120", date(2024, 10, 31)),
    ]


def test_older_pages_are_read_when_they_overlap_the_range(tmp_path):
    extra = {
        "name": "CIK0000320193-submissions-001.json",
        "filingFrom": "2019-01-01",
        "filingTo": "2020-12-31",
    }
    client = client_with(tmp_path, submissions_pages([extra]))
    early = sec.earnings_filings(client, 320193, date(2020, 1, 1), date(2021, 12, 31))
    assert [f.accession for f in early] == ["0000320193-20-000005", "0000320193-21-000010"]


def test_older_pages_outside_the_range_are_not_fetched(tmp_path):
    extra = {
        "name": "CIK0000320193-submissions-002.json",
        "filingFrom": "2010-01-01",
        "filingTo": "2015-12-31",
    }
    client = client_with(tmp_path, submissions_pages([extra]))  # page 002 would raise KeyError
    assert len(sec.earnings_filings(client, 320193, date(2022, 1, 1), date(2024, 12, 31))) == 2


def test_company_tickers_keeps_the_first_ticker_per_company(tmp_path):
    rows = {
        "0": {"cik_str": 1652044, "ticker": "GOOGL", "title": "Alphabet Inc."},
        "1": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."},
        "2": {"cik_str": 1652044, "ticker": "GOOG", "title": "Alphabet Inc."},
    }
    client = client_with(tmp_path, {sec.TICKERS_URL: json.dumps(rows).encode()})
    assert sec.company_tickers(client) == {
        1652044: ("GOOGL", "Alphabet Inc."),
        320193: ("AAPL", "Apple Inc."),
    }


def index_url(accession):
    folder = accession.replace("-", "")
    return f"https://www.sec.gov/Archives/edgar/data/320193/{folder}/{accession}-index.htm"


def test_press_release_url_is_the_ex_99_1_exhibit(tmp_path):
    filing = Filing(320193, "0000320193-24-000120", date(2024, 10, 31))
    page = (FIXTURES / "filing-index.htm").read_bytes()
    client = client_with(tmp_path, {index_url(filing.accession): page})
    assert sec.press_release_url(client, filing) == (
        "https://www.sec.gov/Archives/edgar/data/320193/000032019324000120/"
        "a8-kex991q4202409282024.htm"
    )


def test_a_filing_without_ex_99_1_has_no_press_release(tmp_path):
    filing = Filing(320193, "0000320193-24-000120", date(2024, 10, 31))
    page = (FIXTURES / "filing-index.htm").read_bytes().replace(b"EX-99.1", b"EX-99.2")
    client = client_with(tmp_path, {index_url(filing.accession): page})
    assert sec.press_release_url(client, filing) is None


def test_company_names_include_former_names(tmp_path):
    data = {
        "name": "Chiron Real Estate Inc.",
        "formerNames": [{"name": "Global Medical REIT Inc.", "from": "2014", "to": "2025"}],
        "filings": {"recent": RECENT, "files": []},
    }
    url = sec.SUBMISSIONS_URL.format(name="CIK0001533615.json")
    client = client_with(tmp_path, {url: json.dumps(data).encode()})
    assert sec.company_names(client, 1533615) == [
        "Chiron Real Estate Inc.",
        "Global Medical REIT Inc.",
    ]
