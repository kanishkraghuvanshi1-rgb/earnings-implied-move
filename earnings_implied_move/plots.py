"""The charts. They are saved as images, so every key number is labeled."""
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

# For a normal distribution, the average absolute move is sqrt(2/pi), or
# about 0.8, of one standard deviation. Only used as a line on the chart.
AVERAGE_NORMAL_DAY = float(np.sqrt(2 / np.pi))


def _style_axes(ax: plt.Axes, grid_axis: str = "both") -> None:
    ax.set_facecolor(SURFACE)
    ax.grid(True, axis=grid_axis, color=GRID, linewidth=0.6, zorder=0)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
        ax.spines[side].set_linewidth(0.8)
    ax.tick_params(colors=TEXT_SECONDARY, labelsize=9, length=0)


def _titles(ax: plt.Axes, title: str, subtitle: str) -> None:
    ax.set_title(title, color=TEXT_PRIMARY, fontsize=14, fontweight="bold", loc="left", pad=30)
    ax.text(0.0, 1.015, subtitle, transform=ax.transAxes, color=TEXT_SECONDARY, fontsize=9.5, va="bottom")


def _save(fig: plt.Figure, out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, facecolor=SURFACE, bbox_inches="tight")
    plt.close(fig)
    return out_path


def plot_jump_ratio_histogram(events: pd.DataFrame, out_path: Path, bin_width: float = 0.5) -> Path:
    """How many reports landed at each jump ratio, for all stocks together."""
    values = events["jump_ratio"].dropna().to_numpy(dtype=float)
    if values.size == 0:
        raise ValueError("no jump ratios to plot")

    upper = float(np.ceil(values.max() / bin_width) * bin_width)
    fig, ax = plt.subplots(figsize=(10, 5.6), dpi=160)
    fig.patch.set_facecolor(SURFACE)
    _style_axes(ax, grid_axis="y")
    ax.hist(values, bins=np.arange(0.0, upper + bin_width, bin_width), color=SERIES_DATA,
            edgecolor=SURFACE, linewidth=1.6, zorder=2)

    # Room above the bars for the labels, one line each so they can't overlap.
    tallest = ax.get_ylim()[1]
    ax.set_ylim(0, tallest * 1.42)
    mean, median = float(values.mean()), float(np.median(values))
    lines = [
        (AVERAGE_NORMAL_DAY, f"average normal day ({AVERAGE_NORMAL_DAY:.1f})", TEXT_MUTED, ":"),
        (1.0, "1 sigma (1.0)", TEXT_PRIMARY, "-"),
        (median, f"median report ({median:.2f})", TEXT_SECONDARY, "--"),
        (mean, f"average report ({mean:.2f})", SERIES_TREND, "-"),
    ]
    for i, (x, label, color, style) in enumerate(lines):
        height = tallest * (1.36 - 0.09 * i)
        ax.plot([x, x], [0, height], color=color, linewidth=1.6, linestyle=style, zorder=3)
        ax.annotate(label, xy=(x, height), xytext=(6, 0), textcoords="offset points",
                    color=TEXT_SECONDARY, fontsize=9, va="center",
                    bbox={"facecolor": SURFACE, "edgecolor": "none", "pad": 1.0}, zorder=4)

    _titles(ax, "Most earnings moves are bigger than a normal day",
            f"Jump ratio = earnings move / 1 sigma normal-day move. {len(values)} reports, "
            f"{events['ticker'].nunique()} stocks.")
    ax.set_xlabel("Jump ratio", color=TEXT_SECONDARY, fontsize=10)
    ax.set_ylabel("Number of reports", color=TEXT_SECONDARY, fontsize=10)
    ax.set_xlim(0, upper)
    return _save(fig, out_path)


def plot_ratio_over_time(events: pd.DataFrame, out_path: Path) -> Path:
    """One small chart per stock: each report's jump ratio and the fitted line."""
    tickers = sorted(events["ticker"].unique())
    if not tickers:
        raise ValueError("no events to plot")

    ncols = min(4, len(tickers))
    nrows = int(np.ceil(len(tickers) / ncols))
    fig, axes = plt.subplots(nrows, ncols, figsize=(3.6 * ncols, 2.9 * nrows + 0.8), dpi=150,
                             sharex=True, sharey=True, squeeze=False)
    fig.patch.set_facecolor(SURFACE)

    for ax, ticker in zip(axes.flat, tickers, strict=False):
        group = events[events["ticker"] == ticker].sort_values("event_date")
        _style_axes(ax)
        ax.scatter(group["event_date"], group["jump_ratio"], s=34, color=SERIES_DATA, edgecolor=SURFACE,
                   linewidth=1.0, zorder=3)
        ax.axhline(1.0, color=TEXT_MUTED, linewidth=1.0, zorder=2)

        trend = analysis.fit_trend(group)
        title = ticker
        if np.isfinite(trend.slope):
            fitted = trend.intercept + trend.slope * group["event_index"].to_numpy(dtype=float)
            ax.plot(group["event_date"], fitted, color=SERIES_TREND, linewidth=2.0, zorder=4)
            title = f"{ticker}   p = {trend.p_value:.3f}"
        ax.set_title(title, color=TEXT_PRIMARY, fontsize=10.5, fontweight="bold", loc="left", pad=6)
        ax.set_ylim(0, float(events["jump_ratio"].max()) * 1.08)
        ax.xaxis.set_major_locator(matplotlib.dates.YearLocator(2))
        ax.xaxis.set_major_formatter(matplotlib.dates.DateFormatter("%Y"))

    for ax in axes.flat[len(tickers):]:
        ax.set_visible(False)

    fig.tight_layout(rect=(0, 0, 1, 0.92), h_pad=2.0)
    fig.text(0.008, 0.985, "Earnings moves over time, compared with a normal day",
             color=TEXT_PRIMARY, fontsize=14, fontweight="bold", ha="left", va="top")
    fig.text(0.008, 0.948,
             "Each dot is one report's jump ratio. Orange is the fitted trend, gray is 1 sigma. "
             f"With {len(tickers)} stocks tested, a trend needs p below "
             f"{analysis.trend_cutoff(len(tickers)):.4f}.",
             color=TEXT_SECONDARY, fontsize=9.5, ha="left", va="top")
    return _save(fig, out_path)


def plot_average_move(events: pd.DataFrame, out_path: Path) -> Path:
    """Average earnings move for each stock, biggest first."""
    means = events.groupby("ticker")["realized_move"].mean().sort_values() * 100
    fig, ax = plt.subplots(figsize=(8.5, 0.38 * len(means) + 1.6), dpi=160)
    fig.patch.set_facecolor(SURFACE)
    _style_axes(ax, grid_axis="x")
    ax.barh(means.index, means, height=0.62, color=SERIES_DATA, zorder=2)
    for ticker, value in means.items():
        ax.annotate(f"{value:.1f}%", xy=(value, ticker), xytext=(5, 0), textcoords="offset points",
                    color=TEXT_SECONDARY, fontsize=9, va="center")
    ax.set_xlim(0, means.max() * 1.12)
    ax.set_xlabel("Average move over an earnings report, up or down (%)", color=TEXT_SECONDARY, fontsize=10)
    first, last = events["event_date"].min(), events["event_date"].max()
    _titles(ax, "Average earnings move by stock", f"{len(events)} reports, {first:%b %Y} to {last:%b %Y}.")
    return _save(fig, out_path)
