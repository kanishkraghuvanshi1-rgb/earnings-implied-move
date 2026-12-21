"""The volatility maths.

Volatility is how much a stock normally moves around from day to day. The
idea here is simple: work out the size of a normal day from calm trading
days, then see how many normal days' worth of movement happened on the
earnings report.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

TRADING_DAYS_PER_YEAR = 252
# How many normal days to use. About 3 months: enough days for a steady
# number, but recent enough to describe how the stock trades now.
BASELINE_WINDOW = 60
# Trading days left out right before the report. See baseline_window_returns.
BASELINE_BUFFER = 5


def log_returns(close: pd.Series) -> pd.Series:
    """Daily log returns. They add up across days, which plain % changes don't."""
    return np.log(close / close.shift(1)).dropna()


def annualize_vol(daily_return_stdev: float, trading_days: int = TRADING_DAYS_PER_YEAR) -> float:
    """Turn a daily volatility into a yearly one, the way options are quoted."""
    return float(daily_return_stdev * np.sqrt(trading_days))


def realized_vol(returns: pd.Series, trading_days: int = TRADING_DAYS_PER_YEAR) -> float:
    """Yearly volatility from a set of daily returns.

    Uses the sample standard deviation (ddof=1) because this is an estimate
    from a small number of days.
    """
    if len(returns) < 2:
        return float("nan")
    return annualize_vol(float(returns.std(ddof=1)), trading_days=trading_days)


def baseline_window_returns(
    returns: pd.Series,
    anchor_date: pd.Timestamp,
    window: int = BASELINE_WINDOW,
    buffer: int = BASELINE_BUFFER,
    skip_dates: pd.DatetimeIndex | None = None,
) -> pd.Series:
    """The normal days used to judge one report.

    `anchor_date` is the last close before the news. Start from the days
    before it and:

      1. leave out the last `buffer` trading days, since traders are already
         getting ready for the report then
      2. leave out `skip_dates`, the days the stock reacted to earlier
         reports. A quarter is about 63 trading days, so without this the
         window usually contains the previous earnings move, and that is not
         a normal day
      3. keep the most recent `window` days of what is left

    Returns an empty series if there aren't enough days.
    """
    if buffer < 0 or window < 2:
        raise ValueError("window must be >= 2 and buffer must be >= 0")

    prior = returns.loc[returns.index < anchor_date]
    if buffer:
        prior = prior.iloc[:-buffer]
    if skip_dates is not None:
        prior = prior[~prior.index.isin(skip_dates)]
    if len(prior) < window:
        return prior.iloc[0:0]
    return prior.iloc[-window:]


def baseline_vol(
    returns: pd.Series,
    anchor_date: pd.Timestamp,
    window: int = BASELINE_WINDOW,
    buffer: int = BASELINE_BUFFER,
    trading_days: int = TRADING_DAYS_PER_YEAR,
    skip_dates: pd.DatetimeIndex | None = None,
) -> float:
    """Normal yearly volatility going into a report. NaN if history is short."""
    win = baseline_window_returns(returns, anchor_date, window=window, buffer=buffer, skip_dates=skip_dates)
    if win.empty:
        return float("nan")
    return realized_vol(win, trading_days=trading_days)


def without_biggest_day(window_returns: pd.Series) -> tuple[pd.Series, pd.Timestamp]:
    """Drop the one day with the largest move, up or down. Also returns its date.

    One huge day can make every other day in the window look more volatile
    than it was. Nothing takes its place, so 60 days become 59.
    """
    day = window_returns.abs().idxmax()
    return window_returns.drop(day), day


def expected_one_day_move(annual_vol: float, trading_days: int = TRADING_DAYS_PER_YEAR) -> float:
    """The size of a normal day: one standard deviation ("1 sigma").

    This is on purpose not the average absolute move, which is about 0.8
    sigma. Keeping 1 sigma means the jump ratio reads as "how many sigmas".
    """
    return float(annual_vol / np.sqrt(trading_days))


def realized_earnings_move(close_before: float, close_after: float) -> float:
    """How far the stock moved over the report, up or down, as a plain %."""
    return float(abs(close_after / close_before - 1.0))


def jump_ratio(realized_move: float, expected_move: float) -> float:
    """The earnings move divided by a normal day. 4.0 means four normal days."""
    if expected_move <= 0 or not np.isfinite(expected_move):
        return float("nan")
    return float(realized_move / expected_move)


def excess_jump_variance(realized_move: float, expected_move: float) -> float:
    """Extra variance the report added on top of a normal day.

    Variance is volatility squared. Unlike volatility it can be added and
    subtracted, so this is the earnings day minus a normal day. It is
    negative when the report moved the stock less than a normal day.
    """
    return float(realized_move**2 - expected_move**2)
