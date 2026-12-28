from datetime import UTC, date, datetime

import numpy as np
import polars as pl
import pytest

from src import taught_map
from src.stats import fdr
from src.taught import Bars, Market, group, simulate
from src.taught_map import SPAN, Sums, alone, estimate, noise, offsets, one_side, p_value
from src.taught_rules import RULES, Rule, Signal, common_entry, once, up, within

SAMPLE = {"currencies": "EURUSD", "crypto": "BTCUSDT", "indices": "NSXUSD", "metals": "XAUUSD"}


def walk(symbol: str, days: int, seed: int = 0) -> pl.DataFrame:
    """Minutes of a random walk with bursts, from March 2012, or 2021 in crypto."""
    rng, n = np.random.default_rng(seed), days * 1440
    size = 3e-4 * np.repeat(rng.choice([0.5, 1, 3], n // 60), 60)
    close = np.exp(np.cumsum(rng.normal(0, 1, n) * size))
    opened = np.r_[1, close[:-1]]
    wick = np.abs(rng.normal(0, 1, (2, n))) * size / 2
    start = datetime(2021 if group(symbol) == "crypto" else 2012, 3, 1, tzinfo=UTC)
    time = pl.Series(np.arange(n) * 60_000 + int(start.timestamp() * 1000))
    time = time.cast(pl.Datetime("ms", "UTC"))
    # fmt: off
    out = pl.DataFrame({"symbol": [symbol] * n, "open_time": time, "open": opened,
                        "high": np.maximum(opened, close) * (1 + wick[0]),
                        "low": np.minimum(opened, close) * (1 - wick[1]), "close": close})
    # fmt: on
    out = out.with_columns(time=pl.col("open_time").dt.offset_by("1m"))
    return out.with_columns(volume=pl.Series(rng.exponential(1, n)))


def market(symbol: str, m1: pl.DataFrame) -> Market:
    m = Market(symbol, m1 if group(symbol) == "crypto" else m1.drop("volume"))
    noise = walk(symbol, m1.height // 1440, seed=9).with_columns(m1["open_time"], m1["time"])
    m.other = lambda s: Market(symbol, noise.drop("volume"))  # another market, never scrambled
    return m


def scrambled(m1: pl.DataFrame, cut) -> pl.DataFrame:
    factor = pl.Series(np.random.default_rng(1).uniform(0.7, 1.4, m1.height))
    later = pl.col("open_time") >= cut
    names = ["open", "high", "low", "close", "volume"]
    return m1.with_columns(
        pl.when(later).then(pl.col(c) * factor).otherwise(pl.col(c)) for c in names
    )


def symbol_of(rule: Rule) -> str:
    return next((w for w in rule.where if w not in SAMPLE), None) or SAMPLE[rule.where[0]]


BY_SYMBOL = {}
for _name, _rule in RULES.items():
    BY_SYMBOL.setdefault(symbol_of(_rule), []).append(_name)


@pytest.mark.parametrize("symbol", [s for s in BY_SYMBOL if s != "US"])
def test_no_rule_reads_the_future(symbol, monkeypatch):
    """Everything after a cut changes; what each rule said until then does not."""
    days = pl.date_range(date(2010, 1, 1), date(2013, 1, 1), "1d", eager=True)
    rate = pl.Series(np.random.default_rng(2).normal(0, 0.05, len(days))).cum_sum()
    yields = pl.DataFrame({"date": days, "rate": rate})
    monkeypatch.setattr("src.taught_rules.breakeven", lambda: yields)
    m1 = walk(symbol, 100)
    cut = m1["open_time"][80 * 1440 + 17 * 60]
    a, b = market(symbol, m1), market(symbol, scrambled(m1, cut))
    seen = 0
    with np.errstate(all="ignore"):
        for name in BY_SYMBOL[symbol]:
            rule = RULES[name]
            for side in rule.sides:
                (x, p), (_, q) = rule.fn(a, side), rule.fn(b, side)
                past = x.time <= cut.timestamp() * 1000
                np.testing.assert_array_equal(p.at[past], q.at[past], err_msg=name)
                at = np.flatnonzero(p.at & past)
                seen += len(at)
                for field in ("stop", "goal", "keep"):
                    if getattr(p, field) is not None:
                        one, two = getattr(p, field)[at], getattr(q, field)[at]
                        np.testing.assert_allclose(one, two, rtol=1e-7, err_msg=f"{name} {field}")
                if p.out is not None:
                    np.testing.assert_array_equal(p.out[past], q.out[past], err_msg=name)
    if len(BY_SYMBOL[symbol]) > 3:
        assert seen > 100


def test_stock_rules_do_not_read_the_future(monkeypatch):
    days = pl.date_range(datetime(1950, 1, 2), datetime(1960, 1, 1), "1d", eager=True)
    gains = np.random.default_rng(0).normal(0, 0.01, len(days))
    table = pl.DataFrame({"date": days, "mkt_rf": gains})
    monkeypatch.setattr("src.indices.research", lambda: table)
    a = Market("US")
    later = np.r_[gains[:3000], -gains[3000:]]
    monkeypatch.setattr("src.indices.research", lambda: table.with_columns(mkt_rf=pl.Series(later)))
    b = Market("US")
    with np.errstate(all="ignore"):
        for name in BY_SYMBOL["US"] + ["moon"]:
            for side in RULES[name].sides:
                (x, p), (_, q) = RULES[name].fn(a, side), RULES[name].fn(b, side)
                past = x.time <= a.bars("1d").time[2999]
                np.testing.assert_array_equal(p.at[past], q.at[past], err_msg=name)


def bars(rows, side=1):
    o, h, low, c = np.array(rows, float).T
    t = np.arange(len(o)) * 3_600_000
    raw = {"open": o, "high": h, "low": low, "close": c, "start": t, "time": t + 3_600_000}
    return Bars(raw, side)


def run(x, goal=0.02, end=4, **options):
    r, held, _ = simulate(
        x, np.array([0]), np.array([0.01]), np.array([goal]), np.array([end]), **options
    )
    return round(float(r[0]), 6), int(held[0])


def test_stop_objective_and_limit():
    flat = [100, 100.5, 99.5, 100]
    assert run(bars([flat, flat, [100, 100.5, 98, 99], flat, flat])) == (-1, 1)
    assert run(bars([flat, flat, [100, 103, 99.5, 103], flat, flat])) == (2, 1)
    assert run(bars([flat, flat, flat, flat, [100.5] * 4])) == (0.5, 3)
    assert run(bars([flat, flat, [97, 97, 96, 97], flat, flat])) == (
        -3,
        1,
    )  # a gap fills at the open
    assert run(bars([flat, flat, [97, 97, 96, 97], flat, flat]), live=False) == (0, 3)


def test_a_short_mirrors_a_long():
    flat = [100, 100.5, 99.5, 100]
    assert run(bars([flat, flat, [100, 102, 99.5, 101], flat, flat], -1)) == (-1, 1)
    assert run(bars([flat, flat, [100, 100.5, 97, 98], flat, flat], -1)) == (2, 1)


def test_minutes_decide_a_bar_with_both_limits():
    flat = [100, 100.5, 99.5, 100]
    x = bars([flat, [100, 103, 98, 100], flat, flat, flat])

    def minutes(first, second):
        rows = [first, second]
        o, h, low, c = np.array(rows, float).T
        t = 3_600_000 + np.arange(2) * 60_000
        return Bars({"open": o, "high": h, "low": low, "close": c, "start": t, "time": t + 60_000})

    rise, fall = [100, 103, 100, 100], [100, 100, 98, 100]
    assert run(x, m1=minutes(rise, fall)) == (2, 0)
    assert run(x, m1=minutes(fall, rise)) == (-1, 0)
    assert run(x) == (-1, 0)  # without minutes, the worst


def test_the_stop_goes_to_the_entry():
    flat = [100, 100.5, 99.8, 100]
    x = bars([flat, flat, [100, 101.2, 100, 101], [101, 101, 98, 99], flat])
    assert run(x, even=1.0) == (0, 2)
    assert run(x) == (-1, 2)


def test_helpers():
    a = np.array([0, 2, 3, 1, 4.0])
    assert up(a, 1.5).tolist() == [False, True, False, False, True]
    assert within(np.array([1, 0, 0, 0, 1], bool), 2).tolist() == [True, True, False, False, True]
    assert once(np.array([1, 1, 0, 1], bool), np.array([1, 1, 2, 2])).tolist() == [
        True,
        False,
        False,
        True,
    ]
    assert alone(np.array([1, 2, 5, 6]), np.array([4, 1, 0, 9])).tolist() == [0, 2, 3]


def test_a_filter_is_the_difference_between_its_two_sides():
    g = pl.DataFrame({"month": [0, 1, 0, 1], "keep": [True, True, False, False],
                      "s": [2.0, 4, 1, 1], "n": [2, 2, 2, 2]})  # fmt: skip
    est, error, months = estimate(g)
    assert est == pytest.approx(1.5 - 0.5) and months == 2 and error > 0


def test_a_market_with_a_short_history_is_no_problem(monkeypatch):
    monkeypatch.setattr(Market, "allowed", lambda self, x, limit: np.ones(x.n, bool))
    monkeypatch.setattr(Market, "cost", 1e-3)
    m = market("BTCUSDT", walk("BTCUSDT", 5))
    with np.errstate(all="ignore"):
        for name in BY_SYMBOL["BTCUSDT"]:
            for side in RULES[name].sides:
                one_side(m, RULES[name], side, False, Sums())


def test_random_moments_keep_the_hour():
    for name in SPAN:
        first, length, moves = offsets(name)
        assert (moves % 86_400_000 == 0).all() and len(moves) == taught_map.MAPS
        assert length > 0 and first == offsets(name)[0]


def planted(gain: float) -> dict:
    """One market in which a rule fires every day at 12:00 and price then moves by `gain` stops."""
    m1 = walk("EURUSD", 500, seed=3)
    minute = np.arange(m1.height) % 1440
    drift = np.where((minute >= 720) & (minute < 780), gain * 0.01 / 60, 0)
    drift *= np.random.default_rng(5).random(500).repeat(1440) < 0.3
    fired = pl.Series(drift != 0)
    lift = np.exp(np.cumsum(drift))
    m1 = m1.with_columns(
        pl.col("high", "low", "close") * lift, open=pl.col("open") * np.r_[1, lift[:-1]]
    )
    m1 = m1.with_columns(
        high=pl.max_horizontal("open", "high"), low=pl.min_horizontal("open", "low")
    )
    days = set((np.flatnonzero(fired.to_numpy()) // 1440).tolist())
    start = m1["open_time"][0].timestamp() * 1000

    def fn(m, side):
        x = m.bars("1h", side)
        day, hour = divmod((x.time - start) / 3_600_000, 24)
        at = (hour == 12) & np.isin(day, list(days))
        return x, Signal(at, 0.01 * np.abs(x.c), None)

    sums, m = Sums(), market("EURUSD", m1)
    e = one_side(m, Rule(fn, limit=1, sides=(1,), live=False), 1, True, sums)
    return {"d": (e["r"] - e["base"]).mean(), "n": len(e)}


def test_a_planted_effect_is_recovered(monkeypatch):
    span = (
        datetime(2012, 3, 1, tzinfo=UTC),
        SPAN["currencies"][1],
        datetime(2013, 7, 10, tzinfo=UTC),
    )
    monkeypatch.setitem(taught_map.SPAN, "currencies", span)
    found = planted(1.0)
    assert found["n"] > 100 and found["d"] == pytest.approx(
        0.7, abs=0.12
    )  # 30 % of controls have it


def test_random_maps_without_effect_are_not_discoveries():
    rng = np.random.default_rng(0)
    rows = pl.DataFrame({"cell": "x", "family": "entry", "map": np.repeat(np.arange(200), 60),
                         "month": np.tile(np.arange(60), 200), "keep": True,
                         "s": rng.normal(0, 3, 12_000), "n": 9})  # fmt: skip
    v = noise(rows)["x", "entry"]
    one = rows.filter(pl.col("map") == 0)
    assert v["p"][0] <= p_value(estimate(one)[0], estimate(one)[1], 60) + 0.2
    assert v["rejected"] < 0.1 and v["sd"] == pytest.approx(3 / 9 / 60**0.5, rel=0.2)
    assert not any(fdr([0.5, 0.2]))


def test_every_exit_starts_from_the_same_entry():
    m = market("EURUSD", walk("EURUSD", 60))
    with np.errstate(all="ignore"):
        x, s = common_entry(m, 1)
    assert s.at.sum() > 10 and np.nanmax(np.abs(s.goal / s.stop - 2)) < 1e-9
