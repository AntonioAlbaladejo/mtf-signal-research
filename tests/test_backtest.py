from datetime import UTC, datetime, timedelta

import numpy as np
import polars as pl
import pytest

from src import backtest, costs
from src.backtest import (
    daily,
    exit_policies,
    scale_out,
    simulate,
    size,
    trail_bars,
    walk,
    whole,
)
from src.bars import SUMS, resample
from src.indicators import atr
from tests.causality import assert_causal

T0 = datetime(2024, 1, 1, tzinfo=UTC)


def path(bars: list[tuple[float, float, float, float]]) -> pl.DataFrame:
    """1m bars (open, high, low, volume) from T0 on."""
    return pl.DataFrame(
        [(T0 + timedelta(minutes=i), *b) for i, b in enumerate(bars)],
        schema=["open_time", "open", "high", "low", "volume"],
        orient="row",
    )


def trade(direction: int = 1, stop: float = 0.02, target: float | None = 0.02, hold: int = 5):
    return pl.DataFrame(
        {"time": [T0], "direction": [direction], "stop": [stop], "target": [target], "hold": [hold]}
    )


def outcome(t: pl.DataFrame, bars: pl.DataFrame) -> tuple:
    r = walk(t, bars).row(0, named=True)
    return r["exit"], r["reason"], r["exit_time"] - T0 if r["exit_time"] else None


FLAT = (100.0, 100.5, 99.5, 1.0)


def test_target_stop_and_time_exits():
    assert outcome(trade(), path([FLAT, (100, 102.5, 100, 1)] + [FLAT] * 5)) == (
        102.0,
        "target",
        timedelta(minutes=1),
    )
    assert outcome(trade(), path([FLAT, (100, 100, 97, 1)] + [FLAT] * 5)) == (
        98.0,
        "stop",
        timedelta(minutes=1),
    )
    assert outcome(trade(), path([FLAT] * 7)) == (100.0, "time", timedelta(minutes=5))


def test_short_mirrors_long():
    assert outcome(trade(-1), path([FLAT, (100, 100, 97, 1)] + [FLAT] * 5))[:2] == (98.0, "target")


def test_stop_and_target_in_the_same_minute_counts_as_the_stop():
    assert outcome(trade(), path([FLAT, (100, 103, 97, 1)] + [FLAT] * 5))[:2] == (98.0, "stop")


def test_untraded_bars_neither_enter_nor_stop_and_gaps_fill_at_the_open():
    outage = (100.0, 100.0, 100.0, 0.0)
    bars = path([outage, FLAT, outage, (95, 96, 94, 0.0), (95, 96, 94, 1)] + [FLAT] * 5)
    r = walk(trade(), bars).row(0, named=True)
    assert r["entry_time"] - T0 == timedelta(minutes=1)  # first traded open
    assert (r["exit"], r["reason"], r["exit_time"] - T0) == (95.0, "stop", timedelta(minutes=4))


def test_no_target_and_running_past_the_data():
    assert outcome(trade(target=None), path([FLAT, (100, 150, 100, 1)] + [FLAT] * 5))[1] == "time"
    assert walk(trade(hold=60), path([FLAT] * 7))["exit_time"].null_count() == 1


@pytest.mark.parametrize("direction, expected", [(1, 0.02), (-1, -0.02)])
def test_one_rally_is_a_target_for_a_long_and_a_stop_for_a_short(direction, expected):
    r = walk(trade(direction), path([FLAT, (100, 103, 99.9, 1)] + [FLAT] * 5)).row(0, named=True)
    assert direction * (r["exit"] / r["entry"] - 1) == pytest.approx(expected)


# The trailing tests decide at T0 and use 2-minute trail bars, so the first one closes at minute 2.


def trail(bars: list[tuple], every: int = 2, start: int = 0) -> pl.DataFrame:
    """Trail bars (high, low, atr, swing_low, swing_high) of `every` minutes from `start` on."""
    at = [T0 + timedelta(minutes=start + every * i) for i in range(len(bars) + 1)]
    return pl.DataFrame(
        [(a, b, *x) for a, b, x in zip(at[:-1], at[1:], bars, strict=True)],
        schema=["open_time", "time", "high", "low", "atr", "swing_low", "swing_high"],
        schema_overrides={"swing_low": pl.Float64, "swing_high": pl.Float64},
        orient="row",
    )


