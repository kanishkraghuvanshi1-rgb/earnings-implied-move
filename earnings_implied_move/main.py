"""CLI: pull the data, measure every earnings jump, report, plot.

    python -m earnings_implied_move.main
    python -m earnings_implied_move.main --tickers MSFT NVDA --refresh
"""
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from . import analysis, data, events, plots, timing, volatility

DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parent.parent / "output"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Earnings-day moves vs normal daily volatility")
    p.add_argument("--tickers", nargs="+", default=data.DEFAULT_TICKERS)
    p.add_argument("--years", type=int, default=data.DEFAULT_YEARS)
    p.add_argument("--window", type=int, default=volatility.BASELINE_WINDOW,
                   help="baseline vol window, trading days")
    p.add_argument("--buffer", type=int, default=volatility.BASELINE_BUFFER,
                   help="trading days excluded immediately before the print")
    p.add_argument("--resamples", type=int, default=10_000, help="bootstrap resamples")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--refresh", action="store_true", help="re-download instead of using the CSV cache")
    p.add_argument("--cache-dir", type=Path, default=data.DEFAULT_CACHE_DIR)
    p.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    return p.parse_args(argv)


def _fmt(df: pd.DataFrame) -> str:
    return df.to_string(float_format=lambda v: f"{v:,.4f}")


def run(args: argparse.Namespace) -> pd.DataFrame:
    print(f"Loading {len(args.tickers)} tickers ({args.years}y) ...")
    loaded = data.load_all(
        args.tickers, years=args.years, cache_dir=args.cache_dir, force_refresh=args.refresh
    )
    for ticker, (prices, earnings) in loaded.items():
        print(f"  {ticker}: {len(prices)} sessions, {len(earnings)} listed earnings dates")

    table = events.build_event_table(loaded, window=args.window, buffer=args.buffer)
    if table.empty:
        raise SystemExit("No usable earnings events — try a longer history.")

    for ticker, count in events.short_history(table, args.tickers).items():
        print(f"  WARNING: {ticker} has only {count} usable reports (fewer than {events.MIN_REPORTS})")
    notes = pd.concat([timing.time_notes(t, *loaded[t]) for t in loaded], ignore_index=True)
    if not notes.empty:
        print("\nReport times that needed a closer look:")
        print(notes.to_string(index=False))

    args.output_dir.mkdir(parents=True, exist_ok=True)
    events_csv = args.output_dir / "earnings_events.csv"
    table.to_csv(events_csv, index=False)

    print(
        f"\n{len(table)} usable earnings events "
        f"({table['event_date'].min().date()} to {table['event_date'].max().date()}), "
        f"baseline = {args.window}d vol ending {args.buffer}d before the print\n"
    )

    print("=" * 78)
    print("JUMP RATIO DISTRIBUTION  (realized earnings move / expected 1-day move)")
    print("=" * 78)
    print(_fmt(analysis.distribution_stats(table)))

    print("\n" + "=" * 78)
    print(f"BOOTSTRAP 95% CI ON MEAN JUMP RATIO  ({args.resamples:,} resamples)")
    print("=" * 78)
    print(_fmt(analysis.bootstrap_table(
        table, n_resamples=args.resamples, seed=args.seed
    )))

    print("\n" + "=" * 78)
    print("MATURITY TREND  (jump ratio regressed on event index)")
    print("=" * 78)
    print(_fmt(analysis.maturity_trend_table(table)))

    print("\n" + "=" * 78)
    print("EXCESS JUMP VARIANCE  (realized^2 - expected^2)")
    print("=" * 78)
    print(_fmt(analysis.excess_variance_summary(table)))

    hist = plots.plot_jump_ratio_histogram(table, args.output_dir / "jump_ratio_histogram.png")
    over_time = plots.plot_ratio_over_time(table, args.output_dir / "jump_ratio_over_time.png")

    print(f"\nWrote {events_csv.name}, {hist.name}, {over_time.name} to {args.output_dir}")
    return table


def main(argv: list[str] | None = None) -> None:
    run(parse_args(argv))


if __name__ == "__main__":
    main()
