from datetime import date

import numpy as np
import polars as pl
import pytest

from src import payday_map, paydays

CLOSED = {date(2003, 1, 1), date(2027, 11, 23)}


def served(effect: float = 0.0, friday: float = 0.0, seed: int = 0) -> pl.DataFrame:
    """Twelve years of noise, with an effect on payment days and another on every Friday."""
    days = paydays.calendar(*paydays.STRETCHES["map"], CLOSED)
    noise = np.random.default_rng(seed).normal(0, 20, (2, days.height))
    lift = (pl.col("kind") == "pay") * effect / 2 + (pl.col("day").dt.weekday() == 5) * friday / 2
    return days.with_columns(before=pl.Series(noise[0]) + lift, after=pl.Series(noise[1]) - lift)


def hidden(days: pl.DataFrame) -> pl.DataFrame:
    shown = pl.col("kind") != "pay"
    return days.with_columns(pl.when(shown).then(c).alias(c) for c in ("before", "after"))


def test_the_effect_is_the_mean_of_the_gaps_of_each_year():
    d = payday_map.table(served(10))
    got = payday_map.compare(d.filter(pl.col("kind") != "month_end"), pl.col("kind") == "pay")
    total, n = 0.0, 0
    for (_,), y in d.group_by("year"):
        value = {k: y.filter(pl.col("kind") == k)["both"] for k in ("pay", "other")}
        total += len(value["pay"]) * (value["pay"].mean() - value["other"].mean())
        n += len(value["pay"])
    assert got["n"] == n
    assert got["effect"] == pytest.approx(total / n)


def test_neighbours_and_last_payment_days_by_hand():
    d = payday_map.table(served()).filter(pl.col("month") == date(2014, 3, 1))
    pick = {c: [t.day for t in d.filter(c)["day"]] for c in ("eve", "following", "last")}
    # paid: 28 February, 5, 10, 14, 20, 25 and 28 March. Day 31 is a month end, in no group
    assert pick == {
        "eve": [4, 7, 13, 19, 24, 27],
        "following": [3, 6, 11, 17, 21, 26],
        "last": [28],
    }


def test_random_dates_keep_the_count_of_each_year_and_weekday():
    d = payday_map.table(served())
    x = (d["kind"] == "pay").cast(pl.Int8).to_numpy()
    a, b = payday_map.random_days(d, x, 2, 0)
    assert (a != b).any() and (a != x).any()
    count = [
        d.with_columns(v=pl.Series(v)).group_by("year", "weekday").agg(pl.col("v").sum())
        .sort("year", "weekday")
        for v in (x, a, b)
    ]  # fmt: skip
    assert count[0].equals(count[1]) and count[0].equals(count[2])


def test_the_map_finds_a_planted_effect_and_attributes_it(monkeypatch):
    monkeypatch.setattr(payday_map, "REPS", 1000)
    quiet = hidden(served())
    found = payday_map.evaluate(payday_map.table(served(12)), quiet)
    assert all(found["answers"].values())
    assert found["cells"][0]["raw_pay"] == pytest.approx(12, abs=3)
    # an effect of every Friday, when many payments fall, is not one of the payment
    fridays = payday_map.evaluate(payday_map.table(served(0, 40)), quiet)
    assert fridays["cells"][0]["p_months"] < payday_map.ALPHA
    assert not fridays["answers"]["differs"] and not fridays["answers"]["explained_by_payment"]
    assert not fridays["strategy_follows"]


def test_the_validation_reads_no_payment_day_and_stays_quiet(monkeypatch):
    monkeypatch.setattr(payday_map, "REPS", 500)
    with pytest.raises(ValueError, match="must not be read"):
        payday_map.validate(served())
    got = payday_map.validate(hidden(served()), histories=200)
    assert max(got["rejected"].values()) < 0.12
    assert got["planted_found"] > 0.5


def test_the_strategy_needs_more_than_its_costs():
    quiet = hidden(paydays.calendar(*paydays.STRETCHES["strategy"], CLOSED).with_columns(
        before=pl.lit(20.0), after=pl.lit(0.0)))  # fmt: skip
    n = quiet.filter(pl.col("kind") == "pay").height
    at = payday_map.COST_BP + payday_map.TRIAL_Z * 20 / n**0.5
    assert payday_map.strategy_power(at, quiet) == pytest.approx(0.5)
    assert payday_map.strategy_power(payday_map.COST_BP, quiet) < 0.001
