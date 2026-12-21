"""Compare what options are pricing for the next report with the stock's history.

    python -m earnings_implied_move.preview
    python -m earnings_implied_move.preview --cards MSFT NVDA

Best run while the market is open, because option quotes after the close are
often missing or stale.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf
from pandas.tseries.holiday import (
    AbstractHolidayCalendar,
    GoodFriday,
    Holiday,
    USLaborDay,
    USMartinLutherKingJr,
    USMemorialDay,
    USPresidentsDay,
    USThanksgivingDay,
    nearest_workday,
    sunday_to_monday,
)

from . import backtest, cards, data, events, readme, timing
from . import volatility as vol

ROOT = Path(__file__).resolve().parent.parent
MAX_DAYS_TO_REPORT = 7
MAX_TRADING_DAYS_TO_EXPIRY = 5
RECENT_REPORTS = 8


class _MarketHolidays(AbstractHolidayCalendar):
    """Days the US stock market is closed."""

    rules = [
        Holiday("New Year", month=1, day=1, observance=sunday_to_monday),
        USMartinLutherKingJr,
        USPresidentsDay,
        GoodFriday,
        USMemorialDay,
        Holiday("Juneteenth", month=6, day=19, start_date="2022-01-01", observance=nearest_workday),
        Holiday("Independence Day", month=7, day=4, observance=nearest_workday),
        USLaborDay,
        USThanksgivingDay,
        Holiday("Christmas", month=12, day=25, observance=nearest_workday),
    ]


class PreviewError(Exception):
    """Something needed for this stock is missing, so it is skipped."""


@dataclass(frozen=True)
class OptionQuote:
    spot: float
    expiry: pd.Timestamp
    strike: float
    straddle_price: float
    used_last_price: bool


def next_report(ticker: str, earnings: pd.DataFrame, now: pd.Timestamp) -> timing.ReportTime:
    """The first report that hasn't come out yet.

    A before-open report counts as out once its date starts, since many come
    out overnight.
    """
    for report in timing.report_times(ticker, earnings):
        if report.session is None:
            continue
        out_at = report.day + pd.Timedelta(hours=16 if report.session == timing.AFTER_CLOSE else 0)
        if out_at > now:
            return report
    raise PreviewError("no upcoming report date")


def first_expiry(expiries: list[str], report: timing.ReportTime) -> pd.Timestamp:
    """The first expiry that still covers the reaction to the report.

    For a before-open report that can be the same day, because those options
    trade until that day's close.
    """
    for expiry in sorted(pd.Timestamp(e) for e in expiries):
        same_day_ok = report.session == timing.BEFORE_OPEN and expiry == report.day
        if expiry > report.day or same_day_ok:
            return expiry
    raise PreviewError("no option expiry after the report")


def trading_days_between(start: pd.Timestamp, end: pd.Timestamp) -> int:
    """Trading days after `start`, up to and including `end`."""
    holidays = _MarketHolidays().holidays(start, end).values.astype("datetime64[D]")
    day = pd.Timedelta(days=1)
    return int(np.busday_count((start + day).date(), (end + day).date(), holidays=holidays))


def _option_price(row: pd.Series) -> tuple[float, bool]:
    """Middle of bid and ask, or the last trade (True) if the quote is unusable."""
    bid, ask, last = (float(row[c]) if pd.notna(row[c]) else 0.0 for c in ("bid", "ask", "lastPrice"))
    if bid > 0 and ask >= bid:
        return (bid + ask) / 2, False
    if last > 0:
        return last, True
    raise PreviewError("no usable option price")


def at_the_money(
    calls: pd.DataFrame, puts: pd.DataFrame, spot: float, expiry: pd.Timestamp
) -> OptionQuote:
    """Price the call plus put at the strike closest to the stock price."""
    calls, puts = (df.drop_duplicates("strike").set_index("strike") for df in (calls, puts))
    strikes = calls.index.intersection(puts.index)
    if strikes.empty or not spot > 0:
        raise PreviewError("no matching call and put")
    strike = min(strikes, key=lambda k: abs(k - spot))
    call, call_last = _option_price(calls.loc[strike])
    put, put_last = _option_price(puts.loc[strike])
    return OptionQuote(spot, expiry, float(strike), call + put, call_last or put_last)


def fetch_quote(ticker: str, report: timing.ReportTime, last_close: float) -> OptionQuote:
    """Today's at-the-money straddle from Yahoo, for the first expiry after the report."""
    stock = yf.Ticker(ticker)
    expiry = first_expiry(list(stock.options), report)
    chain = stock.option_chain(expiry.strftime("%Y-%m-%d"))
    spot = (chain.underlying or {}).get("regularMarketPrice") or last_close
    return at_the_money(chain.calls, chain.puts, float(spot), expiry)


