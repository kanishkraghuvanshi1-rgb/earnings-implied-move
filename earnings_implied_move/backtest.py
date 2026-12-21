"""Test a simple straddle rule on option prices from before past reports.

A straddle is one call plus one put at the same strike. The buyer makes money
if the stock moves far enough either way, the seller if it doesn't.

The prices come from data/bloomberg_straddles.csv, which is private and never
committed. Only totals are saved. Without the file, everything here is
skipped.

    python -m earnings_implied_move.backtest
"""
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from . import analysis, data, events

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_STRADDLES = ROOT / "data" / "bloomberg_straddles.csv"
SUMMARY_NAME = "backtest_summary.csv"

COLUMNS = ["ticker", "event_date", "spot", "straddle_price"]
# A stock needs this many earlier reports before the rule can be used.
MIN_PAST_REPORTS = 8
# The two sources can disagree on a report's date by a day or so.
_MAX_DAYS_APART = 3
_MAX_SPOT_GAP = 0.03

STRATEGIES = {
    "rule_median": "Rule, median-based",
    "rule_average": "Rule, average-based",
    "always_buy": "Always buy",
    "always_sell": "Always sell",
}


def load_straddles(path: Path = DEFAULT_STRADDLES) -> pd.DataFrame | None:
    """The exported straddle prices, or None if the file isn't there."""
    if not path.exists():
        return None
    df = pd.read_csv(path, float_precision="round_trip")
    missing = [c for c in COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"{path.name} is missing these columns: {', '.join(missing)}")
    df = df[COLUMNS].copy()
    df["ticker"] = df["ticker"].astype(str).str.split().str[0].str.upper()
    df["event_date"] = pd.to_datetime(df["event_date"]).dt.normalize()
    for column in ("spot", "straddle_price"):
        df[column] = pd.to_numeric(df[column], errors="coerce")
    good = (df["spot"] > 0) & (df["straddle_price"] > 0)
    return df[good].drop_duplicates(["ticker", "event_date"]).reset_index(drop=True)


def add_past_ratios(table: pd.DataFrame) -> pd.DataFrame:
    """Add the median and average jump ratio of each report's earlier reports.

    `shift` moves every ratio down one row first, so a report never sees its
    own result or anything later.
    """
    out = table.sort_values(["ticker", "event_date"]).copy()
    earlier = out.groupby("ticker")["jump_ratio"].shift(1)
    grouped = earlier.groupby(out["ticker"])
    out["past_reports"] = out.groupby("ticker").cumcount()
    out["past_median_ratio"] = grouped.transform(lambda s: s.expanding().median())
    out["past_average_ratio"] = grouped.transform(lambda s: s.expanding().mean())
    return out


