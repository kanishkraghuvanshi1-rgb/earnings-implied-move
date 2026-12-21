"""Cache round-trip tests — the cached run must equal the fresh run."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from earnings_implied_move import data


def test_local_naive_keeps_wall_clock_across_dst() -> None:
    # The same 16:00 announcement in EST (-05:00) and EDT (-04:00). Both
    # must come back as 16:00 — converting to UTC instead would push them
    # to 21:00 and 20:00 and could push a late report onto the next date.
    idx = pd.Index(["2024-01-30 16:00:00-05:00", "2024-07-30 16:00:00-04:00"])

    out = data._to_local_naive(idx)

    assert isinstance(out, pd.DatetimeIndex)
    assert out.tz is None
    assert list(out.hour) == [16, 16]
    assert list(out.date) == [pd.Timestamp("2024-01-30").date(), pd.Timestamp("2024-07-30").date()]


def test_local_naive_passes_through_naive_input() -> None:
    idx = pd.Index(["2024-01-30 07:00:00", "2024-07-30 16:00:00"])
    out = data._to_local_naive(idx)
    assert list(out.hour) == [7, 16]


def test_price_cache_round_trips_bit_exactly(tmp_path: Path) -> None:
    # Real Yahoo closes: float32 values widened to double, which is where
    # pandas' default (not correctly-rounded) CSV float parser drifts by
    # 1 ulp. A cached run has to reproduce a fresh one exactly.
    closes = [96.19000244140625, 115.31999969482422, 142.05999755859375, 133.5800018310547]
    fresh = pd.DataFrame(
        {"Close": closes},
        index=pd.DatetimeIndex(
            ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"], name="Date"
        ),
    )
    path = tmp_path / "TEST_prices.csv"
    fresh.to_csv(path)

    reloaded = data.fetch_price_history("TEST", cache_dir=tmp_path)

    assert list(reloaded["Close"]) == closes
    pd.testing.assert_frame_equal(reloaded, fresh)


def test_earnings_cache_round_trips(tmp_path: Path) -> None:
    # Mixed offsets are what broke a naive parse_dates=True round-trip:
    # pandas hands back an object-dtype index that isn't usable as dates.
    fresh = pd.DataFrame(
        {"EPS Estimate": [1.0, 2.0, 3.0]},
        index=pd.Index(
            ["2024-01-30 16:00:00-05:00", "2024-04-30 16:00:00-04:00", "2024-10-29 16:00:00-04:00"],
            name="Earnings Date",
        ),
    )
    fresh.index = data._to_local_naive(fresh.index)
    fresh.index.name = "Earnings Date"
    path = tmp_path / "TEST_earnings.csv"
    fresh.sort_index().to_csv(path)

    reloaded = data.fetch_earnings_dates("TEST", cache_dir=tmp_path)

    assert isinstance(reloaded.index, pd.DatetimeIndex)
    assert reloaded.index.tz is None
    pd.testing.assert_frame_equal(reloaded, fresh.sort_index())


def test_unfinished_day_is_dropped_until_the_close_is_final() -> None:
    prices = pd.DataFrame({"Close": [100.0, 101.0]}, index=pd.DatetimeIndex(["2026-12-18", "2026-12-21"]))
    during = data.drop_unfinished_day(prices, pd.Timestamp("2026-12-21 13:00"))
    after = data.drop_unfinished_day(prices, pd.Timestamp("2026-12-21 16:30"))
    assert list(during["Close"]) == [100.0]
    assert list(after["Close"]) == [100.0, 101.0]
