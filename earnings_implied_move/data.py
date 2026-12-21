"""Load daily prices and earnings report dates from Yahoo Finance.

Both are saved as CSV files in cache_data/, so running the analysis again
doesn't download everything again. Use --refresh to get new data.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import yfinance as yf

DEFAULT_TICKERS = [
    "MSFT", "META", "GOOGL", "AMZN", "AAPL", "NVDA", "TSM", "ASML", "AMD", "AVGO", "ORCL", "INTC",
]
DEFAULT_CACHE_DIR = Path(__file__).resolve().parent.parent / "cache_data"
DEFAULT_YEARS = 8
# 8 years is about 32 quarterly reports. Yahoo doesn't follow this limit
# exactly and also mixes in future dates, so ask for plenty.
DEFAULT_EARNINGS_LIMIT = 80

EXCHANGE_TZ = "America/New_York"
# The market closes at 16:00 New York time. Wait a little longer so the
# closing price is final.
_CLOSE_IS_FINAL = pd.Timedelta(hours=16, minutes=15)


def _to_local_naive(index: pd.Index) -> pd.DatetimeIndex:
    """Keep the New York clock time and drop the time zone.

    Report times switch between winter time (-05:00) and summer time
    (-04:00). Read back from a CSV, that mix no longer behaves like dates.
    Only the local date and the local hour are needed, so the offset can go.
    """
    stamps = [pd.Timestamp(value) for value in index]
    return pd.DatetimeIndex([s.tz_localize(None) if s.tzinfo else s for s in stamps])


def drop_unfinished_day(prices: pd.DataFrame, now: pd.Timestamp) -> pd.DataFrame:
    """Remove today's row if the market hasn't closed yet.

    During the day Yahoo shows the latest price as today's "close". Using it
    would measure an earnings move before the day is over. `now` is New York
    time with no time zone attached.
    """
    if prices.empty or now >= now.normalize() + _CLOSE_IS_FINAL:
        return prices
    return prices[prices.index.normalize() < now.normalize()]


def new_york_now() -> pd.Timestamp:
    return pd.Timestamp.now(tz=EXCHANGE_TZ).tz_localize(None)


def _price_cache_path(ticker: str, cache_dir: Path) -> Path:
    return cache_dir / f"{ticker}_prices.csv"


def _earnings_cache_path(ticker: str, cache_dir: Path) -> Path:
    return cache_dir / f"{ticker}_earnings.csv"


def fetch_price_history(
    ticker: str,
    years: int = DEFAULT_YEARS,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    force_refresh: bool = False,
) -> pd.DataFrame:
    """Daily prices for one stock, oldest first."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = _price_cache_path(ticker, cache_dir)

    if path.exists() and not force_refresh:
        # round_trip makes pandas read back exactly the number that was
        # saved. The default reader can be off in the last digit.
        df = pd.read_csv(path, index_col=0, parse_dates=True, float_precision="round_trip")
        df.index.name = "Date"
        return df.sort_index()

    # Yahoo already adjusts these closes for splits, so don't do it again.
    # auto_adjust=False only means dividends are not adjusted for.
    df = yf.Ticker(ticker).history(period=f"{years}y", auto_adjust=False)
    if df.empty:
        raise ValueError(f"yfinance returned no price history for {ticker!r}")
    df.index = df.index.tz_localize(None)
    df.index.name = "Date"
    df = drop_unfinished_day(df.sort_index(), new_york_now())
    df.to_csv(path)
    return df


def fetch_earnings_dates(
    ticker: str,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    limit: int = DEFAULT_EARNINGS_LIMIT,
    force_refresh: bool = False,
) -> pd.DataFrame:
    """Past report dates for one stock, plus any future ones already scheduled."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = _earnings_cache_path(ticker, cache_dir)

    if path.exists() and not force_refresh:
        df = pd.read_csv(path, index_col=0, float_precision="round_trip")
        df.index = _to_local_naive(df.index)
        df.index.name = "Earnings Date"
        return df.sort_index()

    df = yf.Ticker(ticker).get_earnings_dates(limit=limit)
    if df is None or df.empty:
        raise ValueError(f"yfinance returned no earnings dates for {ticker!r}")
    df.index = _to_local_naive(df.index)
    df.index.name = "Earnings Date"
    df = df.sort_index()
    df.to_csv(path)
    return df


def load_ticker_data(
    ticker: str,
    years: int = DEFAULT_YEARS,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    force_refresh: bool = False,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    prices = fetch_price_history(ticker, years=years, cache_dir=cache_dir, force_refresh=force_refresh)
    earnings = fetch_earnings_dates(ticker, cache_dir=cache_dir, force_refresh=force_refresh)
    return prices, earnings


def load_all(
    tickers: list[str] = DEFAULT_TICKERS,
    years: int = DEFAULT_YEARS,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    force_refresh: bool = False,
) -> dict[str, tuple[pd.DataFrame, pd.DataFrame]]:
    return {
        ticker: load_ticker_data(ticker, years=years, cache_dir=cache_dir, force_refresh=force_refresh)
        for ticker in tickers
    }
