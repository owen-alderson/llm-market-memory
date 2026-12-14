from datetime import date

import pandas as pd
import pytest

from market_memory import prices
from market_memory.prices import abnormal_return, closes, event_day

# 30 weekdays from Monday 2024-03-04; the 11th (index 10) is Monday 2024-03-18.
CALENDAR = pd.bdate_range("2024-03-04", periods=30)
SPY = pd.Series(100.0, index=CALENDAR)


def stock_rising_after(day_index: int, jump: float) -> pd.Series:
    values = [50.0 if i < day_index else 50.0 * (1 + jump) for i in range(len(CALENDAR))]
    return pd.Series(values, index=CALENDAR)


def test_event_day_is_the_filing_date_or_the_next_trading_day():
    assert CALENDAR[event_day(date(2024, 3, 18), CALENDAR)] == pd.Timestamp("2024-03-18")
    # Saturday 2024-03-16 -> Monday 2024-03-18
    assert CALENDAR[event_day(date(2024, 3, 16), CALENDAR)] == pd.Timestamp("2024-03-18")


def test_abnormal_return_runs_from_the_close_before_t_to_five_days_after():
    # Stock up 10% on t itself, SPY flat: the window starting the day before t catches it.
    stock = stock_rising_after(day_index=10, jump=0.10)
    assert abnormal_return(stock, SPY, date(2024, 3, 18)) == pytest.approx(0.10)


def test_abnormal_return_subtracts_the_market():
    stock = stock_rising_after(day_index=10, jump=0.10)
    spy = pd.Series([100.0] * 10 + [104.0] * 20, index=CALENDAR)
    assert abnormal_return(stock, spy, date(2024, 3, 18)) == pytest.approx(0.06)


def test_a_move_after_the_horizon_is_not_counted():
    stock = stock_rising_after(day_index=16, jump=0.10)  # t is index 10, t+5 is index 15
    assert abnormal_return(stock, SPY, date(2024, 3, 18)) == pytest.approx(0.0)


def test_a_missing_close_inside_the_window_makes_the_filing_ineligible():
    stock = stock_rising_after(10, 0.1).drop(CALENDAR[3])
    assert abnormal_return(stock, SPY, date(2024, 3, 18)) is None


def test_too_little_history_on_either_side_makes_the_filing_ineligible():
    stock = stock_rising_after(10, 0.1)
    assert abnormal_return(stock, SPY, date(2024, 3, 8)) is None  # t is index 4
    assert abnormal_return(stock, SPY, date(2024, 4, 5)) is None  # t is index 24


def test_closes_are_cached_but_empty_results_are_asked_for_again(tmp_path):
    calls = []

    def download(ticker):
        calls.append(ticker)
        return SPY.copy() if ticker == "SPY" else pd.Series(dtype=float)

    first = closes("SPY", tmp_path, download=download)
    again = closes("SPY", tmp_path, download=download)
    pd.testing.assert_series_equal(first, again, check_names=False, check_freq=False)
    assert closes("GONE", tmp_path, download=download).empty
    assert closes("GONE", tmp_path, download=download).empty
    assert calls == ["SPY", "GONE", "GONE"]


def test_refresh_downloads_again(tmp_path):
    calls = []

    def download(ticker):
        calls.append(ticker)
        return SPY.copy()

    closes("SPY", tmp_path, download=download)
    closes("SPY", tmp_path, refresh=True, download=download)
    assert calls == ["SPY", "SPY"]


def test_window_and_horizon_match_the_preregistration():
    assert (prices.WINDOW, prices.HORIZON) == (10, 5)
