"""Save results as formatted Excel files."""
from __future__ import annotations

import datetime as dt
import io
import zipfile
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from . import analysis, backtest, cards

PERCENT = "0.0%"
POINTS = '+0.0" pts";-0.0" pts";0.0" pts"'
DATE = "yyyy-mm-dd"
WHOLE = "0"

GREEN = PatternFill("solid", start_color="C6E0B4")
RED = PatternFill("solid", start_color="F4B6B6")
_BOLD = Font(name="Calibri", size=11, bold=True)
_HEADER = PatternFill("solid", start_color="E7E6E6")
_MAX_WIDTH = 90
# How far apart history and options have to be, in percentage points,
# before a gap is colored.
GAP_TO_COLOR = 1.0

HELP_SHEET = "How to read this"
STUDY_NAME = "study_results.xlsx"

# Name, number format, and one sentence saying what it means.
SUMMARY_COLUMNS: list[tuple[str, str | None, str]] = [
    ("Stock", None, "The stock's ticker symbol."),
    ("Report date", DATE, "The day of the next scheduled earnings report, from Yahoo."),
    ("Days away", WHOLE, "Calendar days from the day this file was made until the report."),
    ("Implied move", PERCENT,
     "How far options say the stock could move, up or down: the price of a call plus a put at the strike "
     "closest to the stock price, divided by the stock price."),
    ("History says (median)", PERCENT,
     "The move to expect if this report is a typical one: the size of a normal day right now times the "
     "stock's median past jump ratio."),
    ("History says (average)", PERCENT,
     "The same with the average past jump ratio, which is usually higher because a few moves were huge."),
    ("Gap (median)", POINTS, "History says (median) minus the implied move, in percentage points."),
    ("Gap (average)", POINTS, "History says (average) minus the implied move, in percentage points."),
    ("Beat the implied move (last 8)", None,
     "How many of the last 8 reports moved the stock more than today's implied move."),
    ("Median move (last 8)", PERCENT, "The middle earnings move of the last 8 reports, ignoring direction."),
    ("Normal vol now vs usual", None,
     "How much the stock moves around on ordinary days right now, against its usual level, both as yearly "
     "numbers."),
    ("Warnings", None, "Reasons to be careful with this row, explained below."),
]

_NOTES = [
    ("Green gap", "History points to a move at least 1 percentage point above the implied move, so options "
                  "look cheap."),
    ("Red gap", "History points to a move at least 1 percentage point below the implied move, so options "
                "look expensive."),
    ("No color", "History and options are less than 1 percentage point apart."),
    ("Warning: report far away", "The report is more than 7 days away, so the options also pay for many "
                                 "normal days and the implied move is too high. That alone can turn a gap "
                                 "red."),
    ("Warning: late expiry", "The first expiry is more than 5 trading days after the report, so the implied "
                             "move is too high. That alone can turn a gap red."),
    ("Warning: old option price", "A bid or ask was missing or made no sense, so the last trade was used, "
                                  "and it may be old."),
    ("Warning: few past reports", "There are fewer than 8 usable past reports, so history says less."),
]


def _shown_length(value: object, number_format: str | None) -> int:
    """Roughly how many characters a cell takes up on screen."""
    if value is None:
        return 0
    if isinstance(value, dt.date):
        return 10
    if isinstance(value, float) and number_format:
        return 10
    return len(str(value))


def _clean(value: object) -> object:
    """Turn pandas and numpy values into ones Excel understands."""
    if isinstance(value, pd.Timestamp):
        return value.date()
    if hasattr(value, "item"):
        value = value.item()
    if isinstance(value, float) and pd.isna(value):
        return "n/a"
    if isinstance(value, bool):
        return "yes" if value else "no"
    return value


def write_table(
    sheet: Worksheet, headers: list[str], rows: list[list], formats: list[str | None], filters: bool = True
) -> None:
    """Write one table: bold header, frozen top row, filters, columns that fit."""
    sheet.append(headers)
    for cell in sheet[1]:
        cell.font = _BOLD
        cell.fill = _HEADER
    for row in rows:
        sheet.append([_clean(v) for v in row])

    for i, (header, number_format) in enumerate(zip(headers, formats, strict=True), start=1):
        letter = get_column_letter(i)
        # The filter button covers part of the header, so leave room for it.
        width = len(header) + (4 if filters else 1)
        for cell in sheet[letter][1:]:
            if number_format:
                cell.number_format = number_format
            width = max(width, _shown_length(cell.value, number_format) + 1)
            if len(str(cell.value)) > _MAX_WIDTH:
                cell.alignment = Alignment(wrap_text=True, vertical="top")
            elif not isinstance(cell.value, str) or cell.value == "n/a":
                cell.alignment = Alignment(horizontal="right", vertical="top")
            else:
                cell.alignment = Alignment(vertical="top")
        sheet.column_dimensions[letter].width = min(width * 1.1 + 1, _MAX_WIDTH)

    sheet.freeze_panes = "A2"
    if filters:
        sheet.auto_filter.ref = sheet.dimensions


