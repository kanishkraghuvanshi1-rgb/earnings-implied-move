"""Fill in what happened on every call card whose report is out.

    python -m earnings_implied_move.score

Only the part between the two result markers changes. A "What I learned" line
is added under it once and then left alone.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from . import cards, data, events, readme

# Companies sometimes move a report by a few days after a card is written.
_MAX_DAYS_MOVED = 14
_LEARNED = "**What I learned:**"


def find_report(card: cards.Card, prices: pd.DataFrame, earnings: pd.DataFrame) -> dict | None:
    """The move over the card's report, or None if it isn't out yet.

    Uses the same two closes as the study. Reports from before the card was
    written are ignored.
    """
    numbers = card.numbers
    planned = pd.Timestamp(numbers["report_date"])
    written = pd.Timestamp(numbers["preview_date"])
    close = events.clean_close(prices)
    sessions = pd.DatetimeIndex(close.index)
    found = [
        r for r in events.bracketed_reports(numbers["ticker"], sessions, earnings)
        if r[0].day >= written and abs((r[0].day - planned).days) <= _MAX_DAYS_MOVED
    ]
    if not found:
        return None
    report, before, after = min(found, key=lambda r: abs((r[0].day - planned).days))
    return {
        "report_date": report.day.strftime("%Y-%m-%d"),
        "close_before_date": sessions[before].strftime("%Y-%m-%d"),
        "close_after_date": sessions[after].strftime("%Y-%m-%d"),
        "actual_move": float(close.iloc[after] / close.iloc[before] - 1),
    }


def judge(call: str | None, implied: float, actual: float) -> str:
    """Was the call right? A fair call is recorded but not counted."""
    if call is None:
        return "no call"
    if call == cards.FAIR:
        return "not counted"
    if abs(actual) == implied:
        return "tie"
    bigger = abs(actual) > implied
    return "right" if bigger == (call == cards.BUY) else "wrong"


def build_result(card: cards.Card, found: dict) -> dict:
    implied, actual = card.numbers["implied_move"], found["actual_move"]
    return {**found, "buyer_pnl": abs(actual) - implied, "call": card.call,
            "outcome": judge(card.call, implied, actual)}


def render_result(card: cards.Card, result: dict) -> str:
    implied, actual = card.numbers["implied_move"], result["actual_move"]
    size = "bigger" if abs(actual) > implied else "smaller" if abs(actual) < implied else "the same"
    direction = "up" if actual > 0 else "down" if actual < 0 else "flat"
    lines = [
        ("Actual move", f"**{actual:+.1%}** ({direction}), {result['close_before_date']} close to "
                        f"{result['close_after_date']} close"),
        ("Against the implied move", f"{size} ({abs(actual):.1%} vs {implied:.1%})"),
        ("Straddle buyer's profit or loss", f"{result['buyer_pnl']:+.1%} of the stock price"),
        ("My call", card.call or "none written, or it doesn't start with buy, sell or fair"),
        ("Result", f"**{result['outcome']}**"),
    ]
    table = "\n".join(f"| {name} | {value} |" for name, value in lines)
    moved = ""
    if result["report_date"] != card.numbers["report_date"]:
        moved = f"\nThe report came out on {result['report_date']}, not the date on this card.\n"
    return f"""{cards.comment('result', result)}

| | |
|---|---|
{table}
{moved}
The profit or loss is the actual move minus the implied move. It ignores any time value left in the
options after the report. A seller makes the opposite."""


def fill_in(text: str, result_text: str) -> str:
    """Replace what is between the result markers and nothing else."""
    if text.count(cards.RESULT_START) != 1 or text.count(cards.RESULT_END) != 1:
        raise ValueError("the result markers are missing or repeated")
    before, rest = text.split(cards.RESULT_START)
    if cards.RESULT_END not in rest:
        raise ValueError("the result markers are in the wrong order")
    after = rest.split(cards.RESULT_END)[1]
    if _LEARNED not in after:
        after = f"\n\n{_LEARNED}{after}"
    return f"{before}{cards.RESULT_START}\n{result_text}\n{cards.RESULT_END}{after}"


def run(args: argparse.Namespace) -> None:
    found = cards.read_all(args.calls_dir)
    if not found:
        print("No call cards yet.")
        return

    loaded: dict[str, tuple[pd.DataFrame, pd.DataFrame]] = {}
    for card in found:
        ticker = card.numbers["ticker"]
        try:
            if ticker not in loaded:
                loaded[ticker] = data.load_ticker_data(
                    ticker, cache_dir=args.cache_dir, force_refresh=not args.use_saved
                )
            report = find_report(card, *loaded[ticker])
            if report is None:
                print(f"{card.path.name}: not out yet")
                continue
            result = build_result(card, report)
            # newline="" keeps the file's own line endings.
            with card.path.open(encoding="utf-8", newline="") as f:
                text = f.read()
            new_text = fill_in(text, render_result(card, result))
            if new_text != text:
                with card.path.open("w", encoding="utf-8", newline="") as f:
                    f.write(new_text)
            implied = card.numbers["implied_move"]
            print(f"{card.path.name}: moved {result['actual_move']:+.1%}, implied {implied:.1%}, "
                  f"call {card.call or 'not written'}: {result['outcome']}")
        except Exception as error:  # noqa: BLE001 - one bad card shouldn't stop the others
            print(f"SKIPPED {card.path.name}: {error or type(error).__name__}")

    cards.write_summary(args.calls_dir)
    print(f"\n{cards.summary_table(cards.read_all(args.calls_dir))}")
    if args.calls_dir == cards.DEFAULT_CALLS_DIR:
        readme.update()


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Fill in the results on call cards")
    p.add_argument("--use-saved", action="store_true", help="use saved prices and dates instead of new ones")
    p.add_argument("--cache-dir", type=Path, default=data.DEFAULT_CACHE_DIR)
    p.add_argument("--calls-dir", type=Path, default=cards.DEFAULT_CALLS_DIR)
    run(p.parse_args(argv))


if __name__ == "__main__":
    main()
