"""Rewrite the parts of README.md that contain results.

Each of those parts sits between two marker comments and is built from the
saved results, so the README always matches the latest run. The other
commands call this when they finish. It can also be run by itself:

    python -m earnings_implied_move.readme
"""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

from . import analysis, backtest, cards

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_README = ROOT / "README.md"
DEFAULT_OUTPUT_DIR = ROOT / "output"
# A change in the average ratio smaller than this is called small.
_SMALL_RATIO_CHANGE = 0.1

NAMES = {
    "AAPL": "Apple", "AMD": "AMD", "AMZN": "Amazon", "ASML": "ASML", "AVGO": "Broadcom", "GOOGL": "Google",
    "INTC": "Intel", "META": "Meta", "MSFT": "Microsoft", "NVDA": "Nvidia", "ORCL": "Oracle", "TSM": "TSMC",
}


def pct(value: float, sign: bool = False) -> str:
    return f"{value:+.1%}" if sign else f"{value:.1%}"


def times(value: float) -> str:
    return f"{value:.1f}x"


def markdown_table(headers: list[str], rows: list[list[str]]) -> str:
    lines = [headers, ["---"] * len(headers), *rows]
    return "\n".join("| " + " | ".join(str(cell) for cell in line) + " |" for line in lines)


def _name(ticker: str) -> str:
    return NAMES.get(ticker, ticker)


def _join(words: list[str]) -> str:
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"


def _change_words(first: float, second: float) -> str:
    """Plain words for how much something changed."""
    ratio = second / first
    if ratio >= 1.25:
        return "grew a lot"
    if ratio >= 1.05:
        return "grew a little"
    if ratio > 0.95:
        return "stayed about the same"
    return "shrank a little" if ratio > 0.8 else "shrank a lot"


def _trend_verdict(trends: pd.DataFrame) -> str:
    real = [_name(t) for t in trends.index[trends["holds_up"]]]
    if not real:
        return (f"No stock has a trend that holds up after testing {len(trends)} of them, so any change over "
                "time could be luck.")
    return f"After testing {len(trends)} stocks, the trend holds up for {_join(real)}."


def summary(table: pd.DataFrame) -> str:
    row = analysis.move_stats(table).loc[analysis.POOLED_LABEL]
    return (
        f"Across {len(table)} earnings reports from {table['ticker'].nunique()} large AI-related stocks "
        f"({table['event_date'].min():%B %Y} to {table['event_date'].max():%B %Y}), the average move was "
        f"**{pct(row['avg_move'])}** up or down and the median was **{pct(row['median_move'])}**. "
        f"Compared with a normal day for the same stock, the average report was {times(row['avg_ratio'])} as "
        f"big and the median report {times(row['median_ratio'])}. "
        f"{_trend_verdict(analysis.trend_table(table))}"
    )


def calls(found: list[cards.Card]) -> str:
    """The calls section, or nothing until there is a card."""
    if not found:
        return ""
    outcomes = [c.result["outcome"] for c in found if c.result]
    counted = [o for o in outcomes if o in ("right", "wrong")]
    score = ""
    if counted:
        score = f"\n\nRight on {counted.count('right')} of {len(counted)} counted calls."
        if len(counted) < 30:
            score += " That is too few to tell skill from luck."
    return (
        "## Calls\n\nOne row for each call written before a report. Each date links to the full card.\n\n"
        f"{cards.summary_table(found, 'calls/')}{score}"
    )