def current_window(
    ticker: str, prices: pd.DataFrame, earnings: pd.DataFrame, now: pd.Timestamp
) -> pd.Series:
    """Daily returns on the normal days as of now, with the same rules as the study.

    That means 60 normal days, no earlier earnings days, and the last 5
    trading days left out.
    """
    close = events.clean_close(prices)
    sessions = pd.DatetimeIndex(close.index)
    anchor = max(sessions[-1], now.normalize())
    return vol.baseline_window_returns(
        vol.log_returns(close), anchor, skip_dates=events.reaction_days(ticker, sessions, earnings)
    )


def build_preview(
    ticker: str,
    prices: pd.DataFrame,
    earnings: pd.DataFrame,
    report: timing.ReportTime,
    quote: OptionQuote,
    now: pd.Timestamp,
    straddles: pd.DataFrame | None = None,
) -> dict:
    """Every number for one stock's next report.

    `straddles` is the private file of past option prices, if there is one.
    """
    history = pd.DataFrame(events.build_events_for_ticker(ticker, prices, earnings))
    window = current_window(ticker, prices, earnings, now)
    baseline = vol.realized_vol(window)
    if history.empty or not baseline > 0:
        raise PreviewError("not enough price history")

    normal_day = vol.expected_one_day_move(baseline)
    calmer_window, biggest_day = vol.without_biggest_day(window)
    calmer_vol = vol.realized_vol(calmer_window)
    calmer_day = vol.expected_one_day_move(calmer_vol)
    ratios, moves = history["jump_ratio"], history["realized_move"]
    recent = moves.tail(RECENT_REPORTS)
    implied = quote.straddle_price / quote.spot
    biggest = history.loc[moves.idxmax()]
    usual_vol = float(history["baseline_vol"].median())
    past_priced = {} if straddles is None else backtest.moved_more_counts(straddles, history)
    beat_priced, priced = past_priced.get(ticker, (None, None))
    # Two full sets of 4 are needed to compare them.
    enough = len(moves) >= 8

    return {
        "ticker": ticker,
        "preview_date": now.strftime("%Y-%m-%d"),
        "report_date": report.day.strftime("%Y-%m-%d"),
        "report_timing": report.session,
        "days_to_report": int((report.day - now.normalize()).days),
        "spot": quote.spot,
        "expiry": quote.expiry.strftime("%Y-%m-%d"),
        "trading_days_to_expiry": trading_days_between(report.day, quote.expiry),
        "strike": quote.strike,
        "straddle_price": quote.straddle_price,
        "used_last_price": quote.used_last_price,
        "implied_move": implied,
        "normal_day": normal_day,
        "expected_move_median": normal_day * float(ratios.median()),
        "expected_move_average": normal_day * float(ratios.mean()),
        "expected_move_low": normal_day * float(ratios.quantile(0.25)),
        "expected_move_high": normal_day * float(ratios.quantile(0.75)),
        "expected_move_median_without_biggest_day": calmer_day * float(ratios.median()),
        "expected_move_average_without_biggest_day": calmer_day * float(ratios.mean()),
        "recent_reports": len(recent),
        "recent_median_move": float(recent.median()),
        "recent_average_move": float(recent.mean()),
        "recent_above_implied": int((recent > implied).sum()),
        "beat_priced_at_the_time": beat_priced,
        "priced_reports": priced,
        "all_reports": len(moves),
        "all_median_move": float(moves.median()),
        "all_average_move": float(moves.mean()),
        "last_4_average": float(moves.iloc[-4:].mean()) if enough else float("nan"),
        "previous_4_average": float(moves.iloc[-8:-4].mean()) if enough else float("nan"),
        "baseline_vol": baseline,
        "baseline_vol_without_biggest_day": calmer_vol,
        "biggest_normal_day": biggest_day.strftime("%Y-%m-%d"),
        "biggest_normal_day_move": float(np.expm1(window[biggest_day])),
        "usual_baseline_vol": usual_vol,
        "biggest_move": float(biggest["signed_move"]),
        "biggest_move_date": biggest["event_date"].strftime("%Y-%m-%d"),
    }


def warnings_for(row: dict) -> list[str]:
    """Reasons to be careful with the implied move."""
    out = []
    if row["days_to_report"] > MAX_DAYS_TO_REPORT:
        out.append(
            f"The report is {row['days_to_report']} days away, so the implied move also covers many "
            "normal days and is overstated."
        )
    if row["trading_days_to_expiry"] > MAX_TRADING_DAYS_TO_EXPIRY:
        out.append(
            f"The first expiry is {row['trading_days_to_expiry']} trading days after the report, so the "
            "implied move is overstated."
        )
    if row["used_last_price"]:
        out.append("Bid or ask was missing or made no sense, so the last trade is used. It may be old.")
    if row["recent_reports"] < RECENT_REPORTS:
        out.append(f"Only {row['recent_reports']} usable past reports.")
    return out


