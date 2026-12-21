"""Run the study: load the data, measure every earnings move, save the results.

    python -m earnings_implied_move.main
    python -m earnings_implied_move.main --refresh
"""
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from . import analysis, backtest, data, events, plots, readme, timing, volatility, workbooks

DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parent.parent / "output"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="How far stocks move on earnings, against a normal day")
    p.add_argument("--tickers", nargs="+", default=data.DEFAULT_TICKERS)
    p.add_argument("--years", type=int, default=data.DEFAULT_YEARS)
    p.add_argument("--window", type=int, default=volatility.BASELINE_WINDOW,
                   help="how many normal days the baseline uses")
    p.add_argument("--buffer", type=int, default=volatility.BASELINE_BUFFER,
                   help="trading days left out right before the report")
    p.add_argument("--resamples", type=int, default=10_000, help="how many times to resample for the ranges")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--refresh", action="store_true", help="download new data instead of using saved files")
    p.add_argument("--cache-dir", type=Path, default=data.DEFAULT_CACHE_DIR)
    p.add_argument("--straddles", type=Path, default=backtest.DEFAULT_STRADDLES,
                   help="private file of past straddle prices, skipped if missing")
    p.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    return p.parse_args(argv)


def _show(title: str, df: pd.DataFrame, index: bool = True) -> None:
    print(f"\n{title}\n{'-' * len(title)}")
    print(df.to_string(float_format=lambda v: f"{v:,.4f}", index=index))


def run(args: argparse.Namespace) -> pd.DataFrame:
    print(f"Loading {len(args.tickers)} stocks ({args.years} years) ...")
    loaded = data.load_all(
        args.tickers, years=args.years, cache_dir=args.cache_dir, force_refresh=args.refresh
    )
    table = events.build_event_table(loaded, window=args.window, buffer=args.buffer)
    if table.empty:
        raise SystemExit("No usable earnings reports. Try a longer history.")

    for ticker, count in events.short_history(table, args.tickers).items():
        print(f"  WARNING: {ticker} has only {count} usable reports (fewer than {events.MIN_REPORTS})")
    notes = pd.concat([timing.time_notes(t, *loaded[t]) for t in loaded], ignore_index=True)
    if not notes.empty:
        print("\nReport times that needed a closer look:")
        print(notes.to_string(index=False))

    print(
        f"\n{len(table)} usable reports "
        f"({table['event_date'].min().date()} to {table['event_date'].max().date()}), baseline = "
        f"{args.window} normal days ending {args.buffer} trading days before the report"
    )
    checks = analysis.baseline_checks(loaded, window=args.window)

    _show("Earnings moves", analysis.move_stats(table))
    _show("Spread of the jump ratios", analysis.distribution_stats(table))
    _show(f"95% range for the average jump ratio ({args.resamples:,} resamples)",
          analysis.bootstrap_table(table, n_resamples=args.resamples, seed=args.seed))
    _show("Extra variance from earnings, shown as a move", analysis.excess_variance_summary(table))
    _show(f"Trend per stock (needs p below {analysis.trend_cutoff(table['ticker'].nunique()):.4f})",
          analysis.trend_table(table))
    _show("First half of the reports against the second half", analysis.halves_table(table))
    _show("How much the baseline choices matter", checks, index=False)

    args.output_dir.mkdir(parents=True, exist_ok=True)
    table.to_csv(args.output_dir / "earnings_events.csv", index=False)
    checks.to_csv(args.output_dir / "baseline_checks.csv", index=False)
    plots.plot_jump_ratio_histogram(table, args.output_dir / "jump_ratio_histogram.png")
    plots.plot_ratio_over_time(table, args.output_dir / "jump_ratio_over_time.png")
    plots.plot_average_move(table, args.output_dir / "average_move_by_stock.png")
    backtest.run(table, args.output_dir, args.straddles)
    workbooks.write_study(args.output_dir, args.resamples, args.seed)
    print(f"\nSaved the tables and charts to {args.output_dir}")
    print(f"Excel file: {args.output_dir / workbooks.STUDY_NAME}")

    # The README describes the standard run, so a custom one leaves it alone.
    usual = parse_args([])
    if all(getattr(args, k) == getattr(usual, k) for k in vars(usual) if k != "refresh"):
        readme.update()
    else:
        print("This run used custom settings, so README.md was not changed.")
    return table


def main(argv: list[str] | None = None) -> None:
    run(parse_args(argv))


if __name__ == "__main__":
    main()
