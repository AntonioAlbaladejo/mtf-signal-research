from datetime import date

import numpy as np
import polars as pl
import pytest

from src import cells


def test_power_matches_a_simulation_with_shared_dates():
    rng = np.random.default_rng(0)
    days, each, effect = 400, 3, 0.2
    dates = np.repeat(np.arange(days), each)
    seen = []
    for _ in range(2000):
        x = effect + np.repeat(rng.normal(size=days), each)  # three markets that move as one
        seen.append(x.mean() / (x.std() / days**0.5) > 3.2272)
    x = np.repeat(rng.normal(size=days), each)
    power = cells.chance(effect, cells.error(x, dates), cells.LEVEL["prices"])
    assert power == pytest.approx(np.mean(seen), abs=0.06)


def test_years_needed_give_the_least_power():
    r = cells.row("dates", "x", 100, 5.0, 0.1, 0.05, "R")
    more = 0.05 * (5.0 / r["years_needed"]) ** 0.5
    assert cells.chance(0.1, more, cells.LEVEL["dates"]) == pytest.approx(cells.MIN_POWER)
    assert cells.chance(r["smallest"], 0.05, cells.LEVEL["dates"]) == pytest.approx(cells.MIN_POWER)
    assert cells.needed(1.0) == 414


def test_the_side_of_the_trend_ignores_later_sessions():
    dates = pl.date_range(date(1990, 1, 1), date(1993, 12, 31), eager=True)
    r = np.random.default_rng(1).normal(0, 0.01, len(dates))
    cut = date(1992, 7, 1)
    other = np.where(dates.to_numpy() >= np.datetime64(cut), -5 * r, r)
    a, b = (cells.monthly(pl.DataFrame({"date": dates, "excess": x})) for x in (r, other))
    known = pl.col("month") < cut
    assert a.filter(known)["side"].to_list() == b.filter(known)["side"].to_list()
    assert a["r"].to_list() != b["r"].to_list()


def test_volume_of_a_bar_is_its_quoted_minutes():
    start = pl.datetime_range(
        pl.datetime(2010, 1, 4), pl.datetime(2010, 1, 4, 0, 29), "1m", eager=True
    )
    m1 = pl.DataFrame({"symbol": "EURUSD", "open_time": start}).with_columns(
        open=1.0, high=1.0, low=1.0, close=1.0
    )
    assert cells.bars15(m1[:20])["volume"].to_list() == [15.0, 5.0]
