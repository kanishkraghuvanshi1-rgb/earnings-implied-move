"""Tests for report timing, using times copied from Yahoo for real reports."""
from __future__ import annotations

import pandas as pd
import pytest

from earnings_implied_move import events, timing

# Real times Yahoo gives for TSM and ASML.
TSM = [
    "2022-04-14 02:00", "2022-07-13 22:00", "2022-10-13 07:00", "2023-01-12 01:00",
    "2023-10-18 20:00", "2024-01-18 06:00", "2025-01-16 00:00",
]
ASML = [
    "2023-10-18 01:00", "2024-01-24 01:00", "2024-04-17 01:00", "2024-07-17 01:00",
    "2024-10-15 11:00", "2025-01-29 06:00", "2026-07-13 20:00",
]


def _earnings(stamps: list[str]) -> pd.DataFrame:
    return pd.DataFrame({"EPS Estimate": 1.0}, index=pd.DatetimeIndex(stamps))


def _reports(ticker: str, stamps: list[str]) -> dict[str, timing.ReportTime]:
    found = timing.report_times(ticker, _earnings(stamps))
    return {r.stamp.strftime("%Y-%m-%d %H:%M"): r for r in found}


def test_every_real_tsm_and_asml_time_is_before_the_open() -> None:
    for ticker, stamps in (("TSM", TSM), ("ASML", ASML)):
        assert {r.session for r in _reports(ticker, stamps).values()} == {"BMO"}


@pytest.mark.parametrize(
    ("ticker", "stamps", "stamp", "before", "after"),
    [
        # Overnight report: Wednesday's close to Thursday's close.
        ("TSM", TSM, "2024-01-18 06:00", "2024-01-17", "2024-01-18"),
        # Same report habit, but Yahoo shows Wednesday evening.
        ("TSM", TSM, "2023-10-18 20:00", "2023-10-18", "2023-10-19"),
        # Exactly midnight.
        ("TSM", TSM, "2025-01-16 00:00", "2025-01-15", "2025-01-16"),
        # Results went out early, during the trading day, and the stock fell that day.
        ("ASML", ASML, "2024-10-15 11:00", "2024-10-14", "2024-10-15"),
        # Yahoo has the wrong date for this one.
        ("ASML", ASML, "2026-07-13 20:00", "2026-07-14", "2026-07-15"),
    ],
)
def test_real_before_open_reports_use_the_right_closes(
    ticker: str, stamps: list[str], stamp: str, before: str, after: str
) -> None:
    sessions = pd.bdate_range("2022-01-03", "2026-12-18")
    found = {
        r.stamp: (sessions[b], sessions[a])
        for r, b, a in events.bracketed_reports(ticker, sessions, _earnings(stamps))
    }
    assert found[pd.Timestamp(stamp)] == (pd.Timestamp(before), pd.Timestamp(after))


def test_midnight_is_not_before_open_for_a_stock_that_reports_after_the_close() -> None:
    stamps = [f"2024-0{m}-15 16:00" for m in range(1, 6)] + ["2024-08-15 00:00"]
    report = _reports("AAA", stamps)["2024-08-15 00:00"]
    assert report.session == "AMC"
    assert "usual timing" in report.note


def test_midnight_with_no_usual_timing_is_listed_and_left_out() -> None:
    earnings = _earnings(["2024-02-15 16:00", "2024-05-15 07:00", "2024-08-15 00:00"])
    sessions = pd.bdate_range("2024-01-01", "2024-12-31")
    prices = pd.DataFrame({"Close": 100.0}, index=sessions)

    notes = timing.time_notes("AAA", prices, earnings)
    assert list(notes["session"]) == [None]
    assert "NOT RESOLVED" in notes["note"].iloc[0]
    assert len(events.bracketed_reports("AAA", sessions, earnings)) == 2


def test_clear_but_unusual_time_is_kept_and_noted() -> None:
    # AMD normally reports after the close. On 2020-10-27 it reported in the morning.
    stamps = [f"2020-0{m}-28 16:00" for m in range(1, 9)] + ["2020-10-27 06:00"]
    report = _reports("AMD", stamps)["2020-10-27 06:00"]
    assert report.session == "BMO"
    assert "not this stock's usual" in report.note


def test_short_history_flags_stocks_under_the_minimum() -> None:
    table = pd.DataFrame({"ticker": ["AAA"] * 8 + ["BBB"] * 7})
    assert events.short_history(table, ["AAA", "BBB", "CCC"]) == {"BBB": 7, "CCC": 0}
