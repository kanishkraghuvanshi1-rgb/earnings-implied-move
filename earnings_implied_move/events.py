"""Build a table with one row per earnings report and the move it caused.

The maths is simple. The part that is easy to get wrong is picking which
two closing prices to measure between; timing.py handles that.
"""
from __future__ import annotations

from dataclasses import dataclass, fields

import pandas as pd

from . import timing
from . import volatility as vol

MIN_REPORTS = 8


@dataclass(frozen=True)
class EarningsEvent:
    ticker: str
    event_date: pd.Timestamp
    session: str
    close_before_date: pd.Timestamp
    close_after_date: pd.Timestamp
    close_before: float
    close_after: float
    baseline_vol: float
    expected_move: float
    realized_move: float
    signed_move: float
    jump_ratio: float
    excess_jump_variance: float
    event_index: int


def clean_close(prices: pd.DataFrame, column: str = "Close") -> pd.Series:
    """Closing prices with blanks and repeated dates removed, oldest first."""
    close = prices[column].astype(float).dropna()
    return close[~close.index.duplicated(keep="last")].sort_index()


def _bracketing_sessions(
    sessions: pd.DatetimeIndex, event_day: pd.Timestamp, session_type: str
) -> tuple[int, int] | None:
    """Positions of the last close before the news and the first close after it."""
    if session_type == timing.AFTER_CLOSE:
        # The news comes out after this day's close, so this close is still
        # clean. Also works if the date falls on a weekend or holiday.
        before = int(sessions.searchsorted(event_day, side="right")) - 1
        after = before + 1
    else:
        # The news is out before the open, so this day already reacts to it.
        after = int(sessions.searchsorted(event_day, side="left"))
        before = after - 1

    if before < 0 or after >= len(sessions) or after <= before:
        return None
    return before, after


def bracketed_reports(
    ticker: str, sessions: pd.DatetimeIndex, earnings: pd.DataFrame
) -> list[tuple[timing.ReportTime, int, int]]:
    """Every report inside the price history, with its two close positions."""
    out = []
    for report in timing.report_times(ticker, earnings):
        # Skip reports with no usable time, reports from before the price
        # history starts, and future ones.
        if report.session is None or not sessions[0] <= report.day <= sessions[-1]:
            continue
        bracket = _bracketing_sessions(sessions, report.day, report.session)
        if bracket is not None:
            out.append((report, *bracket))
    return out


def reaction_days(ticker: str, sessions: pd.DatetimeIndex, earnings: pd.DataFrame) -> pd.DatetimeIndex:
    """The days this stock reacted to a report. These are not normal days."""
    found = bracketed_reports(ticker, sessions, earnings)
    return pd.DatetimeIndex([sessions[after] for _, _, after in found])


def build_events_for_ticker(
    ticker: str,
    prices: pd.DataFrame,
    earnings: pd.DataFrame,
    window: int = vol.BASELINE_WINDOW,
    buffer: int = vol.BASELINE_BUFFER,
    skip_past_reports: bool = True,
) -> list[EarningsEvent]:
    """Measure the move for every report of one stock that has enough data.

    `skip_past_reports=False` leaves earlier earnings days in the baseline.
    It is only there to show how much that would change the results.
    """
    close = clean_close(prices)
    if close.empty:
        return []

    sessions = pd.DatetimeIndex(close.index)
    returns = vol.log_returns(close)

    skip_dates = reaction_days(ticker, sessions, earnings) if skip_past_reports else None

    events: list[EarningsEvent] = []
    for report, before, after in bracketed_reports(ticker, sessions, earnings):
        baseline = vol.baseline_vol(
            returns, anchor_date=sessions[before], window=window, buffer=buffer, skip_dates=skip_dates
        )
        if not pd.notna(baseline) or baseline <= 0:
            # Not enough earlier prices to know what a normal day looks like.
            continue

        close_before, close_after = float(close.iloc[before]), float(close.iloc[after])
        expected = vol.expected_one_day_move(baseline)
        realized = vol.realized_earnings_move(close_before, close_after)
        events.append(
            EarningsEvent(
                ticker=ticker,
                event_date=report.day,
                session=report.session,
                close_before_date=sessions[before],
                close_after_date=sessions[after],
                close_before=close_before,
                close_after=close_after,
                baseline_vol=baseline,
                expected_move=expected,
                realized_move=realized,
                signed_move=close_after / close_before - 1.0,
                jump_ratio=vol.jump_ratio(realized, expected),
                excess_jump_variance=vol.excess_jump_variance(realized, expected),
                # 0 for the stock's first usable report, 1 for the next, ...
                event_index=len(events),
            )
        )
    return events


def build_event_table(
    data: dict[str, tuple[pd.DataFrame, pd.DataFrame]],
    window: int = vol.BASELINE_WINDOW,
    buffer: int = vol.BASELINE_BUFFER,
    skip_past_reports: bool = True,
) -> pd.DataFrame:
    """One row per measured report, across all stocks."""
    rows = [
        event
        for ticker, (prices, earnings) in data.items()
        for event in build_events_for_ticker(
            ticker, prices, earnings, window=window, buffer=buffer, skip_past_reports=skip_past_reports
        )
    ]
    columns = [f.name for f in fields(EarningsEvent)]
    if not rows:
        return pd.DataFrame(columns=columns)
    return pd.DataFrame(rows, columns=columns).sort_values(["ticker", "event_date"]).reset_index(drop=True)


def count_past_report_in_window(
    data: dict[str, tuple[pd.DataFrame, pd.DataFrame]],
    table: pd.DataFrame,
    window: int = vol.BASELINE_WINDOW,
    buffer: int = vol.BASELINE_BUFFER,
) -> int:
    """How many reports have an earlier earnings day in the plain window.

    The plain window is the last `window` days before the gap with nothing
    skipped.
    """
    count = 0
    for ticker, group in table.groupby("ticker"):
        prices, earnings = data[ticker]
        returns = vol.log_returns(clean_close(prices))
        days = reaction_days(ticker, pd.DatetimeIndex(clean_close(prices).index), earnings)
        for anchor in group["close_before_date"]:
            win = vol.baseline_window_returns(returns, anchor, window=window, buffer=buffer)
            count += bool(win.index.isin(days).any())
    return count


def short_history(table: pd.DataFrame, tickers: list[str], minimum: int = MIN_REPORTS) -> dict[str, int]:
    """Stocks with fewer usable reports than `minimum`, and how many they have."""
    counts = table["ticker"].value_counts()
    return {t: int(counts.get(t, 0)) for t in tickers if counts.get(t, 0) < minimum}
