import hashlib
import json
from datetime import date, timedelta

import numpy as np
import polars as pl
import pytest

from src import rolls


def test_calendar_leaves_fridays_and_disputed_evenings_out():
    assert rolls.step_days(date(2026, 5, 7))[-1] == date(2026, 5, 13)
    may = rolls.traded(date(2026, 5, 7))
    assert [d.day for d, _ in may] == [7, 11, 12, 13]
    assert [w for _, w in may] == [0, 0.4, 0.6, 0.8]
    assert [d.day for d, _ in rolls.traded(date(2026, 4, 8))] == [8, 9, 13]
    april = [date(2026, 4, 1) + timedelta(days=i) for i in range(30)]
    quiet = rolls.comparison(april)
    assert not {2, 3, 7, 8, 9, 10, 13, 14} & {d.day for d in quiet}
    assert {1, 6, 15, 16} <= {d.day for d in quiet}


def test_every_curve_is_settled_before_its_first_trade():
    for first, end in zip(rolls.FIRST, rolls.CURVE_END, strict=True):
        assert end <= rolls.traded(first)[0][0]


def test_steps_add_up_to_the_distance_between_contracts():
    parts = [np.log1p((w + 0.2) * -0.1) - np.log1p(w * -0.1) for w in np.arange(5) / 5]
    assert sum(parts) == pytest.approx(np.log(0.9))
    got = rolls.expected(100, 90, date(2026, 5, 7))
    assert got == pytest.approx([parts[0], *parts[2:]])


def test_a_drawn_curve_gives_back_its_prices():
    spot = [50 + 10 * np.sin(i) for i in range(64)]

    def at(i, price):
        return 190 + 2.4 * i, 357 + price * 0.8

    past = [at(i, v) for i, v in enumerate(spot)]
    future = [at(65, 80), at(66, 75), at(70, 60)]  # June, July and November, seen in May
    text = "q 2 0 0 2 0 0 cm 1 .73 .44 .54 K " + " ".join(
        f"{x / 2:.4f} {y / 2:.4f} {'l' if i else 'm'}" for i, (x, y) in enumerate(past)
    )
    text += " S Q 1 0 0 1 5 0 cm .7 .3 1 .2 K " + " ".join(
        f"{x - 5:.4f} {y:.4f} {'l' if i else 'm'}" for i, (x, y) in enumerate(future)
    )
    got, worst = rolls.curve(rolls.polylines(text + " S"), spot, 5)
    assert got == pytest.approx({6: 80, 7: 75}, abs=0.01)
    assert worst < 0.01


def bars(days, gain=0.01):
    start = [pl.datetime(d.year, d.month, d.day, 20, time_zone="UTC") for d in days]
    time = pl.select(pl.concat_list(start).explode()).to_series().dt.cast_time_unit("ms")
    df = pl.DataFrame({"time": time + timedelta(hours=4), "open": 1.0, "volume": 1.0})
    df = df.with_columns(close=pl.lit(gain).exp())
    return pl.concat([df.with_columns(market=pl.lit(m)) for m in rolls.MARKETS])


def test_step_evenings_are_never_returned():
    days = [date(2026, 5, 1) + timedelta(days=i) for i in range(30)]
    got = rolls.evenings(bars(days))
    assert not set(got["day"]) & set(rolls.step_days(date(2026, 5, 7)))
    assert got["day"].dt.weekday().max() <= 4
    assert got["CL"].to_list() == pytest.approx([0.01] * got.height)


def test_unit_does_not_look_ahead():
    days = [date(2026, 3, 13) + timedelta(days=i) for i in range(70)]
    b = bars(days).with_columns(close=pl.Series(np.random.default_rng(0).uniform(0.9, 1.1, 140)))
    curves = pl.DataFrame(
        {"month": [5], "market": ["CL"], "front": [100.0], "next": [90.0], "error": [0.0]}
    )
    cost = {"CL": 3.0, "NATGAS": 3.0}
    late = pl.col("time") > pl.datetime(2026, 5, 7, 20, time_zone="UTC")
    changed = b.with_columns(close=pl.when(late).then(9.0).otherwise("close"))
    a = rolls.cells({"bars": b, "curves": curves}, cost)
    assert a["traded"].to_list() == [True]
    assert a.equals(rolls.cells({"bars": changed, "curves": curves}, cost))


def test_the_test_finds_a_step_and_not_noise():
    rng = np.random.default_rng(1)
    side, step = np.array([-1.0, 1.0]), np.array([1.5, 1.5])
    months = [(rng.normal(size=(12, 2)), side, step, 4) for _ in range(8)]
    assert rolls.power(months, 0, n=300, draws=300) <= 0.08
    assert rolls.power(months, 1, n=100, draws=300) > 0.95


def test_load_is_sealed(tmp_path, monkeypatch):
    out = tmp_path / "x"
    out.mkdir()
    cut = int(rolls.HOLDOUT_START.timestamp() * 1000)
    row = {"o": "1", "c": "2", "v": "3"}
    for m in rolls.MARKETS:
        candles = [{"T": cut - 14_400_001, **row}, {"T": cut - 1, **row}]
        (out / f"candles-{m}.json").write_text(json.dumps(candles))
    times = pl.Series([cut - 1, cut]).cast(pl.Datetime("ms", "UTC"))
    pl.DataFrame({"coin": "CL", "rate": 0.0, "time": times}).write_parquet(out / "funding.parquet")
    pl.DataFrame({"month": [1]}).write_parquet(out / "curves.parquet")
    (out / "manifest.json").write_text("{}")
    monkeypatch.setattr(rolls, "ROOT", tmp_path)
    monkeypatch.setattr(rolls, "FROZEN", ("x", hashlib.sha256(b"{}").hexdigest()))
    data = rolls.load()
    assert data["bars"].height == 2 and data["funding"].height == 1
    assert max(data["bars"]["time"].max(), data["funding"]["time"].max()) < rolls.HOLDOUT_START
    monkeypatch.setattr(rolls, "FROZEN", ("x", "0"))
    with pytest.raises(ValueError):
        rolls.load()
