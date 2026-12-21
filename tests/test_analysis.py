"""Tests for the statistics, with answers worked out by hand."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from earnings_implied_move import analysis


def _events(ticker: str, moves: list[float], vols: list[float] | None = None) -> pd.DataFrame:
    n = len(moves)
    return pd.DataFrame({
        "ticker": ticker,
        "event_date": pd.date_range("2024-01-01", periods=n, freq="QS"),
        "event_index": range(n),
        "realized_move": moves,
        "jump_ratio": [m / 0.02 for m in moves],
        "excess_jump_variance": [m**2 - 0.02**2 for m in moves],
        "baseline_vol": vols or [0.3] * n,
    })


def test_move_stats_by_stock_and_together() -> None:
    table = pd.concat([_events("AAA", [0.02, 0.04, 0.12]), _events("BBB", [0.02])])
    out = analysis.move_stats(table)
    assert out.loc["AAA", "avg_move"] == pytest.approx(0.06)
    assert out.loc["AAA", "median_move"] == pytest.approx(0.04)
    assert out.loc["AAA", "median_ratio"] == pytest.approx(2.0)
    assert out.loc["ALL", "n"] == 4
    assert out.loc["ALL", "avg_move"] == pytest.approx(0.05)


def test_halves_put_the_extra_report_in_the_newer_half() -> None:
    out = analysis.halves_table(_events("AAA", [0.01, 0.03, 0.05, 0.06, 0.07], [0.2, 0.4, 0.5, 0.5, 0.5]))
    row = out.loc["AAA"]
    assert (row["first_n"], row["second_n"]) == (2, 3)
    assert row["first_avg_move"] == pytest.approx(0.02)
    assert row["second_avg_move"] == pytest.approx(0.06)
    assert row["first_avg_vol"] == pytest.approx(0.3)


def test_trend_has_to_beat_the_cutoff_for_every_stock_tested() -> None:
    assert analysis.trend_cutoff(12) == pytest.approx(0.05 / 12)
    # A weak trend passes when it is the only stock but not as one of 12.
    noise = np.where(np.arange(30) % 2 == 0, 0.03, -0.03)
    weak = _events("AAA", list(0.05 + 0.0018 * np.arange(30) + noise))
    p = analysis.fit_trend(weak).p_value
    assert 0.05 / 12 < p < 0.05
    others = [_events(f"X{i}", [0.03, 0.05, 0.04]) for i in range(11)]
    assert analysis.trend_table(weak).loc["AAA", "holds_up"]
    assert not analysis.trend_table(pd.concat([weak, *others])).loc["AAA", "holds_up"]


def test_extra_variance_as_a_move_is_pulled_up_by_big_moves() -> None:
    out = analysis.excess_variance_summary(_events("AAA", [0.02, 0.02, 0.14])).loc["AAA"]
    # Extra variances are 0, 0 and 0.0196 - 0.0004 = 0.0192, so the average
    # is 0.0064 and its square root 0.08. The plain average move is 0.06.
    assert out["extra_as_move"] == pytest.approx(0.08)
    assert out["avg_move"] == pytest.approx(0.06)
    assert out["share_above_normal_day"] == pytest.approx(1 / 3)


def test_bootstrap_range_contains_the_average_and_repeats() -> None:
    values = pd.Series([1.0, 2.0, 3.0, 10.0])
    a, b = analysis.bootstrap_mean_ci(values), analysis.bootstrap_mean_ci(values)
    assert a == b
    assert a.ci_low < a.mean == 4.0 < a.ci_high