def exits(t: pl.DataFrame, bars: pl.DataFrame, by: pl.DataFrame | None = None) -> tuple:
    r = walk(t, bars, by).row(0, named=True)
    return r["exit"], r["reason"], (r["exit_time"] - T0) // timedelta(minutes=1)


def test_atr_trail_moves_at_the_close_of_a_bar_and_never_back():
    t = trade(target=None, hold=8).with_columns(trail_atr=pl.lit(2.0))
    # The first bar's high of 104 puts the stop at 102 from minute 2 on. The low of 101 in minute
    # 1 comes too early; the wider ATR of the second bar (stop at 94) does not loosen it.
    rise = [FLAT, (103, 104, 101, 1), (103, 103.5, 102.5, 1), (103, 103.5, 102.5, 1)]
    bars = path(rise + [(103, 103, 101, 1)] + [FLAT] * 5)
    by = trail([(104, 99.5, 1, None, None), (103.5, 102.5, 5, None, None)])
    assert exits(t, bars, by) == (102, "trail", 4)


def test_atr_trail_ignores_the_range_of_the_bar_in_progress_at_the_entry():
    t = trade(target=None, hold=5).with_columns(trail_atr=pl.lit(2.0))
    by = trail([(120, 99, 1, None, None), (100.5, 99.5, 1, None, None)], start=-1)
    assert exits(t, path([FLAT] * 8), by) == (100, "time", 5)  # 98.5 at best, never 118


def test_swing_trail_waits_for_a_confirmation_after_the_entry():
    t = trade(target=None, hold=8).with_columns(trail_swing=True)
    bars = path([FLAT] * 4 + [(100, 100.5, 99, 1)] + [FLAT] * 6)
    confirmed_before = trail([(100.5, 99.5, 1, 99.8, None)], start=-2)
    assert exits(t, bars, confirmed_before) == (100, "time", 8)
    # the bar that closes at minute 4 confirms a low at 99.2, in force from that minute
    by = trail([(100.5, 99.5, 1, None, 100.4), (100.5, 99.5, 1, 99.2, None)])
    assert exits(t, bars, by) == (99.2, "trail", 4)


def test_trails_mirror_for_shorts():
    t = trade(-1, target=None, hold=8)
    fall = path([FLAT, (97, 97, 96, 1), (97, 97.5, 96.5, 1), (97, 98.5, 97, 1)] + [FLAT] * 6)
    by = trail([(100.5, 96, 1, None, None)])
    assert exits(t.with_columns(trail_atr=pl.lit(2.0)), fall, by) == (98, "trail", 3)
    by = trail([(100.5, 96, 1, None, 98.2)])
    assert exits(t.with_columns(trail_swing=True), fall, by) == (98.2, "trail", 3)


def test_a_gap_through_a_moved_stop_fills_at_the_next_traded_open():
    t = trade(target=None, hold=8).with_columns(trail_atr=pl.lit(2.0))
    outage = (103.0, 103.0, 103.0, 0.0)
    bars = path([FLAT, (103, 104, 103, 1), outage, outage, (99, 99.5, 98.5, 1)] + [FLAT] * 6)
    assert exits(t, bars, trail([(104, 99.5, 1, None, None)])) == (99, "trail", 4)


def test_breakeven_applies_from_the_minute_after_its_trigger():
    t = trade(target=0.04, hold=8).with_columns(breakeven=pl.lit(0.02))
    # minute 1 reaches the trigger and also trades below the entry: the order is unknown, no exit
    bars = path([FLAT, (100, 102, 99, 1), (101, 101, 100.5, 1), (100.5, 101, 99, 1)] + [FLAT] * 6)
    assert exits(t, bars) == (100, "trail", 3)


def test_moved_stop_and_target_in_the_same_minute_count_as_the_stop():
    t = trade(target=0.04, hold=8).with_columns(breakeven=pl.lit(0.02))
    bars = path([FLAT, (100, 102, 100, 1), (101, 105, 99, 1)] + [FLAT] * 7)
    assert exits(t, bars) == (100, "trail", 2)


def legs_of(bars: list[tuple], legs=((0.5, 1.0), (0.5, 2.0))) -> list[tuple]:
    r = walk(scale_out(trade(target=None, hold=8), list(legs)), path(bars))
    return [(round(x["exit"], 9), x["reason"]) for x in r.iter_rows(named=True)]


