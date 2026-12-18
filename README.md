# Earnings jump vs. normal-day volatility

[![tests](https://github.com/kanishkraghuvanshi1-rgb/earnings-jump/actions/workflows/tests.yml/badge.svg)](https://github.com/kanishkraghuvanshi1-rgb/earnings-jump/actions/workflows/tests.yml)
[![python](https://img.shields.io/badge/python-3.11%2B-blue)](https://www.python.org)
[![license](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![ruff](https://img.shields.io/badge/lint-ruff-261230)](https://github.com/astral-sh/ruff)

Before a company reports, the options market is already quoting a price on how
far the stock is going to move. This project forms a view on whether that price
looks too cheap, too expensive, or about right — written down before the print,
then checked against what actually happened.

The evidence behind each view is a study of 186 earnings reports from six
mega-cap tech names between 2019 and 2026, measuring how far each one really
moved compared to an ordinary trading day. That study is finished and is below.
The pieces that turn it into a view are being built.

## Why this matters for trading

An option priced into an earnings date is a bet about how far the stock will
travel. Someone is selling that move and someone is buying it, and one of them
is wrong. Working out which side looks mispriced takes two things: what the
market is charging going in, and what the stock has actually tended to do.

The second half is what this measures, and the gap is larger than most people
assume. A stock normally drifts around in small steps, and you can describe that
with one number: its normal daily move. An earnings print does not work that
way. The company puts out news that has nothing to do with yesterday's trading,
and the stock re-prices in one jump. The typical print in this sample moved the
stock **2.3 times** a normal day. The average was **2.7 times**, and the biggest
was 14 times.

Three things fall out of that and feed into the view:

- **A normal-day volatility number underprices the earnings day.** Anything that
  quotes risk off trailing volatility — a position limit, a stop, a margin
  estimate, a quick options screen — is reading the wrong number on the one day
  of the quarter that moves the most.
- **The gap is not shrinking.** The obvious intuition is that a company becomes
  more predictable as it matures and gets more analyst coverage, so its earnings
  surprises should get smaller. That is not what happened here. Four of these six
  names moved in the opposite direction.
- **How much it matters depends a lot on the name.** META averaged 3.8 times a
  normal day and AAPL only 1.9. One blanket assumption about "the earnings move"
  across a book would be wrong at both ends.

## What this is becoming

Three pieces sit on top of the study. **None of them are built yet** — the
study below is what currently runs.

- **Next-earnings preview.** For a name about to report: what its own history
  says the move should be, set against what the options market is charging for
  it.
- **Calls log.** Where I write the view down before the print — cheap, expensive
  or fair, and the reasoning. Recorded in advance so it cannot be quietly
  adjusted afterwards.
- **Score.** Checks each past call against what the stock actually did, so the
  log turns into a record with a hit rate instead of a pile of opinions.

Writing the call before and scoring it after is the whole point. It is the only
version of this that cannot flatter itself, and a view nobody wrote down in
advance is not really a view.

## The evidence base — 186 events, 6 tickers, 2019-01 to 2026-08

| ticker | n | mean | median | p25 | p75 | max |
|---|---|---|---|---|---|---|
| AAPL | 31 | 1.94 | 1.49 | 0.72 | 2.88 | 6.62 |
| AMZN | 31 | 3.08 | 2.39 | 1.47 | 4.78 | 8.61 |
| GOOGL | 31 | 2.88 | 2.76 | 1.48 | 4.04 | 6.47 |
| META | 31 | 3.81 | 2.94 | 1.99 | 4.43 | 14.11 |
| MSFT | 31 | 2.56 | 2.32 | 1.43 | 3.52 | 7.94 |
| NVDA | 31 | 2.01 | 1.15 | 0.47 | 2.83 | 9.22 |
| **pooled** | **186** | **2.71** | **2.29** | **1.09** | **3.70** | **14.11** |

![Distribution of jump ratios across 186 earnings events](output/jump_ratio_histogram.png)

The mean sits well above the median because the distribution is skewed hard to
the right. META's print on 2024-02-02 was a 14-sigma day against its own
pre-event baseline, and one event like that pulls the mean up on its own. That
skew is also why I put a bootstrap confidence interval on the mean instead of a
normal one: earnings returns are fat-tailed, so assuming normality would make
the interval look tighter than it really is. Resampling 10,000 times gives a 95%
interval of **2.39 to 3.04** for the pooled mean, and per ticker the intervals
run from 1.39–2.53 for AAPL up to 2.82–4.95 for META.

78% of events had positive excess jump variance, and the pooled average of
0.0047 works out to a standalone jump of about 6.9%. That is roughly what a
straddle held across the print has to cover beyond an ordinary session.

## Microsoft's earnings moves got bigger, not smaller

Microsoft is the clearest story in the sample, and it runs against the intuition
that a maturing company should get more predictable.

Across its first eight prints in this window, Microsoft moved an average of
**2.6%** on earnings day. Across its last eight, it moved **7.0%**. Meanwhile
its ordinary trading actually got slightly calmer, with a normal day going from
about 2.0% to 1.6%. So the gap widened from both directions at once: the
earnings reaction nearly tripled while the quiet days got quieter.

What changed is not the volatility, it is what the print is about. Microsoft
used to report a fairly predictable software business. Now its quarter is read
as a referendum on AI capex and Azure growth, and the market does not know the
answer in advance. That is the kind of thing that makes earnings day matter more
over time, not less.

The regression picks this up as the only statistically significant trend in the
whole sample:

| ticker | slope/event | R² | p |
|---|---|---|---|
| AAPL | −0.024 | 0.02 | 0.48 |
| AMZN | +0.062 | 0.06 | 0.18 |
| GOOGL | −0.015 | 0.01 | 0.69 |
| META | +0.043 | 0.02 | 0.50 |
| MSFT | **+0.115** | **0.30** | **0.001** |
| NVDA | +0.022 | 0.01 | 0.62 |

![Jump ratio per earnings event by ticker, with fitted trend lines](output/jump_ratio_over_time.png)

Four of the six slopes are positive, and the two negative ones are small enough
that I cannot tell them apart from zero. Everywhere other than Microsoft the R²
is close to zero, which I read as earnings surprise being mostly idiosyncratic.
Even if a real maturation effect existed, it would show up as a faint trend
buried under a lot of scatter, and this sample is not big enough to pull it out.

One caveat about the sample, which I think is the real limit here: these are six
mega-cap tech names over a window that contains both COVID and the AI
re-rating. So this is a study of these six names, not evidence about maturation
in general. A real test would need names from across the whole size and age
range, picked in a way that does not quietly select for the ones that survived.
I would like to run it on a broader universe to see whether the effect shows up
once the sample is not all mega-cap tech.

## Method

For each earnings event:

1. **Baseline volatility** — the annualized standard deviation (ddof=1) of daily
   log returns over the 60 trading days ending 5 trading days *before* the print.
2. **Expected 1-day move** = `baseline_vol / sqrt(252)`, which is a one-sigma
   session.
3. **Realized earnings move** = `abs(close_after / close_before - 1)`.
4. **Jump ratio** = realized / expected. A ratio of 4 means the stock moved four
   times as much as it usually moves in a day.
5. **Excess jump variance** = `realized^2 - expected^2`, which is the variance
   the jump adds on top of an ordinary session.

### Why the baseline window stops 5 days before the print

This is the one choice that decides whether the whole measurement means
anything, because the days right before a print are not normal trading days:

- **Positioning.** Traders put on earnings bets in the last few sessions, and
  that order flow moves the stock for reasons that have nothing to do with its
  normal volatility.
- **Anticipation and leakage.** Peer earnings, supplier data, channel checks,
  pre-announcements, and analyst revisions all cluster into the week before the
  report, so the stock starts drifting toward whatever outcome the market is
  expecting.
- **Dealer hedging.** Dealers hedging the options people bought for the print
  mechanically add to how much the stock moves, or damp it.

All three push realized volatility in the same direction, which is up. If I left
those sessions in the baseline, the "normal day" I am dividing by would already
have part of the earnings risk inside it, and the jump ratio would come out too
low. I think this matters a lot, because the error runs backwards from what you
would expect. You would conclude that earnings move stocks *less* than they
really do, and the reason would be that you let earnings anticipation leak into
your definition of a quiet day.

That is the whole reason for the 5-day buffer.
`tests/test_volatility.py::test_buffer_actually_changes_the_estimate` checks
that it does what it is supposed to: I plant a volatility spike in the days
right before an event, and the unbuffered baseline roughly quadruples while the
buffered one still only sees the quiet stretch.

### Which two closes bracket the print

Yahoo gives the announcement time in exchange-local time. I treat a report at or
after 12:00 as after the close (AMC) and anything earlier as before the open
(BMO). This matters because it decides which session actually absorbs the news.
An AMC print on Tuesday gets measured from Tuesday's close to Wednesday's close,
but a BMO print on Tuesday gets measured from Monday's close to Tuesday's close.
If I had these backwards, half the sample would be shifted over by a day and the
jump would mostly wash out. All six of the default names report AMC, so the BMO
path is covered by synthetic tests instead.

Events get skipped when there is not enough clean history before them to build a
baseline, which is the first quarter or so of the sample, or when the reaction
session has not happened yet, which is any print that is scheduled but has not
been reported.

## Technical details

### Install and run

```bash
python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
```

```bash
python -m earnings_jump.main
```

The first run downloads from Yahoo and caches everything to `cache_data/*.csv`,
so every run after that reads the cache and is instant. Use `--refresh` if you
want to pull fresh data.

```bash
python -m earnings_jump.main --tickers MSFT NVDA --years 8 --window 60 --buffer 5
```

Everything lands in `output/`: `earnings_events.csv`, which has one row per
event, plus the two charts.

### Tests

```bash
python -m pytest
```

47 tests, all offline. The volatility math is checked against hand-computed
values, and the session-bracketing edge cases (BMO vs AMC, events too close to
the start of the price history, prints that have not reported yet) run against
synthetic price series.

### Layout

| path | what it does |
|---|---|
| `earnings_jump/data.py` | pulls from yfinance and caches to CSV |
| `earnings_jump/volatility.py` | the volatility math, written as pure functions |
| `earnings_jump/events.py` | maps each print onto the sessions that bracket it, builds the event table |
| `earnings_jump/analysis.py` | distribution stats, bootstrap CIs, maturity regression |
| `earnings_jump/plots.py` | the histogram and the ratio-over-time facets |
| `earnings_jump/main.py` | CLI |
| `tests/` | hand-checked volatility math, plus the session-bracketing edge cases |
| `output/` | the event table and the two charts, committed so the results are readable without running anything |
| `cache_data/` | cached Yahoo pulls, gitignored because the first run rebuilds them |