def moves(table: pd.DataFrame) -> str:
    stats = analysis.move_stats(table)
    ranges = analysis.bootstrap_table(table)
    order = [*stats.drop(analysis.POOLED_LABEL).sort_values("avg_move", ascending=False).index,
             analysis.POOLED_LABEL]
    rows = []
    for ticker in order:
        s, r = stats.loc[ticker], ranges.loc[ticker]
        cells = [ticker.replace(analysis.POOLED_LABEL, "all"), str(int(s["n"])), pct(s["avg_move"]),
                 pct(s["median_move"]), times(s["avg_ratio"]), f"{r['ci_low']:.1f} to {r['ci_high']:.1f}",
                 times(s["median_ratio"])]
        rows.append([f"**{c}**" for c in cells] if ticker == analysis.POOLED_LABEL else cells)
    return markdown_table(
        ["stock", "reports", "average move", "median move", "average jump ratio", "95% range",
         "median jump ratio"], rows)


def spread(table: pd.DataFrame) -> str:
    pooled = analysis.excess_variance_summary(table).loc[analysis.POOLED_LABEL]
    biggest = table.loc[table["jump_ratio"].idxmax()]
    return (
        f"{pooled['share_above_normal_day']:.0%} of the reports moved the stock more than 1 sigma. The "
        "average is above the median because a few moves are huge. The most extreme one compared "
        "with a normal day was "
        f"{_name(biggest['ticker'])} on {biggest['close_after_date']:%B} {biggest['close_after_date'].day}, "
        f"{biggest['close_after_date']:%Y}: {pct(biggest['signed_move'], sign=True)}, or "
        f"{times(biggest['jump_ratio'])} a normal day.\n\n"
        "Variance is volatility squared. Subtracting a normal day's variance from the earnings day's gives "
        "the extra variance earnings adds. Averaged over all reports and turned back into a move, it is "
        f"**{pct(pooled['extra_as_move'])}**. The plain average move is **{pct(pooled['avg_move'])}**. The "
        "first number is higher because squaring gives the biggest moves more weight, so it is not what a "
        "straddle has to earn back."
    )


def differences(table: pd.DataFrame) -> str:
    stats = analysis.move_stats(table).drop(analysis.POOLED_LABEL).sort_values("avg_move")
    low, high = stats.iloc[0], stats.iloc[-1]
    halves = analysis.halves_table(table)
    grew = halves["second_avg_move"] > halves["first_avg_move"]
    jump = (halves["second_avg_move"] - halves["first_avg_move"]).idxmax()
    rows = [
        [t, f"{pct(h['first_avg_move'])} → {pct(h['second_avg_move'])}",
         f"{h['first_avg_vol']:.0%} → {h['second_avg_vol']:.0%}"]
        for t, h in halves.iterrows()
    ]
    return (
        f"One number for \"the earnings move\" doesn't fit every stock. {_name(high.name)} moved "
        f"{pct(high['avg_move'])} on average and {_name(low.name)} only {pct(low['avg_move'])}.\n\n"
        "This table splits each stock's reports into an older and a newer half. Normal volatility is how "
        "much the stock moves around on ordinary days, as a yearly number.\n\n"
        + markdown_table(["stock", "average earnings move, older → newer half",
                          "average normal volatility, older → newer half"], rows)
        + f"\n\nThe average move was bigger in the newer half for {int(grew.sum())} of {len(halves)} stocks. "
        f"The biggest increase was {_name(jump)}, from {pct(halves.loc[jump, 'first_avg_move'])} to "
        f"{pct(halves.loc[jump, 'second_avg_move'])}. These stocks often move together, so this is not "
        f"{len(halves)} separate pieces of evidence."
    )


