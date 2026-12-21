"""Tests for scoring call cards. The main one: nothing the writer typed may change."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from earnings_implied_move import cards, score
from tests.test_preview import _row

WRITTEN = {
    "Context": "Big quarter. 100% <b>important</b> | pipes | and \\ slashes.",
    "My estimate": "About 5%, maybe 6%.",
    "Why": "Options look rich.\n\n- point one\n- point two",
    "Wrong if": "They cut guidance.",
    "Confidence": "Medium",
}


def _write_card(folder: Path, call: str, implied: float = 0.06, **changes) -> Path:
    row = _row(ticker="AAA", report_date="2027-01-14", preview_date="2027-01-12", implied_move=implied,
               **changes)
    path, _ = cards.create(row, [], folder)
    text = path.read_text()
    for heading, words in WRITTEN.items():
        text = text.replace(f"## {heading}\n\n", f"## {heading}\n\n{words}\n", 1)
    text = text.replace("sell straddle / fair)\n\n", f"sell straddle / fair)\n\n{call}\n", 1)
    path.write_text(text)
    return path


def _market(move: float, stamp: str = "2027-01-14 16:00") -> tuple[pd.DataFrame, pd.DataFrame]:
    """Flat at 100 until Thursday 14 January, then one move on Friday."""
    days = pd.bdate_range("2027-01-04", "2027-01-20")
    close = [100.0 if d <= pd.Timestamp("2027-01-14") else 100.0 * (1 + move) for d in days]
    return pd.DataFrame({"Close": close}, index=days), pd.DataFrame(
        {"EPS": 1.0}, index=pd.DatetimeIndex([stamp])
    )


def _score(folder: Path, monkeypatch, market) -> None:
    monkeypatch.setattr(score.data, "load_ticker_data", lambda *_, **__: market)
    score.run(score.argparse.Namespace(calls_dir=folder, cache_dir=folder, use_saved=True))


@pytest.mark.parametrize(
    ("call", "move", "outcome"),
    [
        ("Buy straddle", 0.08, "right"),
        ("Buy straddle", -0.08, "right"),
        ("buy", 0.02, "wrong"),
        ("Sell straddle.", 0.02, "right"),
        ("**Sell straddle**", -0.08, "wrong"),
        ("Fair", 0.08, "not counted"),
        ("", 0.08, "no call"),
        ("Not sure, maybe buy", 0.08, "no call"),
    ],
)
def test_calls_are_judged(tmp_path: Path, monkeypatch, call: str, move: float, outcome: str) -> None:
    path = _write_card(tmp_path, call)
    _score(tmp_path, monkeypatch, _market(move))
    result = cards.read(path).result
    assert result["outcome"] == outcome
    assert result["actual_move"] == pytest.approx(move)
    assert result["buyer_pnl"] == pytest.approx(abs(move) - 0.06)


def test_only_the_result_part_changes(tmp_path: Path, monkeypatch) -> None:
    path = _write_card(tmp_path, "Sell straddle")
    before = path.read_text()
    _score(tmp_path, monkeypatch, _market(0.02))
    after = path.read_text()

    assert after.split(cards.RESULT_START)[0] == before.split(cards.RESULT_START)[0]
    assert after.split(cards.RESULT_END)[1] == "\n\n**What I learned:**" + before.split(cards.RESULT_END)[1]


def test_scoring_again_keeps_what_i_learned(tmp_path: Path, monkeypatch) -> None:
    path = _write_card(tmp_path, "Sell straddle")
    _score(tmp_path, monkeypatch, _market(0.02))
    learned = "**What I learned:**"
    mine = path.read_text().replace(learned, f"{learned} wait for guidance.\n\nMore notes.")
    path.write_text(mine)
    _score(tmp_path, monkeypatch, _market(0.02))
    assert path.read_text() == mine


def test_card_is_left_alone_until_the_report_is_out(tmp_path: Path, monkeypatch) -> None:
    path = _write_card(tmp_path, "Buy straddle")
    before = path.read_text()
    prices, earnings = _market(0.08)
    _score(tmp_path, monkeypatch, (prices[prices.index <= "2027-01-14"], earnings))
    assert path.read_text() == before
    assert "| not yet | open |" in (tmp_path / "README.md").read_text()


def test_card_with_broken_markers_is_left_alone(tmp_path: Path, monkeypatch, capsys) -> None:
    path = _write_card(tmp_path, "Buy straddle")
    path.write_text(path.read_text().replace(cards.RESULT_END, ""))
    before = path.read_text()
    _score(tmp_path, monkeypatch, _market(0.08))
    assert path.read_text() == before
    assert "SKIPPED" in capsys.readouterr().out


def test_moved_report_is_found_and_noted(tmp_path: Path, monkeypatch) -> None:
    path = _write_card(tmp_path, "Buy straddle")
    prices, earnings = _market(0.08, "2027-01-15 07:00")
    _score(tmp_path, monkeypatch, (prices, earnings))
    assert "came out on 2027-01-15" in path.read_text()


def test_last_quarters_report_is_not_used(tmp_path: Path, monkeypatch) -> None:
    path = _write_card(tmp_path, "Buy straddle")
    prices, _ = _market(0.08)
    early = pd.DataFrame({"EPS": 1.0}, index=pd.DatetimeIndex(["2027-01-07 16:00"]))
    _score(tmp_path, monkeypatch, (prices, early))
    assert cards.read(path).result is None


def test_summary_links_to_each_card(tmp_path: Path, monkeypatch) -> None:
    _write_card(tmp_path, "Sell straddle")
    _score(tmp_path, monkeypatch, _market(0.02))
    text = (tmp_path / "README.md").read_text()
    assert "| [2027-01-14](2027-01-14-AAA.md) | AAA | 6.0% | sell straddle | +2.0% | right |" in text
