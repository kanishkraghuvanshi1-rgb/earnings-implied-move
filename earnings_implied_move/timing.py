"""Work out when each report came out: before the open or after the close.

This decides which two closing prices the earnings move is measured between.
Yahoo's report times are mostly right, but some are missing, stamped the
evening before, or simply wrong, so each one is checked here first.
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

BEFORE_OPEN = "BMO"
AFTER_CLOSE = "AMC"

_NOON = 12
_MARKET_OPEN = pd.Timedelta(hours=9, minutes=30)
_MARKET_CLOSE = pd.Timedelta(hours=16)
_EVENING = pd.Timedelta(hours=18)

# A stock needs this many reports with a clear time, and this share of them
# at the same time of day, before that counts as its usual timing.
_MIN_CLEAR_REPORTS = 4
_USUAL_SHARE = 0.8

# Report times that Yahoo has wrong, checked against the company's own site.
# Yahoo's time -> (right time in New York, source).
TIME_FIXES: dict[tuple[str, str], tuple[str, str]] = {
    ("ASML", "2026-07-13 20:00"): (
        "2026-07-15 01:00",
        "https://www.asml.com/news/press-releases/2026/q2-2026-financial-results",
    ),
}


@dataclass(frozen=True)
class ReportTime:
    stamp: pd.Timestamp  # the time Yahoo gives
    day: pd.Timestamp  # the report date used
    session: str | None  # BMO, AMC, or None if it can't be worked out
    note: str  # empty when Yahoo's time was fine as it was


def classify_session(timestamp: pd.Timestamp) -> str:
    """"BMO" (before the market opens) or "AMC" (after the market closes)."""
    return AFTER_CLOSE if timestamp.hour >= _NOON else BEFORE_OPEN


def _time_is_clear(stamp: pd.Timestamp) -> bool:
    """False for midnight and for times while the market is open.

    Exactly midnight usually means "no time given". Big companies also
    almost never plan a report for the middle of the trading day, so a time
    like 12:00 is usually a filler.
    """
    clock = stamp - stamp.normalize()
    return clock != pd.Timedelta(0) and not (_MARKET_OPEN <= clock < _MARKET_CLOSE)


def _day_and_session(stamp: pd.Timestamp) -> tuple[pd.Timestamp, str]:
    """Date and session for a clear time.

    Evening times (18:00 or later) are how Yahoo shows companies in Taiwan
    and Europe that report overnight in New York. They count as before the
    open on the next day.
    """
    if stamp - stamp.normalize() >= _EVENING:
        return stamp.normalize() + pd.Timedelta(days=1), BEFORE_OPEN
    return stamp.normalize(), classify_session(stamp)


def usual_session(stamps: pd.DatetimeIndex) -> str | None:
    """When this stock normally reports, or None if there is no clear habit."""
    sessions = [_day_and_session(s)[1] for s in stamps if _time_is_clear(s)]
    if len(sessions) < _MIN_CLEAR_REPORTS:
        return None
    for session in (BEFORE_OPEN, AFTER_CLOSE):
        if sessions.count(session) / len(sessions) >= _USUAL_SHARE:
            return session
    return None


def report_times(ticker: str, earnings: pd.DataFrame) -> list[ReportTime]:
    """Date and session for every report, oldest first."""
    stamps = pd.DatetimeIndex(earnings.index)
    if stamps.tz is not None:
        stamps = stamps.tz_localize(None)
    stamps = stamps[~stamps.duplicated(keep="first")].sort_values()
    usual = usual_session(stamps)

    out = []
    for stamp in stamps:
        fix = TIME_FIXES.get((ticker, stamp.strftime("%Y-%m-%d %H:%M")))
        if fix:
            day, session = _day_and_session(pd.Timestamp(fix[0]))
            note = f"date corrected from the company's site: {fix[1]}"
        elif _time_is_clear(stamp):
            day, session = _day_and_session(stamp)
            if day != stamp.normalize():
                note = "evening time, counted as before the open the next day"
            elif usual and session != usual:
                note = "not this stock's usual time of day, Yahoo's time kept"
            else:
                note = ""
        elif usual:
            day, session = stamp.normalize(), usual
            note = "midnight or mid-session time, used this stock's usual timing"
        else:
            day, session = stamp.normalize(), None
            note = "NOT RESOLVED: midnight or mid-session time and no usual timing, left out"
        out.append(ReportTime(stamp, day, session, note))
    return sorted(out, key=lambda r: r.day)


def time_notes(ticker: str, prices: pd.DataFrame, earnings: pd.DataFrame) -> pd.DataFrame:
    """The reports inside the price history whose time needed a closer look."""
    first, last = prices.index[0], prices.index[-1]
    rows = [
        {"ticker": ticker, "yahoo_time": r.stamp, "date_used": r.day.date(), "session": r.session,
         "note": r.note}
        for r in report_times(ticker, earnings)
        if r.note and first <= r.day <= last
    ]
    return pd.DataFrame(rows, columns=["ticker", "yahoo_time", "date_used", "session", "note"])
