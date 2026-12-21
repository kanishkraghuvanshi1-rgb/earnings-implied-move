"""Data loading for the earnings move study.

Pulls daily OHLCV bars and historical earnings-announcement dates from
Yahoo Finance via `yfinance`, and caches both to local CSVs so repeat
runs (tweaking the analysis, re-plotting, etc.) don't re-hit the network
or get rate-limited.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import yfinance as yf

DEFAULT_TICKERS = ["MSFT", "AAPL", "NVDA", "GOOGL", "AMZN", "META"]
DEFAULT_CACHE_DIR = Path(__file__).resolve().parent.parent / "cache_data"
DEFAULT_YEARS = 8
# get_earnings_dates returns at most `limit` rows (mixes past reports and
# already-scheduled future ones). 8 years is ~32 quarterly prints, so ask
# for a generous multiple to make sure we don't truncate the history.
DEFAULT_EARNINGS_LIMIT = 80


def _to_local_naive(index: pd.Index) -> pd.DatetimeIndex:
    """Exchange-local wall time with the UTC offset dropped.

    Earnings timestamps come back tz-aware, and any multi-year history
    mixes EST (-05:00) and EDT (-04:00) offsets. Round-tripped through
    CSV that becomes an object-dtype index of differently-offset stamps
    that no longer behaves like dates at all. Only the local calendar date
    and the local hour carry meaning here (see events.classify_session),
    so drop the offset and keep the wall-clock reading.
    """
    stamps = [pd.Timestamp(value) for value in index]
    return pd.DatetimeIndex([s.tz_localize(None) if s.tzinfo else s for s in stamps])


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
    """Daily OHLCV bars for `ticker`, tz-naive and sorted by date, cached as CSV."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = _price_cache_path(ticker, cache_dir)

    if path.exists() and not force_refresh:
        # float_precision="round_trip": pandas' default CSV float parser
        # is fast but not correctly rounded, so a cached run would drift
        # ~1 ulp from a fresh one on every price.
        df = pd.read_csv(path, index_col=0, parse_dates=True, float_precision="round_trip")
        df.index.name = "Date"
        return df.sort_index()

    df = yf.Ticker(ticker).history(period=f"{years}y", auto_adjust=False)
    if df.empty:
        raise ValueError(f"yfinance returned no price history for {ticker!r}")
    # Drop the exchange tz offset: we only ever compare calendar dates
    # against earnings-date calendar dates, never across ticker exchanges.
    df.index = df.index.tz_localize(None)
    df.index.name = "Date"
    df = df.sort_index()
    df.to_csv(path)
    return df


def fetch_earnings_dates(
    ticker: str,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    limit: int = DEFAULT_EARNINGS_LIMIT,
    force_refresh: bool = False,
) -> pd.DataFrame:
    """Historical (and any already-scheduled future) earnings dates for `ticker`."""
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
