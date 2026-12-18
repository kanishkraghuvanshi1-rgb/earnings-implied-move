"""Turn (prices, earnings dates) into a table of measured earnings jumps.

The fiddly part is not the arithmetic, it's deciding *which two closes*
bracket a given print. See `classify_session`.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

import pandas as pd

from . import volatility as vol

# A report timestamped at or after this hour (exchange local time) is
# treated as after-the-close.
_AFTERNOON_HOUR = 12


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
    jump_ratio: float
    excess_jump_variance: float
    event_index: int


def classify_session(timestamp: pd.Timestamp) -> str:
    """"BMO" (before market open) or "AMC" (after market close).

    Yahoo timestamps the announcement in exchange-local time. US large
    caps overwhelmingly report either pre-open (~06:00-09:00) or
    post-close (16:00-17:00); a noon cutoff separates them cleanly.

    This matters because it determines which session absorbs the news. An
    AMC print on Tuesday is priced in Wednesday's session, so the move is
    Tue close -> Wed close. A BMO print on Tuesday is priced that same
    Tuesday, so the move is Mon close -> Tue close. Getting this backwards
    shifts half the sample by one day and washes out the very jump we're
    trying to measure.
    """
    return "AMC" if timestamp.hour >= _AFTERNOON_HOUR else "BMO"


def _bracketing_sessions(
    sessions: pd.DatetimeIndex, event_day: pd.Timestamp, session_type: str
) -> tuple[int, int] | None:
    """Positions of the last pre-news close and the first post-news close."""
    if session_type == "AMC":
        # News lands after `event_day`'s close, so that close is the last
        # clean pre-news price. searchsorted(side="right") - 1 gives the
        # last session on or before the print date, which also handles a
        # print dated on a holiday or weekend.
        before = int(sessions.searchsorted(event_day, side="right")) - 1
        after = before + 1
    else:
        # News is out before the open, so the first session on or after
        # the print date is the reaction; the one before it is clean.
        after = int(sessions.searchsorted(event_day, side="left"))
        before = after - 1

    if before < 0 or after >= len(sessions) or after <= before:
        return None
    return before, after


def build_events_for_ticker(
    ticker: str,
    prices: pd.DataFrame,
    earnings: pd.DataFrame,
    window: int = vol.BASELINE_WINDOW,
    buffer: int = vol.BASELINE_BUFFER,
    price_column: str = "Close",
) -> list[EarningsEvent]:
    """Measure every earnings jump for one ticker that has usable data."""
    close = prices[price_column].astype(float).dropna()
    close = close[~close.index.duplicated(keep="last")].sort_index()
    if close.empty:
        return []

    sessions = pd.DatetimeIndex(close.index)
    returns = vol.log_returns(close)

    # Earnings timestamps are tz-aware exchange-local; drop to a plain
    # calendar date for matching, but keep the hour for BMO/AMC first.
    stamps = pd.DatetimeIndex(earnings.index)
    stamps = stamps[~stamps.duplicated(keep="first")].sort_values()

    events: list[EarningsEvent] = []
    for stamp in stamps:
        session_type = classify_session(stamp)
        event_day = stamp.tz_localize(None).normalize() if stamp.tzinfo else stamp.normalize()

        # Outside the price sample entirely (older than our history, or a
        # future scheduled print with no reaction yet).
        if event_day < sessions[0] or event_day > sessions[-1]:
            continue

        bracket = _bracketing_sessions(sessions, event_day, session_type)
        if bracket is None:
            continue
        before_pos, after_pos = bracket

        before_date = sessions[before_pos]
        after_date = sessions[after_pos]
        close_before = float(close.iloc[before_pos])
        close_after = float(close.iloc[after_pos])

        baseline = vol.baseline_vol(
            returns, anchor_date=before_date, window=window, buffer=buffer
        )
        if not pd.notna(baseline) or baseline <= 0:
            # Not enough clean pre-history (typical for the earliest
            # prints in the sample) — skip rather than estimate off a stub.
            continue

        expected = vol.expected_one_day_move(baseline)
        realized = vol.realized_earnings_move(close_before, close_after)

        events.append(
            EarningsEvent(
                ticker=ticker,
                event_date=event_day,
                session=session_type,
                close_before_date=before_date,
                close_after_date=after_date,
                close_before=close_before,
                close_after=close_after,
                baseline_vol=baseline,
                expected_move=expected,
                realized_move=realized,
                jump_ratio=vol.jump_ratio(realized, expected),
                excess_jump_variance=vol.excess_jump_variance(realized, expected),
                event_index=0,
            )
        )

    # event_index is the chronological rank of the print within this
    # ticker's usable sample — the regressor for the "does the jump shrink
    # as the name matures" question.
    return [
        EarningsEvent(**{**asdict(event), "event_index": i})
        for i, event in enumerate(sorted(events, key=lambda e: e.event_date))
    ]


def build_event_table(
    data: dict[str, tuple[pd.DataFrame, pd.DataFrame]],
    window: int = vol.BASELINE_WINDOW,
    buffer: int = vol.BASELINE_BUFFER,
) -> pd.DataFrame:
    """One row per measured earnings event, across all tickers."""
    rows: list[dict] = []
    for ticker, (prices, earnings) in data.items():
        for event in build_events_for_ticker(ticker, prices, earnings, window=window, buffer=buffer):
            rows.append(asdict(event))

    if not rows:
        return pd.DataFrame(columns=[f.name for f in EarningsEvent.__dataclass_fields__.values()])

    df = pd.DataFrame(rows).sort_values(["ticker", "event_date"]).reset_index(drop=True)
    return df
