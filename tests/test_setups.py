from datetime import timedelta

import numpy as np
import polars as pl
import pytest

from src import setups
from src.bars import resample
from src.data import HOLDOUT_START
from src.price_action import MIN_STOP, context, signals
from src.setups import CONTROLS, OFFSETS, START, matched, returns, score, shifted, unfiltered
from tests.test_price_action import small_world

QUARTER = timedelta(minutes=15)


def closes(n: int = 4000, symbol: str = "A", every: int = 1) -> pl.DataFrame:
    """15m closes whose structure alternates between up, none and down."""
    i = np.arange(n)
    return pl.DataFrame(
        {"symbol": symbol, "time": [START + int(j) * every * QUARTER for j in i],
         "trend_4h": 1 - i // 10 % 3, "trend_1d": 1 - i // 10 % 3, "a": 0.01 + 0.01 * (i % 2)}
    ).cast({"time": pl.Datetime("ms", "UTC")})  # fmt: skip


def found(b: pl.DataFrame, rows: list[int], stop: float = 0.02) -> pl.DataFrame:
    s = b[rows].select("symbol", "time", direction="trend_4h")
    return s.with_row_index("signal").with_columns(
        pl.col("signal").cast(pl.Int64), stop=pl.lit(stop), objective=pl.lit(0.05)
    )


def test_the_baseline_spreads_over_the_background_with_the_same_stop_in_atrs():
    b = closes()
    e = matched(found(b, [0, 21]), b, "pullback").join(b, on=["symbol", "time"])
    assert e.group_by("signal").len()["len"].to_list() == [CONTROLS] * 2
    assert (e["trend_4h"] == e["direction"]).all() and e["direction"].n_unique() == 2
    first = e.filter(pl.col("signal") == 0)  # its own ATR is 0.01 of the price
    assert (first["stop"] / first["a"]).to_list() == pytest.approx([2] * CONTROLS)
    assert (first["objective"] / first["a"]).to_list() == pytest.approx([5] * CONTROLS)
    assert first["time"].max() - first["time"].min() > 0.95 * (b["time"][-1] - b["time"][0])
    assert set(matched(found(b, [0]), b, "pullback", free=True)["time"]) - set(first["time"])


def test_the_baseline_leaves_out_stops_that_are_too_near():
    b = closes()
    e = matched(found(b, [1], stop=0.01), b, "pullback").join(b, on=["symbol", "time"])
    assert e["stop"].min() >= MIN_STOP and e["a"].unique().to_list() == [0.02]


def test_the_pool_moves_every_date_by_the_same_offset():
    days = (HOLDOUT_START - START).days
    b = pl.concat([closes(days * 4, s, 24) for s in ("A", "B")])  # every 6 hours, all the period
    f = found(b, [0, 0, 1, 21, 5000])
    e = shifted(f, b, "pullback", seed=3).join(b, on=["symbol", "time"])
    assert e.height == f.height * OFFSETS
    assert e.unique(["k", "symbol", "time"]).height == e.height
    assert (e["trend_4h"] == e["direction"]).all() and e["symbol"].n_unique() == 2
    period = HOLDOUT_START - START
    for r in e.join(f.select("signal", at="time"), on="signal").iter_rows(named=True):
        late = (r["time"] - r["at"] - (r["k"] + 0.5) / OFFSETS * period) % period
        assert late < timedelta(days=6)  # the next closes with this background


def test_unfiltered_finds_the_registered_signals_and_more_without_seeing_the_future():
    m15 = small_world().filter(pl.col("symbol") == "AUSDT")
    ctx = context(m15, *(resample(m15, tf) for tf in ("1h", "4h", "1d")))
    kept = signals(ctx)
    for setup in ("pullback", "trap"):  # a retest's level may give its only signal earlier
        free = unfiltered(ctx, setup)
        mine = kept.filter(pl.col("setup") == setup)
        assert mine.join(free, on=["time", "direction"], how="anti").is_empty()
        assert free.height > mine.height > 0
    for setup in ("pullback", "retest", "trap"):
        free = unfiltered(ctx, setup)
        for time in free["time"].unique()[::5]:
            past = pl.col("time") <= time
            assert unfiltered(ctx.filter(past), setup).equals(free.filter(past))


def test_a_trade_is_booked_whole_on_the_day_of_its_last_exit():
    entry = START + timedelta(days=3)
    legs = pl.DataFrame(
        {"symbol": "A", "signal": 0, "weight": 0.5, "stop": 0.02, "direction": 1,
         "entry_time": entry, "exit_time": [entry + timedelta(hours=2), entry + timedelta(days=2)],
         "gross": [0.02, 0.05], "fees": 0.001, "slippage": 0.0, "funding": 0.0,
         "net": [0.019, 0.049]}
    ).with_columns(pl.col("entry_time", "exit_time").dt.cast_time_unit("ms"))  # fmt: skip
    r, _ = returns(legs)
    assert r.height == (HOLDOUT_START - START).days
    assert r["net"][5] == pytest.approx(0.005 * 0.034 / 0.02)
    assert (r["net"] != 0).sum() == 1
    assert r["traded"][5] == pytest.approx(2 * 0.005 / 0.02)


def test_the_excess_is_against_the_mean_of_the_signals_own_entries():
    k = [-1, 0, 1, -1, 0, 1]
    rows = pl.DataFrame({"symbol": "A", "signal": [0, 0, 0, 1, 1, 1], "k": k,
                         "r": [1.0, 0.0, 0.5, -1.0, 0.0, -1.0], "decided": START})  # fmt: skip
    assert sorted(score(rows)["excess"]) == [-0.5, 0.75]


def pool(drift: float) -> pl.DataFrame:
    rng, n = np.random.default_rng(0), 300
    out = []
    for k in range(OFFSETS):
        day = np.sort(rng.integers(0, (HOLDOUT_START - START).days - 5, n))
        out.append(pl.DataFrame({"signal": np.arange(n), "k": k, "symbol": "A", "direction": 1,
                                 "decided": [START + timedelta(days=int(d)) for d in day],
                                 "gross_r": rng.standard_normal(n) + drift}))  # fmt: skip
    return pl.concat(out).with_columns(
        exit_time=pl.col("decided") + timedelta(days=2), r=pl.col("gross_r") - 0.1
    )


def test_validation_passes_on_noise_and_fails_on_a_pool_that_earns():
    base = pl.DataFrame({"symbol": ["B"], "direction": [1], "r": [-0.1]})
    good = setups.validate(pool(0.0), base, seed=1, books=300)
    assert abs(good["gross_r"]) <= 2 * good["gross_r_se"]
    assert max(good["rejected"].values()) < 0.1  # 5 %, and 300 books
    assert good["excess_r"] == pytest.approx(good["net_r"] + 0.1)
    assert not setups.validate(pool(0.1), base, seed=1, books=5)["passed"]
