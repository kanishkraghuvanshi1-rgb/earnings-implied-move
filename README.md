# Earnings jump vs. normal-day volatility

[![tests](https://github.com/kanishkraghuvanshi1-rgb/earnings-jump/actions/workflows/tests.yml/badge.svg)](https://github.com/kanishkraghuvanshi1-rgb/earnings-jump/actions/workflows/tests.yml)
[![python](https://img.shields.io/badge/python-3.11%2B-blue)](https://www.python.org)
[![license](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![ruff](https://img.shields.io/badge/lint-ruff-261230)](https://github.com/astral-sh/ruff)

This project measures how far a stock moves on its earnings day compared to how
far it normally moves in a day.

The idea behind it is that most of the time a stock's price wanders around in
small random steps, so a daily move scales with `sigma * sqrt(dt)`. An earnings
print does not work like that. The company puts out news that has nothing to do
with yesterday's trading, and the stock re-prices in one jump. So if you
estimate volatility from ordinary trading days and use it to predict the
earnings day, you are going to be too low. This measures how much too low.

## Install and run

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

```bash
python -m pytest
```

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

## Results — 186 events, 6 tickers, 2019-01 to 2026-08

Jump ratio distribution:

| ticker | n | mean | median | p25 | p75 | max |
|---|---|---|---|---|---|---|
| AAPL | 31 | 1.94 | 1.49 | 0.72 | 2.88 | 6.62 |
| AMZN | 31 | 3.08 | 2.39 | 1.47 | 4.78 | 8.61 |
| GOOGL | 31 | 2.88 | 2.76 | 1.48 | 4.04 | 6.47 |
| META | 31 | 3.81 | 2.94 | 1.99 | 4.43 | 14.11 |
| MSFT | 31 | 2.56 | 2.32 | 1.43 | 3.52 | 7.94 |
| NVDA | 31 | 2.01 | 1.15 | 0.47 | 2.83 | 9.22 |
| **pooled** | **186** | **2.71** | **2.29** | **1.09** | **3.70** | **14.11** |

Bootstrapping the pooled mean with 10,000 resamples gives a 95% confidence
interval of **2.39 to 3.04**. The per-ticker intervals run from 1.39–2.53 for
AAPL up to 2.82–4.95 for META. I bootstrapped these instead of using a normal
confidence interval because earnings returns are fat-tailed, so assuming
normality here would understate how wide the interval really is.

**The typical print moves the stock about 2.3 times a normal day, and the
average is 2.7 times.** The mean sits well above the median because the
distribution is skewed hard to the right. META's print on 2024-02-02 was a
14-sigma day against its own pre-event baseline, and one event like that pulls
the mean up on its own. 78% of events had positive excess jump variance, and the
pooled average of 0.0047 works out to a standalone jump of about 6.9%, which is
roughly what a straddle held across the print has to cover beyond an ordinary
session.

![Distribution of jump ratios across 186 earnings events](output/jump_ratio_histogram.png)

### Does the ratio shrink as a name matures?

No, at least not for these six. Regressed on event index:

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
that I cannot tell them apart from zero. The only result that is actually
significant is Microsoft's, and it goes the opposite way from the question:
+0.115 per event with an R² of 0.30. Over this window Microsoft went from prints
that barely registered to prints that move it around four times a normal day,
which fits a company whose story got re-rated onto AI capex. Everywhere else the
R² is close to zero, which I read as earnings surprise being mostly
idiosyncratic. Even if a real maturation effect existed, it would show up as a
faint trend buried under a lot of scatter, and this sample is not big enough to
pull it out.

One caveat about the sample, which I think is the real limit here: these are six
mega-cap tech names over a window that contains both COVID and the AI
re-rating. So this is a study of these six names, not evidence about maturation
in general. A real test would need names from across the whole size and age
range, picked in a way that does not quietly select for the ones that survived.
I would like to run it on a broader universe to see whether the effect shows up
once the sample is not all mega-cap tech.

## Layout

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
