"""SEC EDGAR client: cached on disk, rate limited, and identified by the user's own contact."""

import gzip
import json
import os
import ssl
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import date
from html.parser import HTMLParser
from pathlib import Path

import certifi

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/{name}"
ARCHIVES_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{folder}/{name}"

USER_AGENT_VAR = "MARKET_MEMORY_USER_AGENT"
MIN_INTERVAL = 0.11  # the SEC allows at most 10 requests a second
RETRY_WAITS = (2, 8, 30)  # seconds to wait before each retry of a transient failure


class SecError(Exception):
    pass


class TransientSecError(SecError):
    """A failure worth retrying: a dropped connection, a timeout, 429 or a server error."""


def user_agent() -> str:
    """The contact the SEC asks every automated client to send, read from the environment."""
    value = os.environ.get(USER_AGENT_VAR, "").strip()
    if "@" not in value:
        raise SecError(
            f"Set {USER_AGENT_VAR} to your name and email, which the SEC requires of "
            f'automated clients: export {USER_AGENT_VAR}="Your Name you@example.com"'
        )
    return value


def _urllib_fetch(url: str, headers: dict) -> bytes:
    request = urllib.request.Request(url, headers=headers)
    # certifi's CA bundle: python.org builds on macOS ship without system certificates.
    context = ssl.create_default_context(cafile=certifi.where())
    try:
        with urllib.request.urlopen(request, timeout=30, context=context) as response:
            body = response.read()
            if response.headers.get("Content-Encoding") == "gzip":
                body = gzip.decompress(body)
            return body
    except urllib.error.HTTPError as e:
        error = TransientSecError if e.code == 429 or e.code >= 500 else SecError
        raise error(_http_message(e.code, url)) from e
    except urllib.error.URLError as e:
        raise TransientSecError(f"Could not reach the SEC ({e.reason}).") from e
    except OSError as e:  # a timeout or reset while reading the body
        raise TransientSecError(f"The connection to the SEC failed ({e}).") from e


def _http_message(code: int, url: str) -> str:
    if code == 403:
        return f"The SEC refused the request (403). Check {USER_AGENT_VAR} has a name and email."
    if code == 404:
        return f"Not found on EDGAR: {url}"
    if code == 429:
        return "The SEC rate-limited this machine (429). Wait a few minutes and try again."
    return f"SEC returned HTTP {code} for {url}"


class Sec:
    """Fetches EDGAR URLs once and keeps them on disk.

    Filings never change once made, so a cached copy is reused for good. That also keeps a
    dataset build reproducible: a second run reads exactly what the first one fetched.
    `fetch(url, headers) -> bytes`, `clock` and `sleep` are injectable so tests never touch
    the network.
    """

    def __init__(
        self,
        cache_dir: Path,
        user_agent: str,
        fetch=_urllib_fetch,
        clock=time.monotonic,
        sleep=time.sleep,
    ):
        self.cache_dir, self.user_agent = Path(cache_dir), user_agent
        self._fetch, self._clock, self._sleep = fetch, clock, sleep
        self._last_request: float | None = None

    def get(self, url: str) -> bytes:
        path = self.cache_dir / url.split("://", 1)[1]
        if path.exists():
            return path.read_bytes()
        body = self._request(url)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
        return body

    def _request(self, url: str) -> bytes:
        if self._last_request is not None:
            wait = MIN_INTERVAL - (self._clock() - self._last_request)
            if wait > 0:
                self._sleep(wait)
        headers = {"User-Agent": self.user_agent, "Accept-Encoding": "gzip"}
        for wait in RETRY_WAITS:
            self._last_request = self._clock()
            try:
                return self._fetch(url, headers)
            except TransientSecError:
                self._sleep(wait)
        self._last_request = self._clock()
        return self._fetch(url, headers)


@dataclass(frozen=True)
class Filing:
    cik: int
    accession: str
    filing_date: date


def company_tickers(client: Sec) -> dict[int, tuple[str, str]]:
    """CIK -> (ticker, name), keeping the first ticker the SEC lists for each company."""
    rows = json.loads(client.get(TICKERS_URL)).values()
    companies: dict[int, tuple[str, str]] = {}
    for row in rows:
        companies.setdefault(int(row["cik_str"]), (row["ticker"], row["title"]))
    return companies


def company_names(client: Sec, cik: int) -> list[str]:
    """The company's current name and every name it has filed under before."""
    data = json.loads(client.get(SUBMISSIONS_URL.format(name=f"CIK{cik:010d}.json")))
    return [data["name"]] + [former["name"] for former in data.get("formerNames", [])]


def earnings_filings(client: Sec, cik: int, start: date, end: date) -> list[Filing]:
    """The company's 8-K filings (not amendments) that report Item 2.02, filed in [start, end].

    The submissions file holds the most recent filings; older ones sit in extra pages, which
    are fetched only when their date range overlaps the one asked for.
    """
    data = json.loads(client.get(SUBMISSIONS_URL.format(name=f"CIK{cik:010d}.json")))
    pages = [data["filings"]["recent"]]
    for extra in data["filings"].get("files", []):
        if extra["filingFrom"] <= end.isoformat() and extra["filingTo"] >= start.isoformat():
            pages.append(json.loads(client.get(SUBMISSIONS_URL.format(name=extra["name"]))))
    filings = []
    for page in pages:
        columns = page["form"], page["items"], page["filingDate"], page["accessionNumber"]
        rows = zip(*columns, strict=True)
        for form, items, filed, accession in rows:
            day = date.fromisoformat(filed)
            if form == "8-K" and "2.02" in items.split(",") and start <= day <= end:
                filings.append(Filing(cik, accession, day))
    return sorted(filings, key=lambda f: (f.filing_date, f.accession))


class _FileTable(HTMLParser):
    """Collects (type, href) for each document row of a filing's index page."""

    def __init__(self):
        super().__init__()
        self.rows: list[tuple[str, str | None]] = []
        self._cells: list[str] | None = None
        self._href: str | None = None
        self._in_cell = False

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self._cells, self._href = [], None
        elif tag == "td" and self._cells is not None:
            self._cells.append("")
            self._in_cell = True
        elif tag == "a" and self._in_cell and self._href is None:
            self._href = dict(attrs).get("href")

    def handle_endtag(self, tag):
        if tag == "td":
            self._in_cell = False
        elif tag == "tr" and self._cells:
            if len(self._cells) >= 4:
                self.rows.append((self._cells[3].strip(), self._href))
            self._cells = None

    def handle_data(self, data):
        if self._in_cell and self._cells:
            self._cells[-1] += data


def press_release_url(client: Sec, filing: Filing) -> str | None:
    """The URL of the filing's EX-99.1 exhibit, or None if it has none."""
    folder = filing.accession.replace("-", "")
    index = ARCHIVES_URL.format(cik=filing.cik, folder=folder, name=f"{filing.accession}-index.htm")
    table = _FileTable()
    table.feed(client.get(index).decode("utf-8", errors="replace"))
    for doc_type, href in table.rows:
        if doc_type == "EX-99.1" and href:
            return "https://www.sec.gov" + href.removeprefix("/ix?doc=")
    return None
