"""Draw the random sample of redacted releases that is checked by hand before any model runs.

Writes audit/sample.jsonl. Companies are drawn at random from the SEC ticker list, then one of
each company's earnings releases from January 2022 to November 2026, until there are 50.
"""

import json
import random
from datetime import date
from pathlib import Path

from market_memory import sec
from market_memory.redact import MAX_CHARS, mask_company, redact_dates
from market_memory.text import decode, html_to_text

SAMPLE_SIZE = 50
START, END = date(2022, 1, 1), date(2026, 11, 30)


def main() -> None:
    client = sec.Sec(Path("data/cache"), sec.user_agent())
    companies = sec.company_tickers(client)
    rng = random.Random(0)
    ciks = sorted(companies)
    rng.shuffle(ciks)
    rows = []
    for cik in ciks:
        filings = sec.earnings_filings(client, cik, START, END)
        if not filings:
            continue
        filing = rng.choice(filings)
        url = sec.press_release_url(client, filing)
        if url is None:
            continue
        ticker, name = companies[cik]
        names = sec.company_names(client, cik)
        text = html_to_text(decode(client.get(url)))
        redacted = redact_dates(text)
        rows.append(
            {
                "accession": filing.accession,
                "filing_date": filing.filing_date.isoformat(),
                "ticker": ticker,
                "name": name,
                "redacted": redacted[:MAX_CHARS],
                "masked": mask_company(redacted, names, ticker)[:MAX_CHARS],
            }
        )
        if len(rows) == SAMPLE_SIZE:
            break
    out = Path("audit/sample.jsonl")
    out.write_text("".join(json.dumps(row) + "\n" for row in rows))
    print(f"wrote {len(rows)} releases to {out}")


if __name__ == "__main__":
    main()
