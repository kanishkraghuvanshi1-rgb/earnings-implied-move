"""Tests for the preview numbers and call cards, using made-up quotes. No internet needed."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from earnings_implied_move import cards, events, preview, timing
from earnings_implied_move import volatility as vol

BMO = timing.ReportTime(pd.Timestamp("2027-01-14 08:00"), pd.Timestamp("2027-01-14"), "BMO", "")
AMC = timing.ReportTime(pd.Timestamp("2027-01-14 16:00"), pd.Timestamp("2027-01-14"), "AMC", "")
EXPIRY = pd.Timestamp("2027-01-15")


def _chain(rows: list[tuple[float, float, float, float]]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["strike", "bid", "ask", "lastPrice"])


def _history(reports: int = 10) -> tuple[pd.DataFrame, pd.DataFrame, pd.Timestamp]:
    """Quiet prices with a known move after each report: 1%, 2%, 3%, ..."""
    idx = pd.bdate_range("2023-01-02", periods=100 + 63 * reports)
    returns = np.where(np.arange(len(idx)) % 2 == 0, 0.01, -0.01)
    stamps = []
    for i in range(reports):
        returns[101 + 63 * i] = 0.01 * (i + 1)
        stamps.append(idx[100 + 63 * i] + pd.Timedelta(hours=16))
    prices = pd.DataFrame({"Close": 100 * np.cumprod(1 + returns)}, index=idx)
    now = idx[-1] + pd.Timedelta(hours=17)
    stamps.append(idx[-1].normalize() + pd.Timedelta(days=5, hours=16))
    return prices, pd.DataFrame({"EPS": 1.0}, index=pd.DatetimeIndex(stamps)), now


def _row(**changes) -> dict:
    prices, earnings, now = _history()
    report = preview.next_report("AAA", earnings, now)
    quote = preview.OptionQuote(100.0, report.day + pd.Timedelta(days=1), 100.0, 6.5, False)
    return {**preview.build_preview("AAA", prices, earnings, report, quote, now), **changes}


def test_straddle_uses_the_middle_of_bid_and_ask_at_the_closest_strike() -> None:
    calls = _chain([(95, 6, 7, 1), (100, 2.0, 2.4, 9)])
    puts = _chain([(95, 1, 2, 1), (100, 1.5, 1.9, 9)])
    quote = preview.at_the_money(calls, puts, 99.0, EXPIRY)
    assert (quote.strike, quote.used_last_price) == (100, False)
    assert quote.straddle_price == pytest.approx(2.2 + 1.7)


@pytest.mark.parametrize(("bid", "ask"), [(0.0, 2.4), (2.0, 0.0), (np.nan, np.nan), (2.5, 2.4)])
def test_bad_quote_falls_back_to_the_last_price(bid: float, ask: float) -> None:
    quote = preview.at_the_money(_chain([(100, bid, ask, 3.0)]), _chain([(100, 1, 2, 9)]), 100.0, EXPIRY)
    assert quote.used_last_price
    assert quote.straddle_price == pytest.approx(3.0 + 1.5)


def test_no_price_at_all_is_an_error() -> None:
    empty = _chain([(100, 0, 0, 0)])
    with pytest.raises(preview.PreviewError):
        preview.at_the_money(empty, empty, 100.0, EXPIRY)


def test_first_expiry_can_be_the_report_day_only_for_before_open_reports() -> None:
    expiries = ["2027-01-08", "2027-01-14", "2027-01-15"]
    assert preview.first_expiry(expiries, BMO) == pd.Timestamp("2027-01-14")
    assert preview.first_expiry(expiries, AMC) == pd.Timestamp("2027-01-15")
    with pytest.raises(preview.PreviewError):
        preview.first_expiry(["2027-01-08"], AMC)


def test_trading_days_skip_weekends_and_holidays() -> None:
    # Fri 15 Jan 2027 to Fri 22 Jan: five weekdays, but Monday 18 is a holiday.
    assert preview.trading_days_between(pd.Timestamp("2027-01-15"), pd.Timestamp("2027-01-22")) == 4
    assert preview.trading_days_between(pd.Timestamp("2027-01-14"), pd.Timestamp("2027-01-14")) == 0


def test_next_report_skips_ones_that_are_already_out() -> None:
    earnings = pd.DataFrame({"EPS": 1.0}, index=pd.DatetimeIndex(["2027-01-14 16:00", "2027-04-15 16:00"]))
    before = preview.next_report("AAA", earnings, pd.Timestamp("2027-01-14 15:00"))
    after = preview.next_report("AAA", earnings, pd.Timestamp("2027-01-14 16:30"))
    assert (before.day, after.day) == (pd.Timestamp("2027-01-14"), pd.Timestamp("2027-04-15"))


def test_preview_numbers_match_the_planted_history() -> None:
    row = _row()
    # Moves are 1% to 10%, so the last 8 are 3% to 10%.
    assert row["all_reports"] == 10
    assert row["all_median_move"] == pytest.approx(0.055)
    assert row["recent_median_move"] == pytest.approx(0.065)
    assert row["last_4_average"] == pytest.approx(0.085)
    assert row["previous_4_average"] == pytest.approx(0.045)
    assert row["biggest_move"] == pytest.approx(0.10)
    # Implied is 6.5%: of the last 8, the 7%, 8%, 9% and 10% moves beat it.
    assert row["implied_move"] == pytest.approx(0.065)
    assert row["recent_above_implied"] == 4


def test_expected_moves_are_the_normal_day_times_past_ratios() -> None:
    prices, earnings, _ = _history()
    ratios = pd.Series([e.jump_ratio for e in events.build_events_for_ticker("AAA", prices, earnings)])
    row = _row()
    assert row["expected_move_median"] == pytest.approx(row["normal_day"] * ratios.median())
    assert row["expected_move_average"] == pytest.approx(row["normal_day"] * ratios.mean())
    assert row["expected_move_low"] == pytest.approx(row["normal_day"] * ratios.quantile(0.25))


def test_current_baseline_ignores_the_last_earnings_move() -> None:
    prices, earnings, now = _history()
    plain = vol.baseline_vol(vol.log_returns(prices["Close"]), now.normalize())
    current = vol.realized_vol(preview.current_window("AAA", prices, earnings, now))
    assert plain > current * 1.3
    assert current == pytest.approx(0.01 * np.sqrt(252), rel=0.02)


def test_one_big_normal_day_only_affects_the_plain_numbers() -> None:
    prices, earnings, now = _history()
    report = preview.next_report("AAA", earnings, now)
    quote = preview.OptionQuote(100.0, report.day + pd.Timedelta(days=1), 100.0, 6.5, False)
    calm = preview.build_preview("AAA", prices, earnings, report, quote, now)
    # A 30% fall on an ordinary day, 20 trading days ago.
    jump_day = prices.index[-20]
    prices.loc[jump_day:, "Close"] *= 0.70
    row = preview.build_preview("AAA", prices, earnings, report, quote, now)

    assert row["biggest_normal_day"] == jump_day.strftime("%Y-%m-%d")
    assert row["biggest_normal_day_move"] < -0.28
    assert row["baseline_vol"] > 3 * calm["baseline_vol"]
    assert row["baseline_vol_without_biggest_day"] == pytest.approx(calm["baseline_vol"], rel=0.02)
    # Same past ratios, only today's normal day changes.
    shrink = row["baseline_vol_without_biggest_day"] / row["baseline_vol"]
    for kind in ("median", "average"):
        with_it = row[f"expected_move_{kind}"]
        assert row[f"expected_move_{kind}_without_biggest_day"] == pytest.approx(with_it * shrink)
    assert f"on {row['biggest_normal_day']})" in cards.render(row, [])


def test_warnings_for_far_reports_far_expiries_and_old_prices() -> None:
    assert preview.warnings_for(_row(days_to_report=7, trading_days_to_expiry=5)) == []
    found = preview.warnings_for(_row(days_to_report=8, trading_days_to_expiry=6, used_last_price=True))
    assert len(found) == 3


def test_new_card_has_every_section_and_reads_back(tmp_path: Path) -> None:
    row = _row()
    path, created = cards.create(row, ["Be careful."], tmp_path)
    text = path.read_text()
    assert created and path.name == f"{row['report_date']}-AAA.md"
    for heading in ("Context", "My estimate", "Call (buy straddle / sell straddle / fair)", "Why",
                    "Wrong if", "Confidence", "Result"):
        assert f"\n## {heading}\n" in text
    card = cards.read(path)
    assert card.numbers == row
    assert card.call is None and card.result is None


def test_card_shows_past_option_prices_only_when_there_are_some() -> None:
    line = "Moved more than options priced at the time"
    assert line not in cards.render(_row(), [])
    assert f"| {line} | 5 of last 8 |" in cards.render(_row(beat_priced_at_the_time=5, priced_reports=8), [])


def test_preview_counts_reports_that_beat_the_price_at_the_time() -> None:
    prices, earnings, now = _history()
    report = preview.next_report("AAA", earnings, now)
    quote = preview.OptionQuote(100.0, report.day + pd.Timedelta(days=1), 100.0, 6.5, False)
    # The last two reports moved 9% and 10%. Options had priced 9.5% each time.
    built = events.build_events_for_ticker("AAA", prices, earnings)[-2:]
    straddles = pd.DataFrame({
        "ticker": "AAA", "event_date": [e.event_date for e in built],
        "spot": [e.close_before for e in built], "straddle_price": [e.close_before * 0.095 for e in built],
    })
    row = preview.build_preview("AAA", prices, earnings, report, quote, now, straddles)
    assert (row["beat_priced_at_the_time"], row["priced_reports"]) == (1, 2)


def test_existing_card_is_never_overwritten(tmp_path: Path) -> None:
    path, _ = cards.create(_row(), [], tmp_path)
    path.write_text(path.read_text() + "my notes")
    before = path.read_text()
    _, created = cards.create(_row(), [], tmp_path)
    assert not created and path.read_text() == before


def test_one_bad_stock_does_not_stop_the_others(tmp_path: Path, monkeypatch, capsys) -> None:
    prices, earnings, now = _history()

    def load(ticker: str, **_):
        if ticker == "BAD":
            raise ValueError("no data")
        return prices, earnings

    def quote(ticker, report, last_close):
        return preview.OptionQuote(100.0, report.day + pd.Timedelta(days=1), 100.0, 6.5, False)

    monkeypatch.setattr(preview.data, "load_ticker_data", load)
    monkeypatch.setattr(preview, "fetch_quote", quote)
    args = preview.argparse.Namespace(
        tickers=["BAD", "AAA"], cards=["AAA"], use_saved=True, cache_dir=tmp_path,
        straddles=tmp_path / "none.csv", output_dir=tmp_path / "output", calls_dir=tmp_path / "calls",
    )
    rows = preview.run(args, now=now)
    assert [r["ticker"] for r in rows] == ["AAA"]
    assert "SKIPPED BAD: no data" in capsys.readouterr().out
    assert (tmp_path / "output" / "previews" / f"{now:%Y-%m-%d}.csv").exists()
    assert "| AAA |" in (tmp_path / "calls" / "README.md").read_text()