def _summary(rows: list[dict]) -> str:
    def pct(value: float) -> str:
        return "n/a" if pd.isna(value) else f"{value:.1%}"

    return pd.DataFrame([{
        "stock": r["ticker"],
        "report": f"{r['report_date']} {r['report_timing']}",
        "expiry": r["expiry"],
        "implied": pct(r["implied_move"]),
        "exp. median": pct(r["expected_move_median"]),
        "exp. average": pct(r["expected_move_average"]),
        "same w/o big day": f"{pct(r['expected_move_median_without_biggest_day'])}/"
                            f"{pct(r['expected_move_average_without_biggest_day'])}",
        "range": f"{pct(r['expected_move_low'])}-{pct(r['expected_move_high'])}",
        f"last {RECENT_REPORTS} med/avg": f"{pct(r['recent_median_move'])}/{pct(r['recent_average_move'])}",
        "all med/avg": f"{pct(r['all_median_move'])}/{pct(r['all_average_move'])}",
        "beat implied": f"{r['recent_above_implied']} of {r['recent_reports']}",
        "last 4/prev 4": f"{pct(r['last_4_average'])}/{pct(r['previous_4_average'])}",
        "vol now/w/o big day/usual": f"{r['baseline_vol']:.0%}/{r['baseline_vol_without_biggest_day']:.0%}/"
                                     f"{r['usual_baseline_vol']:.0%}",
        "biggest": f"{r['biggest_move']:+.1%} {r['biggest_move_date']}",
    } for r in rows]).to_string(index=False)


def run(args: argparse.Namespace, now: pd.Timestamp | None = None) -> list[dict]:
    now = now if now is not None else data.new_york_now()
    wanted = [t.upper() for t in args.cards]
    tickers = list(dict.fromkeys([*(t.upper() for t in args.tickers), *wanted]))

    straddles = backtest.load_straddles(args.straddles)
    rows, skipped = [], []
    for ticker in tickers:
        try:
            prices, earnings = data.load_ticker_data(
                ticker, cache_dir=args.cache_dir, force_refresh=not args.use_saved
            )
            report = next_report(ticker, earnings, now)
            quote = fetch_quote(ticker, report, float(events.clean_close(prices).iloc[-1]))
            rows.append(build_preview(ticker, prices, earnings, report, quote, now, straddles))
        except Exception as error:  # noqa: BLE001 - one bad stock shouldn't stop the others
            skipped.append(f"{ticker}: {error or type(error).__name__}")

    if rows:
        rows.sort(key=lambda r: r["report_date"])
        path = args.output_dir / "previews" / f"{now:%Y-%m-%d}.csv"
        path.parent.mkdir(parents=True, exist_ok=True)
        table = pd.DataFrame(rows)
        table["warnings"] = [" ".join(warnings_for(r)) for r in rows]
        table.to_csv(path, index=False)
        print(_summary(rows))
        print(f"\nSaved to {path}")
        for row in rows:
            for warning in warnings_for(row):
                print(f"WARNING {row['ticker']}: {warning}")
    for line in skipped:
        print(f"SKIPPED {line}")

    for row in rows:
        if row["ticker"] in wanted:
            path, created = cards.create(row, warnings_for(row), args.calls_dir)
            print(f"{'Created' if created else 'Already exists, left as it is:'} {path}")
    if wanted:
        cards.write_summary(args.calls_dir)
        if args.calls_dir == cards.DEFAULT_CALLS_DIR:
            readme.update()
    return rows


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="What options price for the next reports, against history")
    p.add_argument("--tickers", nargs="+", default=data.DEFAULT_TICKERS)
    p.add_argument("--cards", nargs="+", default=[], metavar="TICKER",
                   help="also write a call card for these")
    p.add_argument("--use-saved", action="store_true", help="use saved prices and dates instead of new ones")
    p.add_argument("--cache-dir", type=Path, default=data.DEFAULT_CACHE_DIR)
    p.add_argument("--output-dir", type=Path, default=ROOT / "output")
    p.add_argument("--straddles", type=Path, default=backtest.DEFAULT_STRADDLES)
    p.add_argument("--calls-dir", type=Path, default=cards.DEFAULT_CALLS_DIR)
    run(p.parse_args(argv))


if __name__ == "__main__":
    main()
