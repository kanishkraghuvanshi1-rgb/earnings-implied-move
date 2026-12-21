"""Read and write the call cards in calls/.

A card is a Markdown file. The code owns the numbers at the top and the part
between the two result markers. Everything else belongs to the person writing
the call and is never changed.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

DEFAULT_CALLS_DIR = Path(__file__).resolve().parent.parent / "calls"

RESULT_START = "<!-- result:start -->"
RESULT_END = "<!-- result:end -->"
BUY, SELL, FAIR = "buy straddle", "sell straddle", "fair"

_TIMING_WORDS = {"BMO": "before the open", "AMC": "after the close"}
_NAME = re.compile(r"\d{4}-\d{2}-\d{2}-[A-Z0-9.\-]+\.md")


@dataclass(frozen=True)
class Card:
    path: Path
    numbers: dict
    call: str | None  # buy straddle, sell straddle, fair, or None if not readable
    result: dict | None  # None until the card is scored


def _pct(value: float | None, sign: bool = False) -> str:
    if value is None or pd.isna(value):
        return "n/a"
    return f"{value:+.1%}" if sign else f"{value:.1%}"


def comment(kind: str, values: dict) -> str:
    """Full-precision numbers, hidden on the page, for the code to read back."""
    return f"<!-- {kind}: {json.dumps(values)} -->"


def read_comment(kind: str, text: str) -> dict | None:
    found = re.search(rf"^<!-- {kind}: (\{{.*\}}) -->$", text, flags=re.MULTILINE)
    return json.loads(found.group(1)) if found else None


PRICE_LABELS = ("Stock price", "Strike", "Straddle price (call plus put)")


def setup(row: dict) -> list[tuple[str, object]]:
    """The facts about the report and the options that sit above a card's table."""
    return [
        ("Report date", row["report_date"]),
        ("Reports", _TIMING_WORDS[row["report_timing"]]),
        ("Numbers from", row["preview_date"]),
        ("Stock price", float(row["spot"])),
        ("Strike", float(row["strike"])),
        ("Straddle price (call plus put)", float(row["straddle_price"])),
        ("Options expire", row["expiry"]),
    ]


def facts(row: dict) -> list[tuple[str, object]]:
    """Every line of a card's table. A plain number here is a move or a volatility."""
    lines = [
        ("Options-implied move", row["implied_move"]),
        ("Expected from history, median-based", row["expected_move_median"]),
        ("Expected from history, average-based", row["expected_move_average"]),
        ("Same two without the biggest normal day, median / average",
         f"{_pct(row['expected_move_median_without_biggest_day'])} / "
         f"{_pct(row['expected_move_average_without_biggest_day'])}"),
        ("Usual range (25th to 75th percentile)",
         f"{_pct(row['expected_move_low'])} to {_pct(row['expected_move_high'])}"),
        (f"Last {row['recent_reports']} reports, median / average move",
         f"{_pct(row['recent_median_move'])} / {_pct(row['recent_average_move'])}"),
        (f"All {row['all_reports']} reports, median / average move",
         f"{_pct(row['all_median_move'])} / {_pct(row['all_average_move'])}"),
        ("Moved more than today's implied move",
         f"{row['recent_above_implied']} of last {row['recent_reports']}"),
        ("Last 4 reports / the 4 before, average move",
         f"{_pct(row['last_4_average'])} / {_pct(row['previous_4_average'])}"),
        ("Normal volatility now / usual level (yearly)",
         f"{_pct(row['baseline_vol'])} / {_pct(row['usual_baseline_vol'])}"),
        ("Normal volatility now without its biggest day",
         f"{_pct(row['baseline_vol_without_biggest_day'])} (leaves out "
         f"{_pct(row['biggest_normal_day_move'], sign=True)} on {row['biggest_normal_day']})"),
        ("Biggest move in the data",
         f"{_pct(row['biggest_move'], sign=True)} on {row['biggest_move_date']}"),
    ]
    if row.get("priced_reports"):
        lines.insert(8, ("Moved more than options priced at the time",
                         f"{row['beat_priced_at_the_time']} of last {row['priced_reports']}"))
    return lines


