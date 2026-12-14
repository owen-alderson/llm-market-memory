"""Build the study's dataset: the sample of earnings releases, their texts and their labels.

Follows the sample and eligibility rules in PREREGISTRATION.md (with Amendment 1):
``python -m market_memory.dataset``. Writes to data/:

- company_tickers.json: the SEC ticker list the sample was drawn from
- manifest.csv: one row per sampled filing, with its abnormal return and label
- texts.jsonl: the redacted and masked text of each filing
- build_report.json: candidates, rejections and shortfalls per month
"""

import csv
import hashlib
import json
import random
import sys
from collections import Counter, defaultdict
from collections.abc import Callable
from datetime import date
from pathlib import Path

from market_memory import prices, sec
from market_memory.redact import MAX_CHARS, mask_company, redact_dates
from market_memory.text import decode, html_to_text

# Ends on Nov 27, not Nov 30 (Amendment 2): the build ran before the Dec 14 close that
# filings from Nov 28 to 30 need.
START, END = date(2022, 1, 1), date(2026, 11, 27)
PER_MONTH = 40
MIN_CHARS = 500  # Amendment 1: releases published as images convert to almost no text
SEED = 0

DATA_DIR = Path("data")
CACHE_DIR = DATA_DIR / "cache"


def months(start: date = START, end: date = END) -> list[str]:
    out, year, month = [], start.year, start.month
    while (year, month) <= (end.year, end.month):
        out.append(f"{year}-{month:02d}")
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return out


def sample_month(
    candidates: list[sec.Filing],
    rng: random.Random,
    check: Callable[[sec.Filing], tuple[dict | None, str]],
    n: int = PER_MONTH,
) -> tuple[list[dict], Counter]:
    """Shuffle the month's filings and keep the first n eligible ones, one per company.

    Taking the first n eligible filings of a random order is the same as drawing n uniformly
    at random from the eligible filings. ``check`` returns (row, "") for an eligible filing and
    (None, reason) otherwise. Filings after the n-th are never checked.
    """
    order = sorted(candidates, key=lambda f: (f.filing_date, f.accession))
    rng.shuffle(order)
    rows, rejected, companies = [], Counter(), set()
    for filing in order:
        if len(rows) == n:
            break
        if filing.cik in companies:
            rejected["company already sampled this month"] += 1
            continue
        row, reason = check(filing)
        if row is None:
            rejected[reason] += 1
            continue
        rows.append(row)
        companies.add(filing.cik)
    return rows, rejected


def build(data_dir: Path = DATA_DIR, cache_dir: Path = CACHE_DIR) -> dict:
    client = sec.Sec(cache_dir, sec.user_agent())
    companies = sec.company_tickers(client)

    by_month: dict[str, list[sec.Filing]] = defaultdict(list)
    for i, cik in enumerate(sorted(companies), 1):
        try:
            filings = sec.earnings_filings(client, cik, START, END)
        except sec.SecError as e:
            print(f"skipping CIK {cik}: {e}", file=sys.stderr)
            continue
        for filing in filings:
            by_month[filing.filing_date.strftime("%Y-%m")].append(filing)
        if i % 500 == 0:
            print(f"listed filings for {i} of {len(companies)} companies", file=sys.stderr)

    spy = prices.closes("SPY", cache_dir / "prices", refresh=True)
    last = max(f.filing_date for fs in by_month.values() for f in fs)
    t = prices.event_day(last, spy.index)
    if t is None or t + prices.WINDOW >= len(spy):
        raise SystemExit(
            f"SPY prices end on {spy.index[-1]:%Y-%m-%d}, but filings up to {last} need "
            f"{prices.WINDOW} more trading days of prices. Run again after those closes."
        )

    def check(filing: sec.Filing) -> tuple[dict | None, str]:
        url = sec.press_release_url(client, filing)
        if url is None:
            return None, "no EX-99.1 exhibit"
        text = html_to_text(decode(client.get(url)))
        if len(text) < MIN_CHARS:
            return None, f"fewer than {MIN_CHARS} characters of text"
        ticker, _ = companies[filing.cik]
        stock = prices.closes(ticker, cache_dir / "prices")
        ar = prices.abnormal_return(stock, spy, filing.filing_date)
        if ar is None:
            return None, "missing prices around the filing"
        redacted = redact_dates(text)
        masked = mask_company(redacted, sec.company_names(client, filing.cik), ticker)
        return {
            "accession": filing.accession,
            "cik": filing.cik,
            "ticker": ticker,
            "filing_date": filing.filing_date.isoformat(),
            "abnormal_return": round(ar, 6),
            "beat": int(ar > 0),
            "redacted": redacted[:MAX_CHARS],
            "masked": masked[:MAX_CHARS],
        }, ""

    rng = random.Random(SEED)
    rows, report = [], {}
    for month in months():
        sampled, rejected = sample_month(by_month.get(month, []), rng, check)
        rows += sampled
        report[month] = {
            "candidates": len(by_month.get(month, [])),
            "sampled": len(sampled),
            "shortfall": PER_MONTH - len(sampled),
            "rejected": dict(rejected),
        }
        print(f"{month}: {len(sampled)} sampled", file=sys.stderr)

    return write(rows, report, client, data_dir)


def write(rows: list[dict], report: dict, client: sec.Sec, data_dir: Path) -> dict:
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "company_tickers.json").write_bytes(client.get(sec.TICKERS_URL))
    fields = ["accession", "cik", "ticker", "filing_date", "abnormal_return", "beat"]
    with open(data_dir / "manifest.csv", "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    with open(data_dir / "texts.jsonl", "w") as f:
        for row in rows:
            texts = {k: row[k] for k in ("accession", "redacted", "masked")}
            f.write(json.dumps(texts, ensure_ascii=False) + "\n")
    summary = {
        "filings": len(rows),
        "beat_share": round(sum(r["beat"] for r in rows) / len(rows), 4) if rows else None,
        "manifest_sha256": hashlib.sha256((data_dir / "manifest.csv").read_bytes()).hexdigest(),
        "months": report,
    }
    (data_dir / "build_report.json").write_text(json.dumps(summary, indent=2) + "\n")
    return summary


if __name__ == "__main__":
    result = build()
    short = {m: r["shortfall"] for m, r in result["months"].items() if r["shortfall"]}
    print(f"{result['filings']} filings, {result['beat_share']:.1%} beat SPY")
    print(f"months short of {PER_MONTH}: {short or 'none'}")
    print(f"manifest sha256: {result['manifest_sha256']}")