def write_help(workbook: Workbook, lines: list[tuple[str, str]], index: int | None = None) -> Worksheet:
    sheet = workbook.create_sheet(HELP_SHEET, index)
    write_table(sheet, ["Name", "What it means"], [list(line) for line in lines], [None, None], filters=False)
    for cell in sheet["A"]:
        cell.font = _BOLD
    return sheet


def _parts(content: bytes) -> dict[str, bytes]:
    """The files inside an Excel file, without the one that holds the save time."""
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        return {name: z.read(name) for name in z.namelist() if name != "docProps/core.xml"}


def save(workbook: Workbook, path: Path) -> Path:
    """Save the file, unless one with exactly the same contents is already there.

    Excel files store the time they were saved. Without this check, running
    again on the same data would look like a change in git.
    """
    buffer = io.BytesIO()
    workbook.save(buffer)
    content = buffer.getvalue()
    if path.exists():
        try:
            if _parts(path.read_bytes()) == _parts(content):
                return path
        except zipfile.BadZipFile:
            pass
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def gap_points(row: dict, kind: str) -> float:
    """History minus implied, in percentage points. `kind` is median or average."""
    return (row[f"expected_move_{kind}"] - row["implied_move"]) * 100


def _gap_color(points: float) -> PatternFill | None:
    # Rounding only removes tiny computer rounding errors.
    points = round(points, 9)
    if points >= GAP_TO_COLOR:
        return GREEN
    return RED if points <= -GAP_TO_COLOR else None


def _summary_values(row: dict, warning: str) -> list:
    return [
        row["ticker"],
        dt.date.fromisoformat(row["report_date"]),
        row["days_to_report"],
        row["implied_move"],
        row["expected_move_median"],
        row["expected_move_average"],
        gap_points(row, "median"),
        gap_points(row, "average"),
        f"{row['recent_above_implied']} of {row['recent_reports']}",
        row["recent_median_move"],
        f"{row['baseline_vol']:.0%} vs {row['usual_baseline_vol']:.0%}",
        warning,
    ]


def write_preview(path: Path, rows: list[dict], short: list[str], full: list[list[str]]) -> Path:
    """Save one preview: a summary, how to read it, and a sheet for each stock.

    `short` and `full` are each stock's warnings, in the same order as `rows`.
    """
    workbook = Workbook()
    summary = workbook.active
    summary.title = "Summary"
    names = [name for name, _, _ in SUMMARY_COLUMNS]
    write_table(summary, names, [_summary_values(r, w) for r, w in zip(rows, short, strict=True)],
                [number_format for _, number_format, _ in SUMMARY_COLUMNS])
    for name in ("Gap (median)", "Gap (average)"):
        for cell in summary[get_column_letter(names.index(name) + 1)][1:]:
            color = _gap_color(cell.value)
            if color:
                cell.fill = color

    help_sheet = write_help(workbook, [*((n, text) for n, _, text in SUMMARY_COLUMNS), *_NOTES])
    for cell in help_sheet["A"]:
        if cell.value in ("Green gap", "Red gap"):
            cell.fill = GREEN if cell.value == "Green gap" else RED

    for row, warnings in zip(rows, full, strict=True):
        sheet = workbook.create_sheet(row["ticker"])
        lines = [*cards.setup(row), *cards.facts(row), *(("Careful", w) for w in warnings)]
        write_table(sheet, ["What", "Value"], [list(line) for line in lines], [None, None], filters=False)
        for label, value in zip(sheet["A"][1:], sheet["B"][1:], strict=True):
            if isinstance(value.value, float):
                is_price = label.value in cards.PRICE_LABELS
                value.number_format = "#,##0.00" if is_price else PERCENT
            value.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
    return save(workbook, path)


