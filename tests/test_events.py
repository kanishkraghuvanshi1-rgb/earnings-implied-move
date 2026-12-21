"""Tests for mapping an announcement onto the two closes that bracket it.

Getting BMO/AMC backwards is the classic way to silently destroy this
measurement, so the bracketing is pinned down on a synthetic calendar
where the right answer is obvious by inspection.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from earnings_implied_move import events, timing
from earnings_implied_move import volatility as vol


def _prices(n: int = 200, start: str = "2024-01-01") -> pd.DataFrame:
    """Flat-ish price history on business days, so vol is well defined."""
    idx = pd.bdate_range(start=start, periods=n)
    # Alternating +-0.5% keeps baseline vol nonzero and constant.
    close = 100.0 * np.cumprod(np.where(np.arange(n) % 2 == 0, 1.005, 1 / 1.005))
    return pd.DataFrame({"Close": close}, index=idx)


def _earnings(timestamps: list[str]) -> pd.DataFrame:
    idx = pd.DatetimeIndex([pd.Timestamp(t) for t in timestamps], name="Earnings Date")
    return pd.DataFrame({"EPS Estimate": [1.0] * len(idx)}, index=idx)


class TestClassifySession:
    @pytest.mark.parametrize("stamp", ["2024-05-02 06:00", "2024-05-02 07:30", "2024-05-02 11:59"])
    def test_morning_is_before_market_open(self, stamp: str) -> None:
        assert timing.classify_session(pd.Timestamp(stamp)) == "BMO"

    @pytest.mark.parametrize("stamp", ["2024-05-02 12:00", "2024-05-02 16:00", "2024-05-02 17:30"])
    def test_afternoon_is_after_market_close(self, stamp: str) -> None:
        assert timing.classify_session(pd.Timestamp(stamp)) == "AMC"


class TestBracketingSessions:
    def setup_method(self) -> None:
        # Mon 2024-05-06 .. Fri 2024-05-10, then Mon 2024-05-13.
        self.sessions = pd.DatetimeIndex(
            ["2024-05-06", "2024-05-07", "2024-05-08", "2024-05-09", "2024-05-10", "2024-05-13"]
        )

    def test_amc_uses_same_day_close_and_next_session(self) -> None:
        # Reported after Wednesday's close -> the move is Wed close to Thu close.
        before, after = events._bracketing_sessions(self.sessions, pd.Timestamp("2024-05-08"), "AMC")
        assert self.sessions[before] == pd.Timestamp("2024-05-08")
        assert self.sessions[after] == pd.Timestamp("2024-05-09")

    def test_bmo_uses_prior_close_and_same_day(self) -> None:
        # Reported before Wednesday's open -> the move is Tue close to Wed close.
        before, after = events._bracketing_sessions(self.sessions, pd.Timestamp("2024-05-08"), "BMO")
        assert self.sessions[before] == pd.Timestamp("2024-05-07")
        assert self.sessions[after] == pd.Timestamp("2024-05-08")

    def test_amc_on_friday_spans_the_weekend(self) -> None:
        before, after = events._bracketing_sessions(self.sessions, pd.Timestamp("2024-05-10"), "AMC")
        assert self.sessions[before] == pd.Timestamp("2024-05-10")
        assert self.sessions[after] == pd.Timestamp("2024-05-13")

    def test_print_dated_on_a_non_trading_day(self) -> None:
        # Saturday 2024-05-11: AMC anchors on the last session before it
        # (Fri), BMO on the first session after it (Mon).
        amc_before, amc_after = events._bracketing_sessions(self.sessions, pd.Timestamp("2024-05-11"), "AMC")
        assert self.sessions[amc_before] == pd.Timestamp("2024-05-10")
        assert self.sessions[amc_after] == pd.Timestamp("2024-05-13")

        bmo_before, bmo_after = events._bracketing_sessions(self.sessions, pd.Timestamp("2024-05-11"), "BMO")
        assert self.sessions[bmo_before] == pd.Timestamp("2024-05-10")
        assert self.sessions[bmo_after] == pd.Timestamp("2024-05-13")

    def test_no_session_after_the_print_is_unusable(self) -> None:
        # An AMC print on the last day we have prices for: the reaction
        # hasn't been observed yet, so there is nothing to measure.
        assert events._bracketing_sessions(self.sessions, pd.Timestamp("2024-05-13"), "AMC") is None

    def test_no_session_before_the_print_is_unusable(self) -> None:
        assert events._bracketing_sessions(self.sessions, pd.Timestamp("2024-05-06"), "BMO") is None


class TestBuildEventsForTicker:
    def test_measures_a_planted_jump(self) -> None:
        prices = _prices(200)
        sessions = prices.index
        event_day = sessions[150]

        # Plant a clean +12% gap on the session after an AMC print, and
        # carry it through the rest of the series so it reads as a re-rating.
        prices.loc[sessions[151]:, "Close"] *= 1.12

        built = events.build_events_for_ticker(
            "TEST", prices, _earnings([f"{event_day.date()} 16:00"]), window=60, buffer=5
        )

        assert len(built) == 1
        ev = built[0]
        assert ev.session == "AMC"
        assert ev.close_before_date == sessions[150]
        assert ev.close_after_date == sessions[151]
        # The planted gap is +12% on top of the -0.4975% alternating step,
        # so check the realized move against the actual closes.
        expected_move = abs(ev.close_after / ev.close_before - 1)
        assert ev.realized_move == pytest.approx(expected_move, abs=1e-12)
        assert ev.realized_move > 0.10
        assert ev.jump_ratio > 5.0  # a 12% gap against a ~0.5%/day tape
        assert ev.excess_jump_variance == pytest.approx(
            ev.realized_move**2 - ev.expected_move**2, abs=1e-15
        )

    def test_skips_events_without_enough_clean_history(self) -> None:
        prices = _prices(200)
        # Day 10 has nowhere near 60+5 prior sessions.
        early = prices.index[10]
        built = events.build_events_for_ticker(
            "TEST", prices, _earnings([f"{early.date()} 16:00"]), window=60, buffer=5
        )
        assert built == []

    def test_event_index_is_chronological(self) -> None:
        prices = _prices(300)
        stamps = [f"{prices.index[i].date()} 16:00" for i in (100, 160, 220)]
        # Hand them over out of order to prove we sort before indexing.
        built = events.build_events_for_ticker(
            "TEST", prices, _earnings([stamps[2], stamps[0], stamps[1]]), window=60, buffer=5
        )
        assert [e.event_index for e in built] == [0, 1, 2]
        assert [e.event_date for e in built] == sorted(e.event_date for e in built)

    def test_future_scheduled_print_is_dropped(self) -> None:
        prices = _prices(200)
        beyond = prices.index[-1] + pd.Timedelta(days=30)
        built = events.build_events_for_ticker(
            "TEST", prices, _earnings([f"{beyond.date()} 16:00"]), window=60, buffer=5
        )
        assert built == []

    def test_build_event_table_across_tickers(self) -> None:
        prices = _prices(300)
        earnings = _earnings([f"{prices.index[i].date()} 16:00" for i in (100, 160, 220)])
        table = events.build_event_table({"AAA": (prices, earnings), "BBB": (prices, earnings)})

        assert len(table) == 6
        assert set(table["ticker"]) == {"AAA", "BBB"}
        assert table["jump_ratio"].notna().all()

    def test_earlier_earnings_move_stays_out_of_the_baseline(self) -> None:
        # Two reports 63 trading days apart, about a quarter. The first one
        # has a +20% reaction, which falls inside the plain 60-day window of
        # the second.
        prices = _prices(200)
        sessions = prices.index
        earnings = _earnings([f"{sessions[i].date()} 16:00" for i in (100, 163)])
        calm = events.build_events_for_ticker("TEST", prices, earnings)

        jumpy_prices = prices.copy()
        jumpy_prices.loc[sessions[101]:, "Close"] *= 1.20
        jumpy = events.build_events_for_ticker("TEST", jumpy_prices, earnings)
        plain = events.build_events_for_ticker("TEST", jumpy_prices, earnings, skip_past_reports=False)

        assert jumpy[1].baseline_vol == pytest.approx(calm[1].baseline_vol, rel=1e-9)
        assert plain[1].baseline_vol > 3 * calm[1].baseline_vol

        data = {"TEST": (jumpy_prices, earnings)}
        assert events.count_past_report_in_window(data, events.build_event_table(data)) == 1

    def test_skipped_day_is_replaced_by_an_older_one(self) -> None:
        returns = pd.Series(np.arange(20.0), index=pd.bdate_range("2024-01-01", periods=20))
        win = vol.baseline_window_returns(
            returns, returns.index[-1], window=10, buffer=5, skip_dates=returns.index[[8]]
        )
        # Without the skip this is 4..13. Day 8 drops out and day 3 comes in.
        assert list(win) == [3, 4, 5, 6, 7, 9, 10, 11, 12, 13]
