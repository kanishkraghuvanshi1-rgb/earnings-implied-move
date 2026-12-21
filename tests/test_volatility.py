"""Hand-checked tests for the vol math.

Every expected value here is derived on paper (shown in the comments),
not copied from a previous run of the code.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from earnings_implied_move import volatility as vol


def _series(values: list[float], start: str = "2024-01-01") -> pd.Series:
    idx = pd.bdate_range(start=start, periods=len(values))
    return pd.Series(values, index=idx, dtype=float)


class TestLogReturns:
    def test_constant_growth(self) -> None:
        # 100 -> 110 -> 121 is +10% twice, so both log returns are ln(1.1).
        out = vol.log_returns(_series([100.0, 110.0, 121.0]))
        assert len(out) == 2  # first observation is dropped, no prior close
        assert out.iloc[0] == pytest.approx(math.log(1.1), abs=1e-12)
        assert out.iloc[1] == pytest.approx(math.log(1.1), abs=1e-12)

    def test_flat_prices_are_zero_return(self) -> None:
        out = vol.log_returns(_series([50.0, 50.0, 50.0]))
        assert out.abs().max() == pytest.approx(0.0, abs=1e-15)

    def test_down_move_is_negative_and_asymmetric(self) -> None:
        # 100 -> 50 is ln(0.5) = -0.693147; 50 -> 100 is +0.693147.
        out = vol.log_returns(_series([100.0, 50.0, 100.0]))
        assert out.iloc[0] == pytest.approx(-0.6931471805599453, abs=1e-12)
        assert out.iloc[1] == pytest.approx(0.6931471805599453, abs=1e-12)


class TestAnnualizeVol:
    def test_sqrt_time_scaling(self) -> None:
        # 1% daily stdev -> 0.01 * sqrt(252) = 0.01 * 15.874507... = 0.15874507
        assert vol.annualize_vol(0.01) == pytest.approx(0.15874507866387544, abs=1e-12)

    def test_scaling_is_linear_in_daily_stdev(self) -> None:
        assert vol.annualize_vol(0.02) == pytest.approx(2 * vol.annualize_vol(0.01), abs=1e-12)

    def test_custom_trading_day_count(self) -> None:
        # 4 trading days -> multiplier of exactly 2.
        assert vol.annualize_vol(0.05, trading_days=4) == pytest.approx(0.10, abs=1e-12)


class TestRealizedVol:
    def test_hand_computed_sample_stdev(self) -> None:
        # Returns [0.01, -0.01, 0.01, -0.01]: mean 0, deviations all +-0.01,
        # sum of squares = 4 * 1e-4 = 4e-4, ddof=1 -> 4e-4/3 = 1.33333e-4,
        # sample stdev = sqrt(1.333333e-4) = 0.011547005
        # annualized = 0.011547005 * sqrt(252) = 0.18330303
        returns = _series([0.01, -0.01, 0.01, -0.01])
        assert returns.std(ddof=1) == pytest.approx(0.011547005383792515, abs=1e-12)
        assert vol.realized_vol(returns) == pytest.approx(0.1833030277982336, abs=1e-9)

    def test_zero_variance_returns_zero_vol(self) -> None:
        assert vol.realized_vol(_series([0.005, 0.005, 0.005])) == pytest.approx(0.0, abs=1e-15)

    def test_too_few_points_is_nan(self) -> None:
        assert math.isnan(vol.realized_vol(_series([0.01])))
        assert math.isnan(vol.realized_vol(_series([])))

    def test_uses_sample_not_population_stdev(self) -> None:
        # Population stdev of [0.01, -0.01] is 0.01; sample stdev is
        # sqrt(2e-4/1) = 0.0141421356. We must get the sample one.
        returns = _series([0.01, -0.01])
        assert vol.realized_vol(returns, trading_days=1) == pytest.approx(0.014142135623730951, abs=1e-12)


class TestBaselineWindow:
    def test_excludes_buffer_days_before_the_print(self) -> None:
        # 20 returns on consecutive business days. Anchor on the last date.
        # With window=10, buffer=5: drop the anchor day itself, drop the 5
        # sessions before it, then take the 10 before those.
        returns = _series(list(np.arange(20, dtype=float)))
        anchor = returns.index[-1]

        win = vol.baseline_window_returns(returns, anchor, window=10, buffer=5)

        assert len(win) == 10
        # Returns before the anchor are values 0..18 (19 of them); dropping
        # the last 5 leaves 0..13; the last 10 of those are 4..13.
        assert win.iloc[0] == pytest.approx(4.0)
        assert win.iloc[-1] == pytest.approx(13.0)
        assert anchor not in win.index

    def test_zero_buffer_keeps_days_right_up_to_the_anchor(self) -> None:
        returns = _series(list(np.arange(20, dtype=float)))
        anchor = returns.index[-1]

        win = vol.baseline_window_returns(returns, anchor, window=10, buffer=0)

        assert win.iloc[-1] == pytest.approx(18.0)  # the session before the anchor
        assert len(win) == 10

    def test_buffer_actually_changes_the_estimate(self) -> None:
        # The financial point of the buffer: a vol spike in the 5 sessions
        # before the report must NOT enter the baseline. Quiet 0.5% moves,
        # then a violent run-up right before the event.
        quiet = [0.005, -0.005] * 10  # 20 quiet sessions
        runup = [0.06, -0.05, 0.07, -0.06, 0.05]  # 5 turbulent pre-event sessions
        returns = _series(quiet + runup)
        anchor = returns.index[-1] + pd.Timedelta(days=3)

        with_buffer = vol.baseline_vol(returns, anchor, window=10, buffer=5)
        without_buffer = vol.baseline_vol(returns, anchor, window=10, buffer=0)

        # Buffered baseline sees only the quiet days: returns +-0.005 with
        # mean 0 -> sample stdev sqrt(10*2.5e-5/9) = 0.005270463,
        # annualized 0.005270463 * sqrt(252) = 0.08366601
        assert with_buffer == pytest.approx(0.08366600265340756, abs=1e-9)
        # Unbuffered swallows the run-up and roughly quadruples.
        assert without_buffer > 4 * with_buffer

    def test_insufficient_history_returns_empty(self) -> None:
        returns = _series(list(np.arange(8, dtype=float)))
        anchor = returns.index[-1]
        assert vol.baseline_window_returns(returns, anchor, window=10, buffer=5).empty
        assert math.isnan(vol.baseline_vol(returns, anchor, window=10, buffer=5))

    def test_rejects_nonsense_parameters(self) -> None:
        returns = _series([0.01, 0.02, 0.03])
        with pytest.raises(ValueError):
            vol.baseline_window_returns(returns, returns.index[-1], window=1)
        with pytest.raises(ValueError):
            vol.baseline_window_returns(returns, returns.index[-1], buffer=-1)


class TestWithoutBiggestDay:
    def test_drops_one_day_whichever_way_it_moved(self) -> None:
        returns = _series([0.01, -0.08, 0.05, -0.01])
        rest, day = vol.without_biggest_day(returns)
        assert list(rest) == [0.01, 0.05, -0.01]
        assert day == returns.index[1]


class TestExpectedMove:
    def test_annual_vol_to_one_day_sigma(self) -> None:
        # 32% annual vol -> 0.32 / sqrt(252) = 0.32 / 15.8745078664 = 0.0201581052
        assert vol.expected_one_day_move(0.32) == pytest.approx(0.020158105227158785, abs=1e-15)

    def test_round_trip_with_annualize(self) -> None:
        assert vol.expected_one_day_move(vol.annualize_vol(0.013)) == pytest.approx(0.013, abs=1e-15)


class TestRealizedEarningsMove:
    def test_up_move(self) -> None:
        assert vol.realized_earnings_move(100.0, 108.0) == pytest.approx(0.08, abs=1e-12)

    def test_down_move_is_absolute(self) -> None:
        assert vol.realized_earnings_move(100.0, 92.0) == pytest.approx(0.08, abs=1e-12)

    def test_uses_simple_not_log_return(self) -> None:
        # Simple return 100 -> 150 is 0.5 exactly; the log return would be
        # 0.405465. At earnings magnitudes the difference is material.
        assert vol.realized_earnings_move(100.0, 150.0) == pytest.approx(0.5, abs=1e-12)


class TestJumpRatio:
    def test_four_times_a_normal_day(self) -> None:
        # An 8% earnings move against a 2% normal day is a 4x move.
        assert vol.jump_ratio(0.08, 0.02) == pytest.approx(4.0, abs=1e-12)

    def test_end_to_end_from_prices(self) -> None:
        # 40% annual vol -> expected 1-day = 0.40 / sqrt(252) = 0.0251976315
        # the report takes 200 -> 218 = +9% realized
        # ratio = 0.09 / 0.0251976315 = 3.5717642699
        expected = vol.expected_one_day_move(0.40)
        realized = vol.realized_earnings_move(200.0, 218.0)
        assert vol.jump_ratio(realized, expected) == pytest.approx(3.5717642699371973, abs=1e-12)

    def test_nonpositive_expected_move_is_nan(self) -> None:
        assert math.isnan(vol.jump_ratio(0.08, 0.0))
        assert math.isnan(vol.jump_ratio(0.08, float("nan")))


class TestExcessJumpVariance:
    def test_hand_computed(self) -> None:
        # 0.08^2 - 0.02^2 = 0.0064 - 0.0004 = 0.0060
        assert vol.excess_jump_variance(0.08, 0.02) == pytest.approx(0.0060, abs=1e-12)

    def test_quiet_print_gives_negative_excess(self) -> None:
        # A report that moved less than a normal day: 0.01^2 - 0.02^2 = -0.0003
        assert vol.excess_jump_variance(0.01, 0.02) == pytest.approx(-0.0003, abs=1e-12)

    def test_zero_when_move_matches_expectation(self) -> None:
        assert vol.excess_jump_variance(0.02, 0.02) == pytest.approx(0.0, abs=1e-15)