def microsoft(table: pd.DataFrame) -> str:
    """The Microsoft paragraph. Empty if Microsoft isn't in the data."""
    halves, trends = analysis.halves_table(table), analysis.trend_table(table)
    if "MSFT" not in halves.index:
        return ""
    h, t = halves.loc["MSFT"], trends.loc["MSFT"]
    cutoff = analysis.trend_cutoff(len(trends))
    first_vol, second_vol = h["first_avg_vol"], h["second_avg_vol"]
    vol_words = _change_words(first_vol, second_vol)
    if t["p_value"] == trends["p_value"].min():
        opening = "Microsoft has the clearest trend of the group. "
    else:
        opening = ""
    if t["holds_up"]:
        verdict = f"That beats the cutoff of {cutoff:.4f}, so luck alone is an unlikely explanation."
    else:
        verdict = (f"With {len(trends)} stocks tested, the cutoff is {cutoff:.4f}, so **this trend could be "
                   "luck**.")
    return (
        f"{opening}Its earnings moves {_change_words(h['first_avg_move'], h['second_avg_move'])}, from an "
        f"average of {pct(h['first_avg_move'])} in the older half to {pct(h['second_avg_move'])} in the "
        f"newer half, while its normal volatility {vol_words} ({first_vol:.0%} to {second_vol:.0%}). "
        f"The p-value of its trend is {t['p_value']:.3f}. {verdict}"
    )


def trend(table: pd.DataFrame) -> str:
    trends = analysis.trend_table(table).sort_values("p_value")
    rows = [
        [ticker, f"{t['slope_per_report']:+.3f}", f"{t['r_squared']:.2f}", f"{t['p_value']:.3f}",
         "yes" if t["holds_up"] else "no"]
        for ticker, t in trends.iterrows()
    ]
    return (
        f"{_trend_verdict(trends)}\n\n"
        + markdown_table(["stock", "change in ratio per report", "R²", "p-value", "holds up?"], rows)
    )


def backtest_results(output_dir: Path) -> str:
    """The backtest section, or nothing until there are results."""
    path = output_dir / backtest.SUMMARY_NAME
    if not path.exists():
        return ""
    data = pd.read_csv(path, float_precision="round_trip").set_index(["ticker", "strategy"])
    pooled = data.loc[analysis.POOLED_LABEL]
    first = pooled.iloc[0]
    rows = []
    for key, label in backtest.STRATEGIES.items():
        r = pooled.loc[key]
        spread = f"{pct(r['avg_pnl_low'], sign=True)} to {pct(r['avg_pnl_high'], sign=True)}"
        rows.append([label, f"{r['hit_rate']:.0%}", pct(r["avg_pnl"], sign=True), spread,
                     pct(r["worst_loss"], sign=True)])

    def cell(ticker: str, key: str) -> str:
        r = data.loc[(ticker, key)]
        return f"{pct(r['avg_pnl'], sign=True)} / {r['hit_rate']:.0%} / {pct(r['worst_loss'], sign=True)}"

    stocks = [t for t in dict.fromkeys(data.index.get_level_values(0)) if t != analysis.POOLED_LABEL]
    by_stock = [
        [t, f"{int(data.loc[(t, 'always_buy'), 'moved_more'])} of "
            f"{int(data.loc[(t, 'always_buy'), 'reports'])}", *(cell(t, k) for k in backtest.STRATEGIES)]
        for t in stocks
    ]
    clear = [label for key, label in backtest.STRATEGIES.items()
             if pooled.loc[key, "avg_pnl_low"] > 0 or pooled.loc[key, "avg_pnl_high"] < 0]
    if clear:
        verdict = (f"The range stays on one side of zero for: {'; '.join(clear).lower()}. Many of these "
                   "reports come in the same weeks, so even that is weaker evidence than it looks.")
    else:
        verdict = "Every range includes zero, so all of these results could be luck."
    return (
        "## Would a simple rule have made money?\n\n"
        "The rule: buy the straddle if the stock's history points to a bigger move than options are pricing, "
        "otherwise sell it. A straddle is a call plus a put at the same strike, so the buyer wins if the "
        "stock moves far enough either way. The rule is tested twice, with the expected move based on the "
        "median past ratio and on the average one. It only ever uses reports from before the one being "
        "tested.\n\n"
        f"The stock moved more than options priced on {int(first['moved_more'])} of {int(first['reports'])} "
        "reports. Profit and loss are a % of the stock price and leave out trading costs and any value left "
        "in the options after the report.\n\n"
        + markdown_table(["strategy", "hit rate", "average profit", "95% range", "worst loss"], rows)
        + f"\n\n{verdict}\n\nBy stock, each cell is average profit / hit rate / worst loss. With so few "
        "reports per stock, treat these as a description and not as proof.\n\n"
        + markdown_table(["stock", "beat the implied move", *backtest.STRATEGIES.values()], by_stock)
    )


