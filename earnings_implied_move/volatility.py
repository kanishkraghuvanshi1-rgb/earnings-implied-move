"""Volatility math for the earnings move study.

The model behind all of this: a stock's price path is a *diffusion* (many
small, roughly independent daily increments) punctuated by *jumps* at
scheduled information events. Between prints, daily moves scale like
sigma * sqrt(dt) and stdev of log returns is a decent estimator of sigma.
On the print itself the stock re-prices in one discrete step against news
that has nothing to do with yesterday's tape, so the diffusive estimate
systematically understates it. Everything below exists to quantify that
gap: measure the diffusion when it is clean, then compare it to what
actually happened across the announcement.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

TRADING_DAYS_PER_YEAR = 252
# Length of the baseline estimation window, in trading days. ~3 months:
# long enough that the stdev estimate isn't pure noise, short enough to
# track the stock's current vol regime rather than its history.
BASELINE_WINDOW = 60
# Trading days between the end of the baseline window and the print.
# See `baseline_window_returns` for why this gap exists.
BASELINE_BUFFER = 5


def log_returns(close: pd.Series) -> pd.Series:
    """Daily log returns. Log (not simple) returns because they're additive
    across time, which is what makes the sqrt-of-time vol scaling valid."""
    return np.log(close / close.shift(1)).dropna()


def annualize_vol(daily_return_stdev: float, trading_days: int = TRADING_DAYS_PER_YEAR) -> float:
    """Scale a daily stdev to an annual one.

    sqrt-of-time scaling, which assumes daily returns are serially
    uncorrelated. Roughly true for large caps away from events, and it is
    the same convention option markets quote in, so the resulting number
    is comparable to an implied vol.
    """
    return float(daily_return_stdev * np.sqrt(trading_days))


def realized_vol(returns: pd.Series, trading_days: int = TRADING_DAYS_PER_YEAR) -> float:
    """Annualized stdev of a series of daily log returns.

    ddof=1 (sample stdev) since these windows are short — 60 points — and
    we're estimating an unknown population sigma, not describing the
    sample. Note we do NOT de-mean against a long-run drift: the sample
    mean of the window is used, which is standard for realized-vol
    estimation over horizons this short where drift is negligible.
    """
    if len(returns) < 2:
        return float("nan")
    return annualize_vol(float(returns.std(ddof=1)), trading_days=trading_days)


def baseline_window_returns(
    returns: pd.Series,
    anchor_date: pd.Timestamp,
    window: int = BASELINE_WINDOW,
    buffer: int = BASELINE_BUFFER,
) -> pd.Series:
    """The `window` daily returns ending `buffer` trading days before `anchor_date`.

    `anchor_date` is the last session that closes before the announcement
    is public — the same close used as the event's "before" price.

    WHY THE BUFFER MATTERS (this is the whole point of the exercise):
    the days immediately preceding a print are not normal trading days.
    Three things contaminate them, all in the same direction:

      1. Positioning. Traders put on earnings bets — long straddles,
         directional exposure — in the last few sessions. That order flow
         moves the stock for reasons unrelated to its diffusive vol.
      2. Information leakage and anticipation. Peer prints, supplier data,
         channel checks, pre-announcements and analyst revisions cluster
         into the week before the report; the stock starts drifting toward
         the expected outcome.
      3. Gamma/hedging effects. Dealers hedging the earnings option
         interest mechanically add (or damp) realized movement.

    Include those sessions in the baseline and you inflate the "normal
    day" denominator with what is really pre-event jump risk. The jump
    ratio then comes out biased *low* — you'd conclude earnings matter
    less than they do, precisely because you let the earnings anticipation
    leak into your definition of a quiet day. Dropping the last `buffer`
    sessions makes the denominator an estimate of the stock's diffusive
    vol in the absence of the event.

    Returns an empty Series when there isn't enough history — the caller
    is expected to skip such events rather than estimate vol off a stub.
    """
    if buffer < 0 or window < 2:
        raise ValueError("window must be >= 2 and buffer must be >= 0")

    # Returns strictly before the anchor session: the anchor day's own
    # return is already partly the market bracing for the print.
    prior = returns.loc[returns.index < anchor_date]
    if buffer:
        prior = prior.iloc[:-buffer]
    if len(prior) < window:
        return prior.iloc[0:0]
    return prior.iloc[-window:]


def baseline_vol(
    returns: pd.Series,
    anchor_date: pd.Timestamp,
    window: int = BASELINE_WINDOW,
    buffer: int = BASELINE_BUFFER,
    trading_days: int = TRADING_DAYS_PER_YEAR,
) -> float:
    """Annualized diffusive vol going into an event. NaN if history is short."""
    win = baseline_window_returns(returns, anchor_date, window=window, buffer=buffer)
    if win.empty:
        return float("nan")
    return realized_vol(win, trading_days=trading_days)


def expected_one_day_move(annual_vol: float, trading_days: int = TRADING_DAYS_PER_YEAR) -> float:
    """What a *typical* single session is worth, given the annual vol.

    This is a 1-sigma move, not an expected absolute move: for a normal
    distribution E|r| = sigma * sqrt(2/pi) ~= 0.8 * sigma. Using 1 sigma
    keeps the ratio interpretable as "how many normal-day sigmas did the
    print deliver", which is the number traders actually think in.
    """
    return float(annual_vol / np.sqrt(trading_days))


def realized_earnings_move(close_before: float, close_after: float) -> float:
    """Absolute simple return across the announcement.

    Simple (not log) return here because the move is quoted and traded as
    a percentage — a straddle buyer's P&L is linear in this number — and
    at earnings-move magnitudes the log/simple gap is material.
    Direction is discarded: earnings surprise sign is close to a coin flip,
    the magnitude is what's persistently underpriced by diffusive vol.
    """
    return float(abs(close_after / close_before - 1.0))


def jump_ratio(realized_move: float, expected_move: float) -> float:
    """Realized earnings move in units of a normal day's 1-sigma move.

    4.0 means the stock moved four times as far as a typical session.
    """
    if expected_move <= 0 or not np.isfinite(expected_move):
        return float("nan")
    return float(realized_move / expected_move)


def excess_jump_variance(realized_move: float, expected_move: float) -> float:
    """Variance contributed by the print over and above a diffusive day.

    Variance is additive, so this is the piece of the day's variance that
    the jump component supplies. It's the quantity that matters for
    pricing: a variance swap or straddle across the event has to be paid
    for out of this, and unlike the ratio it's in units you can aggregate
    across events and compare to option premium.
    """
    return float(realized_move**2 - expected_move**2)
