"""Tests for the straddle backtest. Every price here is made up."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from earnings_implied_move import backtest


def _table(ratios: list[float], ticker: str = "AAA", normal_day: float = 0.02) -> pd.DataFrame:
    return pd.DataFrame({
        "ticker": ticker,
        "event_date": pd.date_range("2023-01-15", periods=len(ratios), freq="91D"),
        "close_before": 100.0,
        "expected_move": normal_day,
        "realized_move": [r * normal_day for r in ratios],
        "jump_ratio": ratios,
    })


def _straddles(table: pd.DataFrame, rows: list[int], price: float) -> pd.DataFrame:
    picked = table.iloc[rows]
    return pd.DataFrame({
        "ticker": picked["ticker"], "event_date": picked["event_date"], "spot": 100.0,
        "straddle_price": price,
    })


# Eight reports with ratios 1, 1, 1, 1, 1, 1, 1, 9, then the ones being
# tested. The median of the eight is 1 (2% expected) and the average is 2
# (4% expected).
PAST = [1.0] * 7 + [9.0]


def test_implied_move_and_profit() -> None:
    table = _table([*PAST, 3.0])
    matched, problems = backtest.match_events(_straddles(table, [8], 5.0), table)
    row = backtest.add_results(matched).iloc[0]
    assert problems == []
    assert row["implied_move"] == pytest.approx(0.05)
    # The stock moved 6%: the buyer makes 1%, the seller loses 1%.
    assert row["moved_more"]
    assert row["always_buy"] == pytest.approx(0.01)
    assert row["always_sell"] == pytest.approx(-0.01)


def test_median_and_average_rules_can_disagree() -> None:
    # Options price 3%. The median rule expects 2% and sells, the average
    # rule expects 4% and buys. The stock then moves 6%.
    table = _table([*PAST, 3.0])
    matched, _ = backtest.match_events(_straddles(table, [8], 3.0), table)
    row = backtest.add_results(matched).iloc[0]
    assert row["expected_median"] == pytest.approx(0.02)
    assert row["expected_average"] == pytest.approx(0.04)
    assert row["rule_median"] == pytest.approx(-0.03)
    assert row["rule_average"] == pytest.approx(0.03)


def test_no_look_ahead() -> None:
    # Changing this report's own result, or anything after it, must not
    # change what the rule expected.
    calm, wild = _table([*PAST, 1.0, 1.0]), _table([*PAST, 50.0, 80.0])
    expected = []
    for table in (calm, wild):
        matched, _ = backtest.match_events(_straddles(table, [8], 3.0), table)
        expected.append(matched[["expected_median", "expected_average"]].iloc[0].tolist())
    assert expected[0] == expected[1]


def test_past_ratios_do_not_mix_stocks() -> None:
    both = backtest.add_past_ratios(pd.concat([_table([1.0, 2.0]), _table([10.0, 20.0], "BBB")]))
    second = both[both["past_reports"] == 1].set_index("ticker")["past_median_ratio"]
    assert second.to_dict() == {"AAA": 1.0, "BBB": 10.0}


def test_reports_without_enough_history_or_a_match_are_left_out() -> None:
    table = _table([*PAST, 3.0])
    straddles = pd.concat([
        _straddles(table, [3], 5.0),
        pd.DataFrame({"ticker": ["ZZZ"], "event_date": [pd.Timestamp("2025-01-01")], "spot": [100.0],
                      "straddle_price": [5.0]}),
    ])
    matched, problems = backtest.match_events(straddles, table)
    assert matched.empty
    assert len(problems) == 2


def test_date_one_day_off_still_matches() -> None:
    table = _table([*PAST, 3.0])
    straddles = _straddles(table, [8], 5.0)
    straddles["event_date"] -= pd.Timedelta(days=1)
    matched, _ = backtest.match_events(straddles, table)
    assert matched["event_date"].iloc[0] == table["event_date"].iloc[8]


def test_summary_by_hand() -> None:
    # Options price 5%; the stock moves 6%, 2% and 10%.
    table = _table([*PAST, 3.0, 1.0, 5.0])
    matched, _ = backtest.match_events(_straddles(table, [8, 9, 10], 5.0), table)
    out = backtest.summarize(backtest.add_results(matched)).set_index(["ticker", "strategy"])
    buy, sell = out.loc[("ALL", "always_buy")], out.loc[("AAA", "always_sell")]
    # The buyer makes +1%, -3% and +5%.
    assert (buy["reports"], buy["moved_more"]) == (3, 2)
    assert buy["hit_rate"] == pytest.approx(2 / 3)
    assert buy["avg_pnl"] == pytest.approx(0.01)
    assert buy["worst_loss"] == pytest.approx(-0.03)
    assert sell["avg_pnl"] == pytest.approx(-0.01)
    assert sell["worst_loss"] == pytest.approx(-0.05)


def test_missing_file_is_skipped(tmp_path: Path, capsys) -> None:
    assert backtest.run(_table(PAST), tmp_path, tmp_path / "bloomberg_straddles.csv") is None
    assert "skipped" in capsys.readouterr().out
    assert list(tmp_path.iterdir()) == []


def test_saved_summary_has_no_private_prices(tmp_path: Path) -> None:
    table = _table([*PAST, 3.0, 1.0])
    source = tmp_path / "bloomberg_straddles.csv"
    _straddles(table, [8, 9], 5.4321).to_csv(source, index=False)
    backtest.run(table, tmp_path / "output", source)
    saved = pd.read_csv(tmp_path / "output" / backtest.SUMMARY_NAME)
    assert not {"spot", "straddle_price", "implied_move", "event_date"} & set(saved.columns)
    assert set(saved["ticker"]) == {"ALL", "AAA"}


def test_wrong_columns_are_reported(tmp_path: Path) -> None:
    path = tmp_path / "bloomberg_straddles.csv"
    pd.DataFrame({"ticker": ["AAA"]}).to_csv(path, index=False)
    with pytest.raises(ValueError, match="event_date, spot, straddle_price"):
        backtest.load_straddles(path)
