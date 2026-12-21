"""Statistics on the measured earnings moves."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy import stats

from . import events as ev
from . import volatility as vol

POOLED_LABEL = "ALL"
# The usual cutoff for "unlikely to be luck" when testing one thing.
SIGNIFICANCE = 0.05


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


def _by_stock(events: pd.DataFrame, summarize, pooled: bool = True) -> pd.DataFrame:
    """Run `summarize` for each stock, plus a row for all of them together."""
    rows = {str(ticker): summarize(group) for ticker, group in events.groupby("ticker")}
    if pooled:
        rows[POOLED_LABEL] = summarize(events)
    out = pd.DataFrame.from_dict(rows, orient="index")
    out.index.name = "ticker"
    return out


def move_stats(events: pd.DataFrame) -> pd.DataFrame:
    """Average and median earnings move in %, with the jump ratio next to them."""
    return _by_stock(events, lambda g: {
        "n": len(g),
        "avg_move": float(g["realized_move"].mean()),
        "median_move": float(g["realized_move"].median()),
        "avg_ratio": float(g["jump_ratio"].mean()),
        "median_ratio": float(g["jump_ratio"].median()),
    })


def distribution_stats(events: pd.DataFrame, column: str = "jump_ratio") -> pd.DataFrame:
    """How spread out the jump ratios are.

    A few huge moves pull the average up, so the median (the middle report)
    and the quartiles are shown too.
    """
    def _stats(group: pd.DataFrame) -> dict[str, float]:
        v = group[column].dropna()
        return {
            "n": int(len(v)),
            "mean": float(v.mean()),
            "median": float(v.median()),
            "p25": float(v.quantile(0.25)),
            "p75": float(v.quantile(0.75)),
            "min": float(v.min()),
            "max": float(v.max()),
        }

    return _by_stock(events, _stats)


def bootstrap_mean_ci(
    values: np.ndarray | pd.Series,
    n_resamples: int = 10_000,
    confidence: float = 0.95,
    seed: int | None = 0,
) -> BootstrapResult:
    """A 95% range for the average, found by resampling.

    Pick reports at random from the real ones (the same report can come up
    twice), take the average, and repeat thousands of times. The middle 95%
    of those averages is the range. This works even though a few huge moves
    make the data lopsided, where the textbook formula would be off.
    """
    v = np.asarray(pd.Series(values).dropna(), dtype=float)
    n = len(v)
    if n == 0:
        return BootstrapResult(float("nan"), float("nan"), float("nan"), 0, n_resamples)
    if n == 1:
        return BootstrapResult(float(v[0]), float(v[0]), float(v[0]), 1, n_resamples)

    rng = np.random.default_rng(seed)
    means = rng.choice(v, size=(n_resamples, n), replace=True).mean(axis=1)
    tail = (1.0 - confidence) / 2
    lo, hi = np.quantile(means, [tail, 1 - tail])
    return BootstrapResult(float(v.mean()), float(lo), float(hi), n, n_resamples)


def bootstrap_table(
    events: pd.DataFrame,
    column: str = "jump_ratio",
    n_resamples: int = 10_000,
    confidence: float = 0.95,
    seed: int | None = 0,
) -> pd.DataFrame:
    def _row(group: pd.DataFrame) -> dict[str, float]:
        res = bootstrap_mean_ci(group[column], n_resamples=n_resamples, confidence=confidence, seed=seed)
        return {"n": res.n, "mean": res.mean, "ci_low": res.ci_low, "ci_high": res.ci_high}

    return _by_stock(events, _row)


def fit_trend(events: pd.DataFrame, column: str = "jump_ratio", x_column: str = "event_index") -> TrendResult:
    """Fit a straight line through one stock's jump ratios, report by report.

    The slope is how much the ratio changes per report. R squared is the
    share of the ups and downs the line explains. The p-value is how often a
    line this steep would show up by luck if nothing was really changing.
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


def trend_cutoff(n_stocks: int) -> float:
    """The p-value a trend has to beat when `n_stocks` stocks are tested.

    Test enough stocks and one will look like it has a trend by luck. Divide
    the usual 0.05 by the number of stocks to make up for that.
    """
    return SIGNIFICANCE / n_stocks


def trend_table(events: pd.DataFrame, column: str = "jump_ratio") -> pd.DataFrame:
    """The fitted line for each stock, and whether it beats the cutoff."""
    cutoff = trend_cutoff(events["ticker"].nunique())

    def _row(group: pd.DataFrame) -> dict[str, float]:
        res = fit_trend(group, column=column)
        return {
            "n": res.n,
            "slope_per_report": res.slope,
            "r_squared": res.r_squared,
            "p_value": res.p_value,
            "holds_up": bool(res.p_value < cutoff),
        }

    return _by_stock(events, _row, pooled=False)


def halves_table(events: pd.DataFrame) -> pd.DataFrame:
    """Each stock's older half of reports against its newer half.

    With an odd number of reports the newer half gets the extra one.
    """
    def _row(group: pd.DataFrame) -> dict[str, float]:
        g = group.sort_values("event_date")
        first, second = g.iloc[: len(g) // 2], g.iloc[len(g) // 2 :]
        return {
            "first_n": len(first),
            "second_n": len(second),
            "first_avg_move": float(first["realized_move"].mean()),
            "second_avg_move": float(second["realized_move"].mean()),
            "first_avg_vol": float(first["baseline_vol"].mean()),
            "second_avg_vol": float(second["baseline_vol"].mean()),
        }

    return _by_stock(events, _row, pooled=False)


def excess_variance_summary(events: pd.DataFrame) -> pd.DataFrame:
    """The extra variance earnings adds, shown as a move.

    `extra_as_move` is the square root of the average extra variance. The
    biggest moves pull it up because variance squares them, so the plain
    average move is next to it. It is not what a straddle has to earn back.
    """
    def _row(group: pd.DataFrame) -> dict[str, float]:
        extra = group["excess_jump_variance"].dropna()
        mean = float(extra.mean())
        return {
            "n": int(len(extra)),
            "avg_extra_variance": mean,
            "extra_as_move": float(np.sqrt(mean)) if mean > 0 else float("nan"),
            "avg_move": float(group["realized_move"].mean()),
            "share_above_normal_day": float((extra > 0).mean()),
        }

    return _by_stock(events, _row)


def baseline_checks(
    data: dict[str, tuple[pd.DataFrame, pd.DataFrame]],
    window: int = vol.BASELINE_WINDOW,
    gaps: tuple[int, ...] = (0, 5),
) -> pd.DataFrame:
    """The same study with other baselines, to see how much the choice matters.

    Tries each gap, with earlier earnings days left out of the baseline and
    with them left in.
    """
    rows = []
    for skip in (True, False):
        for gap in gaps:
            table = ev.build_event_table(data, window=window, buffer=gap, skip_past_reports=skip)
            rows.append({
                "gap_days": gap,
                "past_reports_left_out": skip,
                "reports": len(table),
                "avg_normal_day": float(table["expected_move"].mean()),
                "avg_ratio": float(table["jump_ratio"].mean()),
                "median_ratio": float(table["jump_ratio"].median()),
                "reports_with_past_report_in_window": ev.count_past_report_in_window(
                    data, table, window=window, buffer=gap
                ),
            })
    return pd.DataFrame(rows)
