from datetime import date, timedelta

import numpy as np
import polars as pl
import pytest

from src import insider_map as m
from src.insiders import compared, events, matched, outcomes


@pytest.fixture(scope="module")
def world():
    """400 shares without any skill, each bought at random moments by its insiders."""
    rng = np.random.default_rng(1)
    days = [date(2009, 7, 1) + timedelta(days=i) for i in range(900)]
    parts = []
    for cik in range(1, 401):
        p = 20 * np.exp(np.cumsum(rng.normal(0, 0.02, len(days))))
        keep = pl.Series(rng.random(len(days)) < 0.7)
        parts.append(pl.DataFrame({"cik": cik, "session": days, "price": p, "adjusted": p,
                                   "shares": None}).filter(keep))  # fmt: skip
    prices = pl.concat(parts).cast({"cik": pl.Int64, "shares": pl.Float64})
    n = 500
    bought = pl.DataFrame({"cik": rng.integers(1, 401, n), "person": rng.choice(["a", "b"], n),
                           "filed": [days[i] for i in rng.integers(120, 750, n)]})  # fmt: skip
    second = bought.with_columns(pl.col("filed") + pl.duration(days=3), person=pl.lit("c"))
    bought = pl.concat([bought, second])
    rows = compared(matched(outcomes(prices), bought))
    return prices, bought, m.entries(events(bought), prices), rows


def test_stand_ins_are_free_shares_of_the_same_day_and_group(world):
    _, _, opened, rows = world
    found = m.stand_ins(rows, opened)
    assert found["pool"].list.len().min() >= 1
    free = rows.filter(~pl.col("bought"))
    for row in found.head(20).iter_rows(named=True):
        group = free.filter(*[pl.col(k) == row[k] for k in m.MATCH])["3m_d"].to_list()
        assert set(row["pool"]) <= set(group)


def test_validation_sees_a_planted_bias(world):
    _, _, opened, rows = world
    maps = m.random_maps(rows, opened)
    quarters, draws = maps["any"]
    assert len(draws) == m.MAPS and len(draws[0]) == len(quarters)
    wrong = {"any": (quarters, [x + 0.5 for x in draws])}
    assert not m.validate(wrong)["passed"] and m.validate(wrong)["rejected"] == 1


def test_the_map_finds_a_planted_gain_and_only_it(world, monkeypatch):
    prices, bought, opened, rows = world
    monkeypatch.setattr(m, "load", lambda: prices)
    keys = opened.drop_nulls("session").select("cik", "session").unique()
    keys = keys.with_columns(hit=pl.lit(0.3))
    gain = pl.col("3m_d") + pl.col("hit").fill_null(0)
    planted = rows.join(keys, on=["cik", "session"], how="left")
    planted = planted.with_columns(gain.alias("3m_d")).drop("hit")
    before = m.evaluate(bought, opened, rows)[0]
    after = m.evaluate(bought, opened, planted)[0]
    assert after["effect"] - before["effect"] == pytest.approx(0.3)
    assert after["differs"] and after["stable"]
    assert abs(after["described"]["moved 182 days"]["effect"]) < 0.1


def test_only_shares_that_stop_under_a_dollar_lose_everything():
    day, end = date(2012, 1, 2), ["priced", "last", "last"]
    rows = pl.DataFrame({"cik": [1, 2, 3], "session": day, "month": date(2012, 1, 1),
                         "past_bin": 0, "price_bin": 0, "size_bin": 0, "cover_bin": 0,
                         "since_bin": 0, "bought": False, "1m": 0.0, "3m": -0.5,
                         "3m_end": end})  # fmt: skip
    prices = pl.DataFrame({"cik": [1, 2, 3], "session": day + timedelta(days=30),
                           "price": [0.5, 0.5, 1.5]})  # fmt: skip
    out = m.ruined(rows, prices).sort("cik")
    assert out["3m"].to_list() == [-0.5, -1.0, -0.5]