def test_partial_exits_share_the_stop():
    up, crash = (100, 102.5, 100, 1), (100, 100, 97, 1)
    assert legs_of([FLAT, up, crash] + [FLAT] * 7) == [(102, "target"), (98, "stop")]
    assert legs_of([FLAT, (100, 102.5, 97, 1)] + [FLAT] * 8) == [(98, "stop"), (98, "stop")]
    assert legs_of([FLAT, (100, 105, 100, 1)] + [FLAT] * 8) == [(102, "target"), (104, "target")]
    with pytest.raises(ValueError):
        scale_out(trade(), [(0.5, 1.0)])


def test_each_partial_pays_its_own_costs(monkeypatch):
    """Through simulate(): slippage of each leg's exit minute, funding only while it is open."""
    m1 = path([FLAT, (100, 102.5, 100, 1), FLAT, (100, 100, 97, 1)] + [FLAT] * 7)
    m1 = m1.with_columns(symbol=pl.lit("BTCUSDT"))
    paid = pl.DataFrame({"symbol": ["BTCUSDT"], "time": [T0], "funding_rate": [0.0]})
    monkeypatch.setattr(backtest, "scan", lambda k, *_: (paid if "fund" in k else m1).lazy())
    monkeypatch.setattr(backtest.pl, "read_parquet", lambda _: None)
    monkeypatch.setattr(costs, "hourly", lambda: None)
    monkeypatch.setattr(costs, "at_minute", lambda *_: None)
    minute = (pl.col("time") - T0).dt.total_minutes()  # 1 bp at the entry, more later
    monkeypatch.setattr(
        costs, "slippage", lambda fills, *_: fills.select((1 + minute) / 1e4).to_series()
    )
    held = (pl.col("exit_time") - pl.col("entry_time")).dt.total_minutes()
    monkeypatch.setattr(costs, "funding", lambda w, *_: w.select(held / 1e5).to_series())
    t = trade(target=None, hold=8).with_columns(symbol=pl.lit("BTCUSDT"))
    r = whole(simulate(scale_out(t, [(0.25, 1.0), (0.75, None)])), ["trade"]).row(0, named=True)
    assert r["gross"] == pytest.approx(0.25 * 0.02 - 0.75 * 0.02)
    assert r["fees"] == pytest.approx(2 * costs.TAKER)  # the entry once, the exits once in total
    assert r["slippage"] == pytest.approx((1 + 0.25 * 2 + 0.75 * 4) / 1e4)
    assert r["funding"] == pytest.approx((0.25 * 1 + 0.75 * 3) / 1e5)
    assert r["net"] == pytest.approx(r["gross"] - r["fees"] - r["slippage"] - r["funding"])
    assert r["exit_time"] == T0 + timedelta(minutes=3)


def random_walk(n: int, seed: int, steps: int = 60, sigma: float = 0.001) -> pl.DataFrame:
    """1m bars of a driftless price: a martingale, on which no exit policy can earn anything."""
    rng = np.random.default_rng(seed)
    x = rng.normal(-(sigma**2) / steps / 2, sigma / steps**0.5, (n, steps)).cumsum()
    p = 100 * np.exp(np.r_[0.0, x])
    inside = np.column_stack([p[:-1].reshape(n, steps), p[steps::steps]])  # with both ends
    return pl.DataFrame(
        {
            "symbol": "X",
            "open_time": [T0 + timedelta(minutes=i) for i in range(n)],
            "open": inside[:, 0],
            "high": inside.max(axis=1),
            "low": inside.min(axis=1),
            "close": inside[:, -1],
            **{c: np.ones(n) for c in SUMS},
        }
    )


def entries(m1: pl.DataFrame, n: int, seed: int = 0) -> pl.DataFrame:
    """Random entries at 15m closes, with the 2-ATR stop of the 15m trail bars."""
    rng = np.random.default_rng(seed)
    bars = resample(m1, "15m").with_columns(pct=atr(14).over("symbol") / pl.col("close"))
    bars = bars.drop_nulls("pct").head(-300)
    pick = bars[rng.choice(bars.height, size=n, replace=False)]
    side = pl.Series(rng.choice([-1, 1], size=n))
    return pick.select("symbol", "time", direction=side, stop=2 * pl.col("pct"))


