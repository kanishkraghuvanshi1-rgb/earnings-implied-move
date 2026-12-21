"""Tests for the Excel files."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
from openpyxl import load_workbook

from earnings_implied_move import preview, workbooks
from tests.test_preview import _history, _row

HEADERS = [
    "Stock", "Report date", "Days away", "Implied move", "History says (median)", "History says (average)",
    "Gap (median)", "Gap (average)", "Beat the implied move (last 8)", "Median move (last 8)",
    "Normal vol now vs usual", "Warnings",
]


def _values(sheet) -> list[list]:
    return [list(row) for row in sheet.iter_rows(values_only=True)]


def _preview_file(folder: Path, rows: list[dict]) -> Path:
    return workbooks.write_preview(
        folder / "p.xlsx", rows, [preview.short_warnings(r) for r in rows],
        [preview.warnings_for(r) for r in rows],
    )


def test_preview_run_saves_csv_and_excel_sorted_by_gap(tmp_path: Path, monkeypatch, capsys) -> None:
    prices, earnings, now = _history()
    straddle_prices = {"AAA": 9.0, "BBB": 1.0, "CCC": 5.0}

    def quote(ticker, report, last_close):
        expiry = report.day + pd.Timedelta(days=1)
        return preview.OptionQuote(100.0, expiry, 100.0, straddle_prices[ticker], False)

    monkeypatch.setattr(preview.data, "load_ticker_data", lambda *_, **__: (prices, earnings))
    monkeypatch.setattr(preview, "fetch_quote", quote)
    preview.run(preview.argparse.Namespace(
        tickers=list(straddle_prices), cards=[], use_saved=True, cache_dir=tmp_path,
        straddles=tmp_path / "none.csv", output_dir=tmp_path, calls_dir=tmp_path / "calls",
    ), now=now)

    path = tmp_path / "previews" / f"{now:%Y-%m-%d}.xlsx"
    assert path.with_suffix(".csv").exists()
    book = load_workbook(path)
    # The lowest straddle price leaves the biggest gap.
    assert book.sheetnames == ["Summary", "How to read this", "BBB", "CCC", "AAA"]
    table = _values(book["Summary"])
    assert table[0] == HEADERS
    assert [row[0] for row in table[1:]] == ["BBB", "CCC", "AAA"]

    printed = capsys.readouterr().out
    assert " ".join(printed.split("\n")[0].split()) == (
        "Stock Report date Implied move History says (median) Gap (median) Warnings"
    )
    assert printed.rstrip().endswith(f"Excel file: {path}")


def test_summary_format(tmp_path: Path) -> None:
    sheet = load_workbook(_preview_file(tmp_path, [_row()]))["Summary"]
    assert all(cell.font.bold for cell in sheet[1])
    assert sheet.freeze_panes == "A2"
    assert sheet.auto_filter.ref == "A1:L2"
    assert sheet["D2"].number_format == "0.0%"
    row = _row()
    assert sheet["G2"].value == pytest.approx((row["expected_move_median"] - row["implied_move"]) * 100)


@pytest.mark.parametrize(
    ("history", "color"),
    [(0.061, workbooks.GREEN), (0.06, workbooks.GREEN), (0.0599, None), (0.0401, None),
     (0.04, workbooks.RED)],
)
def test_gap_colors(tmp_path: Path, history: float, color) -> None:
    row = _row(implied_move=0.05, expected_move_median=history, expected_move_average=0.05)
    sheet = load_workbook(_preview_file(tmp_path, [row]))["Summary"]
    if color is None:
        assert sheet["G2"].fill.fill_type is None
    else:
        assert sheet["G2"].fill.start_color.rgb[-6:] == color.start_color.rgb[-6:]
    assert sheet["H2"].fill.fill_type is None


def test_stock_sheet_has_everything_on_the_card(tmp_path: Path) -> None:
    row = _row(days_to_report=30)
    table = _values(load_workbook(_preview_file(tmp_path, [row]))["AAA"])
    assert table[0] == ["What", "Value"]
    labels = [line[0] for line in table[1:]]
    for label, _ in [*workbooks.cards.setup(row), *workbooks.cards.facts(row)]:
        assert label in labels
    assert labels[-1] == "Careful"


def test_every_summary_column_is_explained(tmp_path: Path) -> None:
    table = _values(load_workbook(_preview_file(tmp_path, [_row()]))[workbooks.HELP_SHEET])
    explained = [line[0] for line in table]
    assert set(HEADERS) | {"Green gap", "Red gap", "No color"} <= set(explained)


def test_saving_the_same_numbers_again_keeps_the_file(tmp_path: Path) -> None:
    before = _preview_file(tmp_path, [_row()]).read_bytes()
    assert _preview_file(tmp_path, [_row()]).read_bytes() == before
    assert _preview_file(tmp_path, [_row(implied_move=0.01)]).read_bytes() != before