def render(row: dict, warnings: list[str]) -> str:
    """The text of a new card, with the writing sections left empty."""
    lines = [(name, _pct(value) if isinstance(value, float) else value) for name, value in facts(row)]
    lines[0] = (lines[0][0], f"**{lines[0][1]}**")
    table = "\n".join(f"| {name} | {value} |" for name, value in lines)
    notes = "".join(f"> **Careful:** {w}\n>\n" for w in warnings).removesuffix(">\n")
    return f"""# {row['ticker']} earnings, {row['report_date']}

{comment('numbers', row)}

Reports {_TIMING_WORDS[row['report_timing']]}. Numbers from {row['preview_date']}: stock at \
{row['spot']:,.2f}, straddle (call plus put) at the {row['strike']:g} strike costs \
{row['straddle_price']:,.2f} and expires {row['expiry']}.

| | |
|---|---|
{table}

{notes}
## Context



## My estimate



## Call (buy straddle / sell straddle / fair)



## Why



## Wrong if



## Confidence



## Result

{RESULT_START}
{RESULT_END}
"""


def create(row: dict, warnings: list[str], calls_dir: Path = DEFAULT_CALLS_DIR) -> tuple[Path, bool]:
    """Write a new card. An existing card is never overwritten."""
    path = calls_dir / f"{row['report_date']}-{row['ticker']}.md"
    if path.exists():
        return path, False
    calls_dir.mkdir(parents=True, exist_ok=True)
    path.write_text(render(row, warnings), encoding="utf-8")
    return path, True


def read_call(text: str) -> str | None:
    """The call from the Call section: its first line has to start with buy, sell or fair."""
    section = re.search(r"^## Call\b[^\n]*\n(.*?)(?=^## |\Z)", text, flags=re.MULTILINE | re.DOTALL)
    if not section:
        return None
    words = re.findall(r"[a-z]+", section.group(1).lower())
    return {"buy": BUY, "sell": SELL, "fair": FAIR}.get(words[0]) if words else None


def read(path: Path) -> Card | None:
    """Read a card back, or None if the file isn't one."""
    text = path.read_text(encoding="utf-8")
    numbers = read_comment("numbers", text)
    if numbers is None:
        return None
    return Card(path, numbers, read_call(text), read_comment("result", text))


def read_all(calls_dir: Path = DEFAULT_CALLS_DIR) -> list[Card]:
    """Every card, oldest report first."""
    if not calls_dir.exists():
        return []
    found = [read(p) for p in sorted(calls_dir.glob("*.md")) if _NAME.fullmatch(p.name)]
    return [c for c in found if c is not None]


def summary_table(found: list[Card], link_prefix: str = "") -> str:
    """All calls in one Markdown table, each linking to its card."""
    lines = [
        "| report date | stock | implied move | my call | actual move | result |",
        "|---|---|---|---|---|---|",
    ]
    for card in found:
        n, r = card.numbers, card.result
        link = f"[{n['report_date']}]({link_prefix}{card.path.name})"
        actual = _pct(r["actual_move"], sign=True) if r else "not yet"
        outcome = r["outcome"] if r else "open"
        lines.append(
            f"| {link} | {n['ticker']} | {_pct(n['implied_move'])} | {card.call or 'not written'} "
            f"| {actual} | {outcome} |"
        )
    return "\n".join(lines)


def write_summary(calls_dir: Path = DEFAULT_CALLS_DIR) -> None:
    """Save the table of all calls as calls/README.md, once there is a card."""
    found = read_all(calls_dir)
    if found:
        text = f"# Calls\n\nOne row per call card.\n\n{summary_table(found)}\n"
        (calls_dir / "README.md").write_text(text, encoding="utf-8")
