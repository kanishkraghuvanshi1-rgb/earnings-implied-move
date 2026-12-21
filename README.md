# Are options pricing earnings moves right?

[![tests](https://github.com/kanishkraghuvanshi1-rgb/earnings-implied-move/actions/workflows/tests.yml/badge.svg)](https://github.com/kanishkraghuvanshi1-rgb/earnings-implied-move/actions/workflows/tests.yml)
[![python](https://img.shields.io/badge/python-3.11%2B-blue)](https://www.python.org)
[![license](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![ruff](https://img.shields.io/badge/lint-ruff-261230)](https://github.com/astral-sh/ruff)

<!-- auto:summary -->
Across 372 earnings reports from 12 large AI-related stocks (April 2019 to December 2026), the average move was **5.9%** up or down and the median was **4.8%**. Compared with a normal day for the same stock, the average report was 2.9x as big and the median report 2.3x. No stock has a trend that holds up after testing 12 of them, so any change over time could be luck.
<!-- /auto:summary -->

Before a report, option prices show how big a move traders are paying for. This
is called the implied move. This project measures how far each stock really
moves on earnings, puts that next to the implied move before the next report,
and keeps score of the calls made from it.

<!-- auto:calls -->
<!-- /auto:calls -->

## What the study found

The earnings move is how far the stock went from the last close before the
report to the first close after it, up or down. The **jump ratio** divides that
by the size of a normal day for that stock at that time. A normal day here means
one standard deviation of its daily moves, also called 1 sigma. A ratio of 3
means the stock moved three normal days' worth at once.

<!-- auto:moves -->
| stock | reports | average move | median move | average jump ratio | 95% range | median jump ratio |
| --- | --- | --- | --- | --- | --- | --- |
| INTC | 31 | 9.5% | 8.1% | 4.4x | 3.4 to 5.5 | 4.2x |
| META | 31 | 8.9% | 6.3% | 4.4x | 3.3 to 5.6 | 3.0x |
| ORCL | 31 | 8.2% | 6.7% | 4.6x | 3.3 to 6.1 | 3.5x |
| AMD | 31 | 6.4% | 6.2% | 2.1x | 1.6 to 2.6 | 2.2x |
| AMZN | 31 | 5.9% | 6.2% | 3.3x | 2.5 to 4.1 | 2.6x |
| AVGO | 31 | 5.7% | 3.8% | 2.6x | 1.9 to 3.4 | 2.0x |
| GOOGL | 31 | 5.5% | 5.0% | 3.4x | 2.6 to 4.1 | 2.9x |
| NVDA | 31 | 5.5% | 4.0% | 2.1x | 1.4 to 3.1 | 1.2x |
| ASML | 31 | 4.6% | 4.2% | 2.0x | 1.5 to 2.6 | 2.0x |
| MSFT | 31 | 4.0% | 3.3% | 2.7x | 2.0 to 3.4 | 2.3x |
| TSM | 31 | 3.5% | 3.1% | 1.7x | 1.3 to 2.1 | 1.4x |
| AAPL | 31 | 3.2% | 2.4% | 2.0x | 1.4 to 2.6 | 1.5x |
| **all** | **372** | **5.9%** | **4.8%** | **2.9x** | **2.7 to 3.2** | **2.3x** |
<!-- /auto:moves -->

The 95% range shows how far the average ratio could be off just because of which
reports happened to be in the data. It comes from picking reports at random from
the real ones thousands of times and averaging each batch (a bootstrap).

![Bar chart of the average earnings move for each stock](output/average_move_by_stock.png)

![Histogram of jump ratios for all reports](output/jump_ratio_histogram.png)

On an ordinary day a stock's average move, ignoring direction, is about 0.8
sigma. That is the dotted line. The solid black line is 1 sigma.

<!-- auto:spread -->
77% of the reports moved the stock more than 1 sigma. The average is above the median because a few moves are huge. The most extreme one compared with a normal day was Oracle on September 10, 2025: +35.9%, or 15.3x a normal day.

Variance is volatility squared. Subtracting a normal day's variance from the earnings day's gives the extra variance earnings adds. Averaged over all reports and turned back into a move, it is **7.5%**. The plain average move is **5.9%**. The first number is higher because squaring gives the biggest moves more weight, so it is not what a straddle has to earn back.
<!-- /auto:spread -->

## Differences between stocks

<!-- auto:differences -->
One number for "the earnings move" doesn't fit every stock. Intel moved 9.5% on average and Apple only 3.2%.

This table splits each stock's reports into an older and a newer half. Normal volatility is how much the stock moves around on ordinary days, as a yearly number.

| stock | average earnings move, older → newer half | average normal volatility, older → newer half |
| --- | --- | --- |
| AAPL | 3.8% → 2.6% | 30% → 24% |
| AMD | 4.8% → 7.9% | 51% → 52% |
| AMZN | 5.7% → 6.1% | 31% → 29% |
| ASML | 3.4% → 5.8% | 39% → 39% |
| AVGO | 3.4% → 7.9% | 34% → 42% |
| GOOGL | 5.6% → 5.4% | 28% → 29% |
| INTC | 7.9% → 11.1% | 31% → 51% |
| META | 8.5% → 9.2% | 35% → 32% |
| MSFT | 3.2% → 4.8% | 28% → 23% |
| NVDA | 4.1% → 6.8% | 48% → 44% |
| ORCL | 5.9% → 10.3% | 25% → 38% |
| TSM | 3.0% → 3.9% | 34% → 37% |

The average move was bigger in the newer half for 10 of 12 stocks. The biggest increase was Broadcom, from 3.4% to 7.9%. These stocks often move together, so this is not 12 separate pieces of evidence.
<!-- /auto:differences -->

### Are earnings moves changing over time?

<!-- auto:microsoft -->
Microsoft has the clearest trend of the group. Its earnings moves grew a lot, from an average of 3.2% in the older half to 4.8% in the newer half, while its normal volatility shrank a little (28% to 23%). The p-value of its trend is 0.010. With 12 stocks tested, the cutoff is 0.0042, so **this trend could be luck**.
<!-- /auto:microsoft -->

![Jump ratio of every report over time, one small chart per stock](output/jump_ratio_over_time.png)

The orange lines are straight lines fitted through each stock's jump ratios. The
p-value is how often a line that steep would show up by luck if nothing was
changing. Test enough stocks and one will look good by luck, so a trend only
counts here if its p-value is below 0.05 divided by the number of stocks. R² is
the share of the ups and downs that the line explains.

<!-- auto:trend -->
No stock has a trend that holds up after testing 12 of them, so any change over time could be luck.

| stock | change in ratio per report | R² | p-value | holds up? |
| --- | --- | --- | --- | --- |
| MSFT | +0.102 | 0.21 | 0.010 | no |
| AVGO | +0.055 | 0.05 | 0.226 | no |
| ASML | +0.033 | 0.04 | 0.287 | no |
| INTC | -0.060 | 0.03 | 0.349 | no |
| AMZN | +0.043 | 0.03 | 0.356 | no |
| META | +0.055 | 0.02 | 0.416 | no |
| AAPL | -0.029 | 0.02 | 0.420 | no |
| AMD | +0.025 | 0.02 | 0.432 | no |
| NVDA | +0.009 | 0.00 | 0.852 | no |
| ORCL | -0.014 | 0.00 | 0.865 | no |
| GOOGL | -0.005 | 0.00 | 0.902 | no |
| TSM | +0.002 | 0.00 | 0.933 | no |
<!-- /auto:trend -->

<!-- auto:backtest -->
<!-- /auto:backtest -->

## Previews and call cards

**The preview** looks at each stock's next scheduled report. It takes the
at-the-money straddle, which is a call plus a put at the strike closest to the
stock price, on the first expiry after the report. That price divided by the
stock price is the implied move. Next to it the preview shows:

- the move history points to: today's normal day times the stock's past jump
  ratios. There is a median-based number, an average-based number, and a range
  from the 25th to the 75th percentile
- the same two numbers without the biggest day among the 60 normal days, so one
  odd jump doesn't inflate them
- the median and average move over the last 8 reports and over all of them
- how many of the last 8 reports moved more than today's implied move
- the average of the last 4 reports against the 4 before
- normal volatility now against its usual level, and without its biggest day
- the biggest move in the data and its date

The gap is the move history points to minus the implied move. Above zero, options
look cheap compared with history. Below zero, they look expensive.

It warns when the report is more than 7 days away or the first expiry is more
than 5 trading days after the report, because then the straddle also pays for
many normal days and the implied move is too high. It also says when a bid or
ask was missing and the last trade was used instead.

**A call card** is a page for one report. The code fills in the numbers. The
judgment is written by hand: the context, an estimate, the call (buy the
straddle, sell it, or fair), the reasons, what would prove it wrong, and how
confident the call is.

**Scoring** happens after the report. The code adds the actual move, whether it
was bigger than the implied move, and a simple profit or loss for the straddle
buyer: the actual move minus the implied move. A buy call is right if the move
was bigger than implied, and a sell call is right if it was smaller. A fair call
is recorded but not counted. The written parts of a card are never changed.

## Method

For each report:

1. **Normal volatility** is the yearly standard deviation of daily returns over
   60 normal days, ending 5 trading days before the report.
2. **A normal day** is that number divided by the square root of 252, the number
   of trading days in a year. This is 1 sigma.
3. **The earnings move** is the % change from the last close before the news to
   the first close after it, ignoring direction.
4. **The jump ratio** is the earnings move divided by a normal day.

**Which days count as normal?** A quarter has about 63 trading days, so the 60
days before a report usually include the previous report. The day a stock reacts
to earnings is not a normal day, so every earlier one is skipped and an older
normal day takes its place.

<!-- auto:baseline -->
Without that rule, 338 of 372 reports would have an earlier earnings day in their baseline. The average jump ratio would be 2.69 instead of 2.94, and the median 2.21 instead of 2.28.

**Why a 5-day gap?** In the days right before a report, traders are placing bets and news about similar companies comes out, so those days may not be normal. Here is the study with and without the gap:

| gap | reports | average jump ratio | median jump ratio |
| --- | --- | --- | --- |
| 0 days | 372 | 2.94 | 2.31 |
| 5 days | 372 | 2.94 | 2.28 |

The difference is tiny, so in this data the gap barely matters. It is there as a precaution, not because the results depend on it.
<!-- /auto:baseline -->

Dealers, the firms on the other side of many option trades, can also change how
much a stock moves before a report, because they trade the stock to protect
themselves. It can go either way. If customers bought options, dealers' hedging
makes moves bigger. If customers sold options, it makes them smaller.

**When did the report come out?** A report after Tuesday's close is measured from
Tuesday's close to Wednesday's close. A report before Tuesday's open is measured
from Monday's close to Tuesday's close. <!-- auto:sessions -->
In this data, 308 reports came out after the close and 64 before the open.
<!-- /auto:sessions -->

Yahoo's report times are checked first. A time of exactly midnight, or in the
middle of the trading day, is not trusted, and the stock's usual timing is used.
An evening time (6pm or later) counts as before the open the next day, which is
how overnight reports from TSMC and ASML sometimes show up. A report whose timing
can't be worked out is listed and left out. Dates that are known to be wrong are
corrected in `timing.py`, with a link to the company's own page.

## Limits

- **Only large AI-related stocks.** They were picked because they are big and
  important today, so these results may not fit other companies.
- **Trends could be luck.** There are only about four reports a year for each
  stock, and a few huge moves can change an average a lot.
- **Reports are not independent.** Many of these companies report in the same
  weeks and react to the same news.
- **The implied move is slightly too high.** The straddle also covers a few normal
  days before it expires, not only the report.
- **The two expected moves answer different questions.** The median is a typical
  report. A straddle's average payoff depends on the average move, which is
  usually higher, so comparing the median with the implied move leans toward
  selling.
- **Leaving out the biggest day can go too far.** The past jump ratios are measured
  with every normal day included, so the expected move without the biggest day
  leans a little low.
- **The profit and loss is simple.** It ignores trading costs and any time value
  left in the options after the report.
- **The data is free Yahoo data.** Dates, times and option quotes can be wrong.

## Technical details

### Install

```bash
python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
```

### Commands

Run the study. This makes the tables, the charts and the numbers in this README:

```bash
python -m earnings_implied_move.main
```

The tables are also saved as an Excel file, `output/study_results.xlsx`.

The first run downloads the data and saves it in `cache_data/`. Add `--refresh`
to download it again.

Preview the next reports, and write call cards for the stocks named:

```bash
python -m earnings_implied_move.preview --cards MSFT NVDA
```

This works best while the market is open, because option quotes after the close
are often missing. It prints a short table and saves everything to an Excel file
in `output/previews/`: a summary with colored gaps, a sheet for each stock, and a
page explaining every column. The same numbers are saved as a CSV. Cards go in
`calls/`.

Fill in the results on cards whose report is out:

```bash
python -m earnings_implied_move.score
```

Test the straddle rule on past option prices:

```bash
python -m earnings_implied_move.backtest
```

This needs `data/bloomberg_straddles.csv` with the columns `ticker`,
`event_date`, `spot` and `straddle_price` (at-the-money call plus put on the first
expiry after the report, priced at the close before it). The file is private and
is not in this repo. Without it, the backtest is skipped.

### Tests

```bash
python -m pytest
```

```bash
ruff check .
```

The tests use made-up prices, plus real report times for TSMC and ASML, and don't
need the internet. One of them checks that the numbers in this README match the
saved results.

### Files

| path | what it does |
|---|---|
| `earnings_implied_move/data.py` | downloads prices and report dates and saves them |
| `earnings_implied_move/timing.py` | works out if a report was before the open or after the close |
| `earnings_implied_move/volatility.py` | the volatility maths |
| `earnings_implied_move/events.py` | builds the table with one row per report |
| `earnings_implied_move/analysis.py` | averages, ranges, trends and baseline checks |
| `earnings_implied_move/plots.py` | the charts |
| `earnings_implied_move/main.py` | runs the study |
| `earnings_implied_move/preview.py` | compares the implied move with history for the next reports |
| `earnings_implied_move/cards.py` | reads and writes call cards |
| `earnings_implied_move/score.py` | fills in results on call cards |
| `earnings_implied_move/backtest.py` | tests the straddle rule |
| `earnings_implied_move/workbooks.py` | saves results as Excel files |
| `earnings_implied_move/readme.py` | writes the results into this README |
| `tests/` | the tests |
| `output/` | saved tables and charts |
| `calls/` | call cards, once there are any |
| `cache_data/`, `data/` | downloaded and private data, not in the repo |
