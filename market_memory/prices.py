"""Adjusted daily closes from Yahoo Finance, and the outcome label defined in PREREGISTRATION.md."""

from datetime import date
from pathlib import Path

import pandas as pd

HISTORY_START = "2021-11-01"  # 10 trading days before the first filing, with room to spare
HISTORY_END = "2027-01-01"  # exclusive
WINDOW = 10  # trading days of prices required on each side of the filing
HORIZON = 5  # the abnormal return runs to the close this many trading days after t


def _yahoo(ticker: str) -> pd.Series:
    import yfinance as yf  # only needed to download, so imported here

    data = yf.download(
        ticker, start=HISTORY_START, end=HISTORY_END, auto_adjust=True, progress=False
    )
    if data.empty:
        return pd.Series(dtype=float)
    return data["Close"].squeeze("columns").dropna()


def closes(ticker: str, cache_dir: Path, refresh: bool = False, download=_yahoo) -> pd.Series:
    """Daily closes adjusted for splits and dividends, cached on disk as one CSV per ticker.

    A ticker Yahoo has no data for is cached as an empty file, so it is not asked for again.
    """
    path = Path(cache_dir) / f"{ticker}.csv"
    if path.exists() and not refresh:
        if path.stat().st_size == 0:
            return pd.Series(dtype=float)
        return pd.read_csv(path, index_col=0, parse_dates=True).iloc[:, 0]
    series = download(ticker)
    path.parent.mkdir(parents=True, exist_ok=True)
    if series.empty:
        path.write_text("")
    else:
        series.rename("close").to_csv(path, index_label="date")
    return series


def event_day(filed: date, calendar: pd.DatetimeIndex) -> int | None:
    """Position of t, the filing date or the next trading day after it, in the calendar."""
    pos = int(calendar.searchsorted(pd.Timestamp(filed)))
    return pos if pos < len(calendar) else None


def abnormal_return(stock: pd.Series, spy: pd.Series, filed: date) -> float | None:
    """Stock return minus SPY return, from the close before t to the close HORIZON days after.

    SPY's dates are the trading calendar. Returns None if the stock is missing a close on any
    trading day from WINDOW days before t to WINDOW days after it, which makes the filing
    ineligible.
    """
    calendar = spy.index
    t = event_day(filed, calendar)
    if t is None or t - WINDOW < 0 or t + WINDOW >= len(calendar):
        return None
    window = stock.reindex(calendar[t - WINDOW : t + WINDOW + 1])
    if window.isna().any():
        return None
    before, after = calendar[t - 1], calendar[t + HORIZON]
    stock_return = window[after] / window[before] - 1
    spy_return = spy[after] / spy[before] - 1
    return float(stock_return - spy_return)