def test_exits_do_not_depend_on_later_data():
    m1 = random_walk(20_000, seed=1)
    trades = exit_policies(entries(m1, 200)).with_columns(hold=pl.lit(300))

    def run(bars: pl.DataFrame) -> pl.DataFrame:
        return walk(trades, bars, trail_bars(resample(bars, "15m"), 2)).with_row_index("i")

    full = run(m1)
    assert {"stop", "target", "trail", "time"} == set(full["reason"])
    rng = np.random.default_rng(0)
    for minute in (5_000, 10_007, 14_992):
        cut = T0 + timedelta(minutes=minute)
        noise = pl.Series(rng.uniform(0.5, 1.5, m1.height))
        later = pl.col("open_time") >= cut
        scrambled = m1.with_columns(
            pl.when(later).then(pl.col(c) * noise).otherwise(pl.col(c))
            for c in ("open", "high", "low", "close")
        )
        closed = pl.col("exit_time") < cut
        assert run(scrambled).filter(closed).equals(full.filter(closed))


def test_trail_bars_are_causal():
    bars = resample(random_walk(20_000, seed=1), "15m")
    assert trail_bars(bars, 2)["swing_low"].count() > 50  # the check must see pivots
    assert_causal(lambda b: trail_bars(b, 2), bars, ["atr", "swing_low", "swing_high"], cuts=20)


def test_no_policy_earns_on_a_driftless_price():
    parts = []
    for seed in range(24):
        m1 = random_walk(40_000, seed=seed)
        legs = walk(exit_policies(entries(m1, 500, seed)), m1, trail_bars(resample(m1, "15m"), 2))
        gross = pl.col("direction") * (pl.col("exit") / pl.col("entry") - 1) / pl.col("stop")
        parts.append(
            legs.with_columns(r=gross * pl.col("weight"), day=pl.col("time").dt.date(), seed=seed)
            .group_by("policy", "seed", "day")
            .agg(pl.col("r").sum(), n=pl.col("weight").sum())
        )
    for (policy,), g in pl.concat(parts).group_by("policy"):
        mean = g["r"].sum() / g["n"].sum()  # clustered by day: overlapping trades share the path
        error = ((g["r"] - mean * g["n"]) ** 2).sum() ** 0.5 / g["n"].sum()
        assert abs(mean) < 3 * error, (policy, mean, error)
        assert error < 0.04, (policy, error)  # in units of the stop: the check has power


def sized(rows: list[tuple], cap: float) -> list[float]:
    """Sizes at 1 % risk of (entry minute, exit minute, stop, weight)."""
    at = [[T0 + timedelta(minutes=r[i]) for r in rows] for i in (0, 1)]
    r = {"entry_time": at[0], "exit_time": at[1], "stop": [r[2] for r in rows]}
    r = pl.DataFrame(r | {"weight": [r[3] for r in rows]})
    return size(r, cap, risk=0.01)["size"].to_list()


def test_fixed_risk_sizes_within_the_leverage_cap():
    assert sized([(0, 5, 0.02, 1.0), (1, 5, 0.005, 1.0)], 3) == pytest.approx([0.5, 2.0])
    assert sized([(0, 5, 0.002, 1.0)], 3) == pytest.approx([3.0])  # a tight stop hits the cap
    # the second trade gets what the first leaves, and the third everything once both are out
    rows = [(0, 5, 0.005, 1.0), (1, 5, 0.005, 1.0), (5, 9, 0.005, 1.0), (6, 9, 0.005, 1.0)]
    assert sized(rows, 3) == pytest.approx([2, 1, 0, 2])
    # simultaneous entries share pro rata; a closed leg frees its share
    assert sized([(0, 5, 0.005, 1.0), (0, 5, 0.01, 1.0)], 1.5) == pytest.approx([1.0, 0.5])
    legs = [(0, 2, 0.005, 0.5), (0, 9, 0.005, 0.5), (3, 9, 0.005, 1.0)]
    assert sized(legs, 2) == pytest.approx([1, 1, 1])


def test_daily_books_each_exit_at_its_size():
    r = pl.DataFrame(
        {
            "exit_time": [T0, T0 + timedelta(days=2), T0 + timedelta(days=2)],
            "size": [2.0, 1.0, 0.5],
            "net": [0.01, -0.01, 0.04],
        }
    )
    assert daily(r).tolist() == pytest.approx([0.02, 0.0, 0.01])
