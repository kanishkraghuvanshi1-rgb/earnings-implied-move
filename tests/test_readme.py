"""Tests for the generated parts of the README."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from earnings_implied_move import backtest, cards, readme
from tests.test_backtest import PAST, _straddles, _table
from tests.test_preview import _row


def test_readme_matches_the_saved_results(tmp_path: Path) -> None:
    # Calls are left out: a card can be edited by hand between runs.
    text = readme.DEFAULT_README.read_text(encoding="utf-8")
    blocks = readme.build_blocks(readme.DEFAULT_OUTPUT_DIR, tmp_path)
    del blocks["calls"]
    assert readme.fill(text, blocks) == text


def test_fill_only_changes_what_is_between_the_markers() -> None:
    text = "mine <!-- auto:a -->old<!-- /auto:a --> also mine"
    assert readme.fill(text, {"a": r"new \1"}) == "mine <!-- auto:a -->\nnew \\1\n<!-- /auto:a --> also mine"
    with pytest.raises(ValueError, match="auto:b"):
        readme.fill(text, {"b": "new"})


def test_calls_section_appears_with_the_first_card(tmp_path: Path) -> None:
    assert readme.calls(cards.read_all(tmp_path)) == ""
    path, _ = cards.create(_row(), [], tmp_path)
    section = readme.calls(cards.read_all(tmp_path))
    assert section.startswith("## Calls")
    assert f"(calls/{path.name})" in section
    assert "Right on" not in section


def test_backtest_section_appears_with_results(tmp_path: Path) -> None:
    assert readme.backtest_results(tmp_path) == ""
    table = _table([*PAST, 3.0, 1.0, 5.0])
    source = tmp_path / "bloomberg_straddles.csv"
    _straddles(table, [8, 9, 10], 5.0).to_csv(source, index=False)
    backtest.run(table, tmp_path, source)
    section = readme.backtest_results(tmp_path)
    assert "on 2 of 3 reports" in section
    assert "| Always buy | 67% | +1.0% | -3.0% to +5.0% | -3.0% |" in section
    assert "could be luck" in section


@pytest.mark.parametrize(("slope", "verdict"), [(0.0, "could be luck"), (0.01, "unlikely explanation")])
def test_microsoft_text_follows_the_data(slope: float, verdict: str) -> None:
    moves = [0.03 + slope * i + (0.004 if i % 2 else 0) for i in range(12)]
    table = pd.DataFrame({
        "ticker": "MSFT", "event_date": pd.date_range("2022-01-01", periods=12, freq="QS"),
        "event_index": range(12), "realized_move": moves, "jump_ratio": [m / 0.02 for m in moves],
        "baseline_vol": 0.3,
    })
    text = readme.microsoft(table)
    assert verdict in text
    assert ("grew a lot" in text) == (slope > 0)