def match_events(straddles: pd.DataFrame, table: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """Join each straddle to its measured report. Also returns any problems found."""
    history = add_past_ratios(table)
    rows, problems = [], []
    for s in straddles.itertuples():
        name = f"{s.ticker} {s.event_date.date()}"
        candidates = history[history["ticker"] == s.ticker]
        apart = (candidates["event_date"] - s.event_date).abs().dt.days
        if candidates.empty or apart.min() > _MAX_DAYS_APART:
            problems.append(f"{name}: no measured report near this date, left out")
            continue
        event = candidates.loc[apart.idxmin()]
        if event["past_reports"] < MIN_PAST_REPORTS:
            problems.append(f"{name}: fewer than {MIN_PAST_REPORTS} earlier reports, left out")
            continue
        if abs(s.spot / event["close_before"] - 1) > _MAX_SPOT_GAP:
            problems.append(f"{name}: spot is not close to Yahoo's close before the report, check the date")
        rows.append({
            "ticker": s.ticker,
            "event_date": event["event_date"],
            "implied_move": s.straddle_price / s.spot,
            "actual_move": event["realized_move"],
            "expected_median": event["expected_move"] * event["past_median_ratio"],
            "expected_average": event["expected_move"] * event["past_average_ratio"],
        })
    columns = ["ticker", "event_date", "implied_move", "actual_move", "expected_median", "expected_average"]
    matched = pd.DataFrame(rows, columns=columns).drop_duplicates(["ticker", "event_date"])
    return matched.sort_values(["ticker", "event_date"]).reset_index(drop=True), problems


def add_results(matched: pd.DataFrame) -> pd.DataFrame:
    """Profit or loss of every strategy on every report, as a % of the stock price.

    A buyer makes the actual move minus the implied move, a seller the
    opposite. Any value left in the options after the report is ignored.
    """
    out = matched.copy()
    buyer = out["actual_move"] - out["implied_move"]
    out["moved_more"] = out["actual_move"] > out["implied_move"]
    out["always_buy"] = buyer
    out["always_sell"] = -buyer
    out["rule_median"] = buyer.where(out["expected_median"] > out["implied_move"], -buyer)
    out["rule_average"] = buyer.where(out["expected_average"] > out["implied_move"], -buyer)
    return out


def summarize(results: pd.DataFrame) -> pd.DataFrame:
    """Hit rate, average profit and worst loss per strategy, by stock and overall."""
    groups = [(analysis.POOLED_LABEL, results), *results.groupby("ticker")]
    rows = []
    for ticker, group in groups:
        for key in STRATEGIES:
            pnl = group[key]
            spread = analysis.bootstrap_mean_ci(pnl)
            rows.append({
                "ticker": ticker,
                "strategy": key,
                "reports": len(group),
                "moved_more": int(group["moved_more"].sum()),
                "hit_rate": float((pnl > 0).mean()),
                "avg_pnl": float(pnl.mean()),
                "avg_pnl_low": spread.ci_low,
                "avg_pnl_high": spread.ci_high,
                # 0 if the strategy never lost.
                "worst_loss": float(min(pnl.min(), 0.0)),
            })
    return pd.DataFrame(rows)


def moved_more_counts(
    straddles: pd.DataFrame, table: pd.DataFrame, last: int = 8
) -> dict[str, tuple[int, int]]:
    """For each stock: how many of its last reports beat the implied move, out of how many."""
    matched, _ = match_events(straddles, table)
    results = add_results(matched)
    out = {}
    for ticker, group in results.groupby("ticker"):
        recent = group.tail(last)
        out[str(ticker)] = (int(recent["moved_more"].sum()), len(recent))
    return out


def run(table: pd.DataFrame, output_dir: Path, path: Path = DEFAULT_STRADDLES) -> pd.DataFrame | None:
    """Run the backtest and save the totals. Returns None if there is nothing to test."""
    straddles = load_straddles(path)
    if straddles is None:
        print(f"\nNo {path.name} found, so the straddle backtest is skipped.")
        return None
    matched, problems = match_events(straddles, table)
    for problem in problems:
        print(f"  {problem}")
    if matched.empty:
        print("\nNone of the straddle prices match a measured report, so there is nothing to test.")
        return None

    summary = summarize(add_results(matched))
    output_dir.mkdir(parents=True, exist_ok=True)
    summary.to_csv(output_dir / SUMMARY_NAME, index=False)
    print(f"\nStraddle backtest on {len(matched)} reports")
    print(summary.to_string(index=False, float_format=lambda v: f"{v:.4f}"))
    return summary


def main(argv: list[str] | None = None) -> None:
    from . import readme, workbooks  # here because these also use this file

    p = argparse.ArgumentParser(description="Test the straddle rule on past reports")
    p.add_argument("--file", type=Path, default=DEFAULT_STRADDLES)
    p.add_argument("--cache-dir", type=Path, default=data.DEFAULT_CACHE_DIR)
    p.add_argument("--output-dir", type=Path, default=ROOT / "output")
    args = p.parse_args(argv)
    if not args.file.exists():
        run(pd.DataFrame(), args.output_dir, args.file)
        return
    table = events.build_event_table(data.load_all(cache_dir=args.cache_dir))
    if run(table, args.output_dir, args.file) is not None and args.output_dir == readme.DEFAULT_OUTPUT_DIR:
        readme.update()
        workbooks.write_study(args.output_dir)


if __name__ == "__main__":
    main()
