from datetime import date
from functools import partial

import numpy as np
import polars as pl
import pytest

from src import classes
from src.classes import (
    LATE,
    MOST,
    PAIRS,
    Pair,
    cell,
    displaced,
    load,
    made_up,
    pairs,
    summary,
)


def pair(a, b, days=None):
    days = np.arange(len(a)) if days is None else np.asarray(days)
    every = np.arange(days.max() + 200)
    return Pair([days, days], [np.asarray(a, float), np.asarray(b, float)],
                partial(np.searchsorted, every))  # fmt: skip


def walk(n=300, seed=0, noise=0.01):
    rng = np.random.default_rng(seed)
    a = 30 * np.exp(np.cumsum(rng.normal(0, 0.02, n)))
    return a, a * np.exp(np.cumsum(rng.normal(0, noise, n)))


def book_of(companies=12, seed=0):
    """Prices as `load()` gives them, with days missing at random."""
    rng, parts = np.random.default_rng(seed), []
    days = pl.date_range(date(2010, 1, 1), date(2013, 6, 1), eager=True)
    days = days.filter(days.dt.weekday() <= 5)
    for i, name in enumerate(list(PAIRS)[:companies]):
        for leg, p in enumerate(walk(len(days), seed * 100 + i)):
            keep = pl.Series(rng.random(len(days)) < 0.9 - 0.1 * leg)
            parts.append(pl.DataFrame({"company": name, "leg": leg, "session": days,
                                       "price": p}).filter(keep))  # fmt: skip
    return pl.concat(parts)


def test_the_list_repeats_no_security():
    codes = [c for a, b, *_ in PAIRS.values() for c in a + b]
    assert len(codes) == len(set(codes))
    assert all(a[0][:6] == b[0][:6] for a, b, *_ in PAIRS.values())


def test_sealed_and_cut(tmp_path, monkeypatch):
    monkeypatch.setattr(classes, "ROOT", tmp_path)
    days = [date(2016, 12, 30), date(2017, 1, 3), date(2024, 1, 2)]
    pl.DataFrame({"session": days, "price": 1.0}).write_parquet(tmp_path / "prices.parquet")
    assert load()["session"].to_list() == days[:1]
    assert load(date(2024, 1, 1))["session"].to_list() == days[:2]
    with pytest.raises(ValueError, match="sealed"):
        load(date(2024, 1, 2))


def test_signals_do_not_depend_on_the_future():
    a, b = walk()
    full, k = pair(a, b), 200
    a2, b2 = a.copy(), b.copy()
    a2[k:] *= 3
    b2[k:] *= np.linspace(1, 2, len(b) - k)
    other = pair(a2, b2)
    np.testing.assert_array_equal(full.gap[:k], other.gap[:k])
    np.testing.assert_array_equal(full.fresh[:k], other.fresh[:k])
    for hold in classes.HOLDS:  # an entry before k has its exit before k if it is `hold` earlier
        early = [e[e < k - hold] for e, _ in (full.cases(hold), other.cases(hold))]
        assert len(early[0]) > 3
        np.testing.assert_array_equal(*early)


def test_the_session_is_not_in_its_own_median():
    a, b = np.full(80, 20.0), np.full(80, 20.0)
    b[70] = 19.0
    assert pair(a, b).gap[70] == pytest.approx(np.log(20 / 19))


def test_a_repeated_price_is_not_fresh_nor_an_old_one():
    a = 20 + np.arange(80) * 0.001
    b = a.copy()
    b[70] = b[69]
    days = np.arange(80)
    days[75:] += 10
    p = pair(a, b, days)
    assert not p.fresh[70] and p.fresh[69] and p.fresh[71]
    assert not p.fresh[75] and p.fresh[76]


def test_entry_is_the_next_fresh_session_and_the_cheap_class_gains():
    a = 20 + np.arange(100) * 0.001
    b = a.copy()
    a[70:74] *= 1.05  # the first class is dear, and comes back
    b[71] = b[70]  # not fresh: the entry waits
    p = pair(a, b)
    e, side = p.cases(5)
    assert e[0] == 72 and side[0] == 1
    assert (-side * p.moves(5)[e])[0] == pytest.approx(np.log(1.05), abs=2e-3)
    assert p.cases(5, delay=1)[0][0] == 73


