"""Statistics on the measured jump ratios."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy import stats

POOLED_LABEL = "POOLED"


@dataclass(frozen=True)
class BootstrapResult:
    mean: float
    ci_low: float
    ci_high: float
    n: int
    n_resamples: int


@dataclass(frozen=True)
class TrendResult:
    slope: float
    intercept: float
    r_squared: float
    p_value: float
    n: int


def distribution_stats(events: pd.DataFrame, column: str = "jump_ratio") -> pd.DataFrame:
    """Per-ticker and pooled distribution of the jump ratio.

    Median and quartiles are reported alongside the mean deliberately.
    Earnings moves are fat-tailed and right-skewed — a couple of 8-sigma
    prints drag the mean well above the typical event — so mean-vs-median
    gap is itself the headline about tail risk.
    """
    def _stats(values: pd.Series) -> dict[str, float]:
        v = values.dropna()
        return {
            "n": int(len(v)),
            "mean": float(v.mean()),
            "median": float(v.median()),
            "p25": float(v.quantile(0.25)),
            "p75": float(v.quantile(0.75)),
            "stdev": float(v.std(ddof=1)) if len(v) > 1 else float("nan"),
            "min": float(v.min()),
            "max": float(v.max()),
        }

    rows = {ticker: _stats(group[column]) for ticker, group in events.groupby("ticker")}
    rows[POOLED_LABEL] = _stats(events[column])
    out = pd.DataFrame.from_dict(rows, orient="index")
    out.index.name = "ticker"
    return out


def bootstrap_mean_ci(
    values: np.ndarray | pd.Series,
    n_resamples: int = 10_000,
    confidence: float = 0.95,
    seed: int | None = 0,
) -> BootstrapResult:
    """Percentile bootstrap CI for the mean jump ratio.

    Bootstrap rather than a t-interval because the sampling distribution
    assumptions behind the latter are wrong here: jump ratios are bounded
    below by zero, heavily right-skewed, and kurtotic. With ~30 events per
    name the CLT hasn't done its job, so a normal-theory interval would be
    symmetric around the mean when the true uncertainty isn't. Resampling
    the events with replacement lets the data's own shape set the interval.
    """
    v = np.asarray(pd.Series(values).dropna(), dtype=float)
    n = len(v)
    if n == 0:
        return BootstrapResult(float("nan"), float("nan"), float("nan"), 0, n_resamples)
    if n == 1:
        return BootstrapResult(float(v[0]), float(v[0]), float(v[0]), 1, n_resamples)

    rng = np.random.default_rng(seed)
    # Resample whole events, preserving the empirical distribution.
    draws = rng.choice(v, size=(n_resamples, n), replace=True)
    means = draws.mean(axis=1)
    alpha = 1.0 - confidence
    lo, hi = np.quantile(means, [alpha / 2, 1 - alpha / 2])
    return BootstrapResult(float(v.mean()), float(lo), float(hi), n, n_resamples)


def bootstrap_table(
    events: pd.DataFrame,
    column: str = "jump_ratio",
    n_resamples: int = 10_000,
    confidence: float = 0.95,
    seed: int | None = 0,
) -> pd.DataFrame:
    rows: dict[str, dict[str, float]] = {}
    for ticker, group in events.groupby("ticker"):
        res = bootstrap_mean_ci(group[column], n_resamples=n_resamples, confidence=confidence, seed=seed)
        rows[str(ticker)] = {"n": res.n, "mean": res.mean, "ci_low": res.ci_low, "ci_high": res.ci_high}
    pooled = bootstrap_mean_ci(events[column], n_resamples=n_resamples, confidence=confidence, seed=seed)
    rows[POOLED_LABEL] = {
        "n": pooled.n,
        "mean": pooled.mean,
        "ci_low": pooled.ci_low,
        "ci_high": pooled.ci_high,
    }
    out = pd.DataFrame.from_dict(rows, orient="index")
    out.index.name = "ticker"
    return out


def maturity_trend(
    events: pd.DataFrame, column: str = "jump_ratio", x_column: str = "event_index"
) -> TrendResult:
    """OLS of jump ratio on the event's chronological index.

    The hypothesis: as a company matures, its quarterly results become
    more forecastable — more sell-side coverage, more stable business mix,
    less of the story riding on any one print — so the market should be
    surprised by less. A negative slope is evidence for that. R^2 says how
    much of the event-to-event variation the trend explains, and it will
    be small: earnings surprise is mostly idiosyncratic noise, so even a
    real maturation effect shows up as a faint trend under a lot of scatter.
    """
    df = events[[x_column, column]].dropna()
    if len(df) < 3:
        return TrendResult(float("nan"), float("nan"), float("nan"), float("nan"), len(df))
    fit = stats.linregress(df[x_column].to_numpy(dtype=float), df[column].to_numpy(dtype=float))
    return TrendResult(
        slope=float(fit.slope),
        intercept=float(fit.intercept),
        r_squared=float(fit.rvalue**2),
        p_value=float(fit.pvalue),
        n=len(df),
    )


def maturity_trend_table(events: pd.DataFrame, column: str = "jump_ratio") -> pd.DataFrame:
    rows: dict[str, dict[str, float]] = {}
    for ticker, group in events.groupby("ticker"):
        res = maturity_trend(group, column=column)
        rows[str(ticker)] = {
            "n": res.n,
            "slope_per_event": res.slope,
            "intercept": res.intercept,
            "r_squared": res.r_squared,
            "p_value": res.p_value,
        }
    # Pooled regression keeps each ticker's own event_index, so it asks
    # "across these names, do later prints jump less" rather than mixing
    # in the level differences between tickers.
    pooled = maturity_trend(events, column=column)
    rows[POOLED_LABEL] = {
        "n": pooled.n,
        "slope_per_event": pooled.slope,
        "intercept": pooled.intercept,
        "r_squared": pooled.r_squared,
        "p_value": pooled.p_value,
    }
    out = pd.DataFrame.from_dict(rows, orient="index")
    out.index.name = "ticker"
    return out


def excess_variance_summary(events: pd.DataFrame) -> pd.DataFrame:
    """Excess jump variance per event, and what it implies in vol terms.

    `implied_extra_daily_vol` converts the mean excess variance back into
    a move: sqrt(mean excess var) is the size of the standalone jump that
    would produce it, i.e. what a straddle across the print has to cover
    beyond an ordinary session.
    """
    rows: dict[str, dict[str, float]] = {}

    def _summary(group: pd.DataFrame) -> dict[str, float]:
        ex = group["excess_jump_variance"].dropna()
        mean_excess = float(ex.mean())
        return {
            "n": int(len(ex)),
            "mean_excess_var": mean_excess,
            "median_excess_var": float(ex.median()),
            "implied_extra_daily_move": float(np.sqrt(mean_excess)) if mean_excess > 0 else float("nan"),
            "share_events_positive": float((ex > 0).mean()),
        }

    for ticker, group in events.groupby("ticker"):
        rows[str(ticker)] = _summary(group)
    rows[POOLED_LABEL] = _summary(events)
    out = pd.DataFrame.from_dict(rows, orient="index")
    out.index.name = "ticker"
    return out
