import random
from collections import Counter
from datetime import date

from market_memory.dataset import months, sample_month
from market_memory.sec import Filing


def test_months_cover_january_2022_to_november_2026():
    out = months()
    assert (out[0], out[-1], len(out)) == ("2022-01", "2026-11", 59)


def filings(n, companies=None):
    companies = companies or list(range(n))
    return [
        Filing(companies[i], f"0000000000-26-{i:06d}", date(2026, 3, 1 + i % 28)) for i in range(n)
    ]


def accept(filing):
    return {"accession": filing.accession, "cik": filing.cik}, ""


def test_takes_the_first_n_eligible_filings_of_a_random_order():
    rows, rejected = sample_month(filings(100), random.Random(0), accept, n=40)
    assert len(rows) == 40 and rejected == Counter()


def test_the_same_seed_gives_the_same_sample():
    first, _ = sample_month(filings(100), random.Random(0), accept, n=40)
    again, _ = sample_month(list(reversed(filings(100))), random.Random(0), accept, n=40)
    assert first == again


def test_ineligible_filings_are_skipped_and_counted():
    def odd_only(filing):
        return (accept(filing)[0], "") if filing.cik % 2 else (None, "no EX-99.1 exhibit")

    rows, rejected = sample_month(filings(100), random.Random(0), odd_only, n=10)
    assert len(rows) == 10 and all(r["cik"] % 2 for r in rows)
    assert set(rejected) <= {"no EX-99.1 exhibit"}


def test_at_most_one_filing_per_company():
    rows, rejected = sample_month(
        filings(10, companies=[1] * 5 + [2] * 5), random.Random(0), accept
    )
    assert sorted(r["cik"] for r in rows) == [1, 2]
    assert rejected["company already sampled this month"] == 8


def test_a_short_month_takes_every_eligible_filing():
    rows, _ = sample_month(filings(7), random.Random(0), accept, n=40)
    assert len(rows) == 7


def test_filings_after_the_nth_are_never_checked():
    checked = []

    def counting(filing):
        checked.append(filing)
        return accept(filing)

    sample_month(filings(100), random.Random(0), counting, n=5)
    assert len(checked) == 5