def test_exits_missing_and_late():
    a, b = walk(100)
    days = np.arange(100)
    days[90:] += LATE + 10
    p = pair(a, b, days)
    out = p.exits(5)
    assert out[50] == 55
    assert out[88] == 89  # the next price comes too late: the last one before
    assert out[89] == 89 and p.moves(5)[89] == 0  # none at all
    assert out[97] == 99
    assert np.abs(p.moves(20)).max() <= MOST


def test_cases_of_a_pair_do_not_overlap():
    p = pair(*walk(500))
    for hold in classes.HOLDS:
        e, _ = p.cases(hold)
        assert len(e) > 5 and (np.diff(e) > hold).all()


def test_displaced_signals_keep_nothing():
    prices = book_of()
    d, parts = cell(pairs(prices), 5)
    means = displaced(parts, 2000)
    assert abs(means.mean()) < 4 * means.std() / np.sqrt(2000) + 5e-4
    assert d.height == sum(len(e) for e, *_ in parts)


def test_the_test_says_no_without_an_effect_and_yes_with_one():
    prices = book_of()
    real = pairs(prices)

    def share(back, maps):
        out = []
        for seed in range(maps):
            book = made_up(real, prices, np.random.default_rng(seed), back)
            out.append({h: classes.test(*cell(book, h), 300) for h in classes.HOLDS})
        return out

    assert summary(share(0.0, 40))["any"] <= 0.15
    found = share(0.1, 5)
    assert all(m[5]["p"] < 0.05 and m[5]["mean"] > 0 for m in found)


def test_the_error_does_not_show_the_mean():
    d, parts = cell(pairs(book_of()), 5)
    moved = d.with_columns(pl.col("d") + 0.05)
    a, b = classes.errors(d, parts, 500), classes.errors(moved, parts, 500)
    assert a["months"] == pytest.approx(b["months"]) and a["displaced"] == b["displaced"]


def test_the_two_legs_add_up_to_the_gain():
    prices = book_of()
    book = pairs(prices)
    d = classes.legs(cell(book, classes.REGISTERED)[0], prices, book).drop_nulls("cheap")
    assert d.height > 50
    np.testing.assert_allclose(d["cheap"] + d["dear"], d["d"], atol=1e-12)


def test_the_map_answers_yes_with_a_return_and_no_without_it(monkeypatch):
    prices = book_of()
    names = [s for k in list(PAIRS)[:12] for s in PAIRS[k][2:] if s]
    table = pl.DataFrame({"symbol": names, "quoted": 1e-4, "volume": 1e6, "untraded": 0.0})
    monkeypatch.setattr(classes, "quotes", lambda: table)
    # without a quote the cost is an estimate from the prices, which here have returns of their own
    monkeypatch.setattr(classes, "spreads", lambda _: pl.DataFrame(
        {"company": list(PAIRS), "spread": 1e-4}))  # fmt: skip

    def run(back):
        return classes.evaluate(
            prices, made_up(pairs(prices), prices, np.random.default_rng(3), back), 500
        )

    yes, no = run(0.1), run(0.0)
    assert yes["all"] and all(isinstance(v, bool) for v in yes["answers"].values())
    assert not no["answers"]["found"] and not no["all"]
    assert yes["described"]["all"]["month"]["effect"] == pytest.approx(yes["mean"])


@pytest.mark.parametrize(
    "past",
    [[], [("H30.random", {"passed": False})], [("H30.random", {"passed": True}), ("H30", {})]],
)
def test_h30_needs_its_validation_and_runs_once(past, monkeypatch):
    past = [{"hypothesis": h, "results": r} for h, r in past]
    monkeypatch.setattr(classes.registry, "records", lambda: past)
    monkeypatch.setattr(classes, "market", lambda: pytest.fail("it read the prices"))
    with pytest.raises(SystemExit):
        classes.h30()
