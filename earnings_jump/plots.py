"""Charts for the earnings-jump study.

Static PNGs, so there is no hover layer: every number a reader needs is
either on an axis or direct-labeled. Colors are the two leading slots of
the validated reference categorical palette (blue = data, orange = fitted
trend); with at most one data series per panel, identity never rests on
color alone.
"""
from __future__ import annotations

from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from . import analysis  # noqa: E402

SURFACE = "#fcfcfb"
TEXT_PRIMARY = "#0b0b0b"
TEXT_SECONDARY = "#52514e"
TEXT_MUTED = "#8a8983"
SERIES_DATA = "#2a78d6"
SERIES_TREND = "#eb6834"
GRID = "#e3e2de"


def _style_axes(ax: plt.Axes) -> None:
    """Recessive grid and axes; the marks should carry the ink."""
    ax.set_facecolor(SURFACE)
    ax.grid(True, color=GRID, linewidth=0.6, zorder=0)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
        ax.spines[side].set_linewidth(0.8)
    ax.tick_params(colors=TEXT_SECONDARY, labelsize=9, length=0)


def plot_jump_ratio_histogram(
    events: pd.DataFrame,
    out_path: Path,
    column: str = "jump_ratio",
    bin_width: float = 0.5,
) -> Path:
    """Pooled distribution of jump ratios, with the key landmarks labeled.

    The reference line at 1.0 is the honest baseline: it's where a print
    moved the stock exactly as much as an average day. Almost the entire
    mass sitting to its right is the finding.
    """
    values = events[column].dropna().to_numpy(dtype=float)
    if values.size == 0:
        raise ValueError("no jump ratios to plot")

    upper = float(np.ceil(values.max() / bin_width) * bin_width)
    bins = np.arange(0.0, upper + bin_width, bin_width)

    fig, ax = plt.subplots(figsize=(10, 5.6), dpi=160)
    fig.patch.set_facecolor(SURFACE)
    _style_axes(ax)

    # 2px surface gap between adjacent bars keeps the bins legible.
    ax.hist(values, bins=bins, color=SERIES_DATA, edgecolor=SURFACE, linewidth=1.6, zorder=2)

    mean = float(values.mean())
    median = float(np.median(values))
    top = ax.get_ylim()[1]

    for x, color, style in (
        (1.0, TEXT_MUTED, "-"),
        (median, TEXT_SECONDARY, "--"),
        (mean, SERIES_TREND, "-"),
    ):
        ax.axvline(x, color=color, linewidth=1.6, linestyle=style, zorder=3)

    # Direct labels, staggered so the mean/median annotations never collide.
    ax.annotate("1.0x  a normal day", xy=(1.0, top * 0.97), xytext=(6, 0),
                textcoords="offset points", color=TEXT_MUTED, fontsize=9, va="top")
    ax.annotate(f"median {median:.2f}x", xy=(median, top * 0.86), xytext=(6, 0),
                textcoords="offset points", color=TEXT_SECONDARY, fontsize=9, va="top")
    ax.annotate(f"mean {mean:.2f}x", xy=(mean, top * 0.75), xytext=(6, 0),
                textcoords="offset points", color=SERIES_TREND, fontsize=9, va="top")

    ax.set_title(
        "Earnings-day moves are multiples of a normal day",
        color=TEXT_PRIMARY, fontsize=14, fontweight="600", loc="left", pad=34,
    )
    ax.text(
        0.0, 1.015,
        f"Jump ratio = realized earnings move / expected 1-day move  ·  {len(values)} events, "
        f"{events['ticker'].nunique()} tickers",
        transform=ax.transAxes, color=TEXT_SECONDARY, fontsize=9.5, va="bottom",
    )
    ax.set_xlabel("Jump ratio (x normal-day sigma)", color=TEXT_SECONDARY, fontsize=10)
    ax.set_ylabel("Earnings events", color=TEXT_SECONDARY, fontsize=10)
    ax.set_xlim(0, upper)

    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, facecolor=SURFACE, bbox_inches="tight")
    plt.close(fig)
    return out_path


def plot_ratio_over_time(
    events: pd.DataFrame,
    out_path: Path,
    column: str = "jump_ratio",
) -> Path:
    """Small multiples: one panel per ticker, jump ratio against event date.

    Faceted rather than six series on shared axes — with this much
    event-to-event scatter, overplotted series are unreadable, and six
    categorical hues can't clear the all-pairs colorblind gate anyway.
    Panels share a y-axis so the levels are comparable by position, and
    each carries its own fitted trend so the maturity question is visible
    per name rather than only in the regression table.
    """
    tickers = sorted(events["ticker"].unique())
    if not tickers:
        raise ValueError("no events to plot")

    ncols = min(3, len(tickers))
    nrows = int(np.ceil(len(tickers) / ncols))
    fig, axes = plt.subplots(
        nrows, ncols, figsize=(4.6 * ncols, 3.5 * nrows), dpi=160, sharey=True, squeeze=False
    )
    fig.patch.set_facecolor(SURFACE)

    y_max = float(events[column].max()) * 1.08

    for ax, ticker in zip(axes.flat, tickers, strict=False):
        group = events[events["ticker"] == ticker].sort_values("event_date")
        _style_axes(ax)

        x = group["event_date"]
        y = group[column]
        # 2px surface ring on the dots so overlapping events stay countable.
        ax.scatter(x, y, s=42, color=SERIES_DATA, edgecolor=SURFACE, linewidth=1.2, zorder=3)
        ax.axhline(1.0, color=TEXT_MUTED, linewidth=1.0, linestyle="-", zorder=2)

        trend = analysis.maturity_trend(group, column=column)
        if np.isfinite(trend.slope):
            fitted = trend.intercept + trend.slope * group["event_index"].to_numpy(dtype=float)
            ax.plot(x, fitted, color=SERIES_TREND, linewidth=2.0, zorder=4)
            ax.set_title(
                f"{ticker}    {trend.slope:+.3f}/event · R² {trend.r_squared:.2f}",
                color=TEXT_PRIMARY, fontsize=11, fontweight="600", loc="left", pad=8,
            )
        else:
            ax.set_title(ticker, color=TEXT_PRIMARY, fontsize=11, fontweight="600", loc="left", pad=8)

        ax.set_ylim(0, y_max)
        for label in ax.get_xticklabels():
            label.set_rotation(0)
            label.set_fontsize(8.5)

    for ax in axes.flat[len(tickers):]:
        ax.set_visible(False)

    fig.tight_layout(rect=(0, 0, 1, 0.93), h_pad=3.0)
    fig.text(
        0.006, 0.985, "Does the jump shrink as a name matures?",
        color=TEXT_PRIMARY, fontsize=14, fontweight="600", ha="left", va="top",
    )
    fig.text(
        0.006, 0.949,
        "Jump ratio per earnings event, with fitted trend (orange) and the normal-day line at 1.0x",
        color=TEXT_SECONDARY, fontsize=9.5, ha="left", va="top",
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, facecolor=SURFACE, bbox_inches="tight")
    plt.close(fig)
    return out_path