# One entry per sheet of the study file: sheet name, what it shows, and its
# columns as (column in the table, name in Excel, number format).
_RATIO = '0.0"x"'
_STOCK = ("ticker", "Stock", None)
_REPORTS = ("n", "Reports", WHOLE)
STUDY_SHEETS: dict[str, tuple[str, list[tuple[str, str, str | None]]]] = {
    "Earnings moves": (
        "How far each stock moves on a report, up or down. The jump ratio compares that with a normal day.",
        [_STOCK, _REPORTS, ("avg_move", "Average move", PERCENT), ("median_move", "Median move", PERCENT),
         ("avg_ratio", "Average jump ratio", _RATIO), ("median_ratio", "Median jump ratio", _RATIO)],
    ),
    "Spread of jump ratios": (
        "How much reports differ. Half of them land between the 25th and 75th percentile.",
        [_STOCK, _REPORTS, ("mean", "Average", _RATIO), ("median", "Median", _RATIO),
         ("p25", "25th percentile", _RATIO), ("p75", "75th percentile", _RATIO), ("min", "Smallest", _RATIO),
         ("max", "Biggest", _RATIO)],
    ),
    "Range for the average": (
        "How far off each average jump ratio could be just because of which reports are in the data.",
        [_STOCK, _REPORTS, ("mean", "Average jump ratio", _RATIO), ("ci_low", "95% range, low end", _RATIO),
         ("ci_high", "95% range, high end", _RATIO)],
    ),
    "Extra variance": (
        "What earnings adds on top of a normal day, turned back into a move. The biggest moves pull it up, "
        "so it is not what a straddle has to earn back.",
        [_STOCK, _REPORTS, ("extra_as_move", "Extra variance as a move", PERCENT),
         ("avg_move", "Average move", PERCENT),
         ("share_above_normal_day", "Reports above 1 sigma", "0%")],
    ),
    "Trend over time": (
        "Whether a stock's jump ratio is rising or falling. A trend only holds up if its p-value is below "
        "0.05 divided by the number of stocks. Otherwise it could be luck.",
        [_STOCK, _REPORTS, ("slope_per_report", "Change in ratio per report", "+0.000;-0.000;0.000"),
         ("r_squared", "R²", "0.00"), ("p_value", "p-value", "0.000"), ("holds_up", "Holds up?", None)],
    ),
    "Older vs newer reports": (
        "Each stock's older half of reports against its newer half. Volatility is a yearly number.",
        [_STOCK, ("first_n", "Older reports", WHOLE), ("second_n", "Newer reports", WHOLE),
         ("first_avg_move", "Average move, older", PERCENT),
         ("second_avg_move", "Average move, newer", PERCENT),
         ("first_avg_vol", "Normal volatility, older", PERCENT),
         ("second_avg_vol", "Normal volatility, newer", PERCENT)],
    ),
    "Baseline choices": (
        "The same study with other ways of picking normal days. The project uses a 5-day gap with past "
        "earnings days left out.",
        [("gap_days", "Gap in days", WHOLE), ("past_reports_left_out", "Past earnings days left out?", None),
         ("reports", "Reports", WHOLE), ("avg_ratio", "Average jump ratio", '0.00"x"'),
         ("median_ratio", "Median jump ratio", '0.00"x"'),
         ("reports_with_past_report_in_window", "Reports with a past report in the window", WHOLE)],
    ),
    "Straddle backtest": (
        "Totals for each strategy on past option prices. Profit is a % of the stock price.",
        [_STOCK, ("strategy", "Strategy", None), ("reports", "Reports", WHOLE),
         ("moved_more", "Beat the implied move", WHOLE), ("hit_rate", "Hit rate", "0%"),
         ("avg_pnl", "Average profit", PERCENT), ("avg_pnl_low", "95% range, low end", PERCENT),
         ("avg_pnl_high", "95% range, high end", PERCENT), ("worst_loss", "Worst loss", PERCENT)],
    ),
}


def study_tables(output_dir: Path, resamples: int = 10_000, seed: int = 0) -> dict[str, pd.DataFrame]:
    """The study's tables, built from its saved results. The backtest is only there if it has run."""
    events = pd.read_csv(
        output_dir / "earnings_events.csv", float_precision="round_trip", parse_dates=["event_date"]
    )
    tables = {
        "Earnings moves": analysis.move_stats(events),
        "Spread of jump ratios": analysis.distribution_stats(events),
        "Range for the average": analysis.bootstrap_table(events, n_resamples=resamples, seed=seed),
        "Extra variance": analysis.excess_variance_summary(events),
        "Trend over time": analysis.trend_table(events),
        "Older vs newer reports": analysis.halves_table(events),
    }
    tables = {name: table.reset_index() for name, table in tables.items()}
    tables["Baseline choices"] = pd.read_csv(output_dir / "baseline_checks.csv", float_precision="round_trip")
    totals = output_dir / backtest.SUMMARY_NAME
    if totals.exists():
        table = pd.read_csv(totals, float_precision="round_trip")
        tables["Straddle backtest"] = table.assign(strategy=table["strategy"].map(backtest.STRATEGIES))
    return tables


def write_study(output_dir: Path, resamples: int = 10_000, seed: int = 0) -> Path:
    """Save the study's main tables to study_results.xlsx."""
    workbook = Workbook()
    workbook.remove(workbook.active)
    tables = study_tables(output_dir, resamples, seed)
    for name, table in tables.items():
        columns = STUDY_SHEETS[name][1]
        rows = table[[key for key, _, _ in columns]].astype(object).values.tolist()
        # Whole numbers can come back as 31.0 when a table mixes types.
        rows = [
            [int(v) if column[2] == WHOLE else v for v, column in zip(row, columns, strict=True)]
            for row in rows
        ]
        write_table(workbook.create_sheet(name), [title for _, title, _ in columns], rows,
                    [number_format for _, _, number_format in columns])
    write_help(workbook, [
        *((name, STUDY_SHEETS[name][0]) for name in tables),
        ("Normal day", "One standard deviation of a stock's moves on ordinary days, also called 1 sigma."),
        ("Jump ratio", "The earnings move divided by a normal day."),
        (analysis.POOLED_LABEL, "All stocks together."),
    ])
    return save(workbook, output_dir / STUDY_NAME)