def baseline(output_dir: Path) -> str:
    """What the baseline choices do to the results."""
    checks = pd.read_csv(output_dir / "baseline_checks.csv", float_precision="round_trip")
    clean = checks[checks["past_reports_left_out"]].set_index("gap_days")
    plain = checks[~checks["past_reports_left_out"]].set_index("gap_days").loc[5]
    none, five = clean.loc[0], clean.loc[5]
    rows = [
        [f"{gap} days", int(r["reports"]), f"{r['avg_ratio']:.2f}", f"{r['median_ratio']:.2f}"]
        for gap, r in clean.iterrows()
    ]
    if abs(five["avg_ratio"] - none["avg_ratio"]) < _SMALL_RATIO_CHANGE:
        verdict = ("The difference is tiny, so in this data the gap barely matters. It is there as a "
                   "precaution, not because the results depend on it.")
    else:
        verdict = "The gap changes the average ratio noticeably, so the results depend on this choice."
    return (
        f"Without that rule, {int(plain['reports_with_past_report_in_window'])} of {int(plain['reports'])} "
        "reports would have an earlier earnings day in their baseline. The average jump ratio would be "
        f"{plain['avg_ratio']:.2f} instead of {five['avg_ratio']:.2f}, and the median "
        f"{plain['median_ratio']:.2f} instead of {five['median_ratio']:.2f}.\n\n"
        "**Why a 5-day gap?** In the days right before a report, traders are placing bets and news about "
        "similar companies comes out, so those days may not be normal. Here is the study with and without "
        "the gap:\n\n"
        + markdown_table(["gap", "reports", "average jump ratio", "median jump ratio"], rows)
        + f"\n\n{verdict}"
    )


def sessions(table: pd.DataFrame) -> str:
    counts = table["session"].value_counts()
    return (f"In this data, {int(counts.get('AMC', 0))} reports came out after the close and "
            f"{int(counts.get('BMO', 0))} before the open.")


def build_blocks(output_dir: Path, calls_dir: Path) -> dict[str, str]:
    table = pd.read_csv(
        output_dir / "earnings_events.csv", float_precision="round_trip",
        parse_dates=["event_date", "close_before_date", "close_after_date"],
    )
    return {
        "summary": summary(table),
        "calls": calls(cards.read_all(calls_dir)),
        "moves": moves(table),
        "spread": spread(table),
        "differences": differences(table),
        "microsoft": microsoft(table),
        "trend": trend(table),
        "backtest": backtest_results(output_dir),
        "baseline": baseline(output_dir),
        "sessions": sessions(table),
    }


def fill(text: str, blocks: dict[str, str]) -> str:
    """Put each block between its markers and leave everything else alone."""
    for name, body in blocks.items():
        start, end = f"<!-- auto:{name} -->", f"<!-- /auto:{name} -->"
        pattern = re.compile(f"{re.escape(start)}.*?{re.escape(end)}", re.DOTALL)
        if len(pattern.findall(text)) != 1:
            raise ValueError(f"README.md needs exactly one pair of {start} markers")
        inside = f"\n{body}\n" if body else "\n"
        text = pattern.sub(lambda _, new=f"{start}{inside}{end}": new, text)
    return text


def update(
    readme: Path = DEFAULT_README,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    calls_dir: Path = cards.DEFAULT_CALLS_DIR,
) -> None:
    text = readme.read_text(encoding="utf-8")
    readme.write_text(fill(text, build_blocks(output_dir, calls_dir)), encoding="utf-8")
    print(f"Updated {readme.name}")


if __name__ == "__main__":
    update()
