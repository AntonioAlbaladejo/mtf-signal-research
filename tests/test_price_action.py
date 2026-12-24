from datetime import timedelta

import numpy as np
import polars as pl
import pytest

from src.bars import resample
from src.price_action import (
    SETUPS,
    context,
    mirrored,
    node,
    pullback,
    retest,
    signals,
    structure,
    trades,
    trap,
)
from tests.causality import assert_causal
from tests.test_bars import T0, walk


def chart(closes: list[float], **known: float) -> dict:
    """15m bars half a point around each close, with the higher-timeframe context held constant."""
    c = np.array(closes, dtype=float)
    b = {"open": c.copy(), "high": c + 0.5, "low": c - 0.5, "close": c,
         "volume": np.ones(len(c)), "atr": np.ones(len(c))}  # fmt: skip
    base = {"atr_1h": 2.0, "atr_4h": 4.0, "close_4h": 0.0, "trend_1d": 1.0, "trend_4h": 1.0}
    return b | {k: np.full(len(c), v, float) for k, v in (base | known).items()}


def swing(b: dict, name: str, tf: str, bar: int, price: float, known_from: int) -> None:
    """A swing at `bar` that exists from the close of `known_from` on."""
    n = len(b["close"])
    at, level = b.setdefault(f"{name}_at_{tf}", np.full(n, -1)), b.setdefault(
        f"{name}_{tf}", np.full(n, np.nan)
    )  # fmt: skip
    at[known_from:], level[known_from:] = bar, price


def uptrend_pullback() -> dict:
    # up from 100 to 120, down to 108, then a bounce, a dip and a close above the bounce's high
    closes = [*range(100, 121, 2), 117, 114, 111, 108, 110, 109, 112, 113]
    b = chart(closes)
    b["volume"][7] = 50  # most of the impulse traded around 114
    swing(b, "low", "4h", 0, 99.5, 4)
    swing(b, "high", "15m", 15, 110.5, 16)  # the bounce, confirmed one bar later
    return b


def test_pullback_enters_on_the_first_close_above_a_swing_made_during_it():
    ((t, stop, objective, origin, low, high, level),) = pullback(uptrend_pullback())
    assert t == 17 and (origin, low, high, objective) == (0, 99.5, 120.5, 120.5)
    assert stop == 107.5 - 0.25 * 2  # beyond the pullback's low by a quarter of the 1h ATR
    assert level <= 110  # never above the middle of the impulse


@pytest.mark.parametrize("change", [{"trend_4h": 0}, {"trend_1d": -1}, {"atr_4h": 8}])
def test_pullback_needs_the_trend_and_a_large_impulse(change):
    b = uptrend_pullback()
    b |= {k: np.full(len(b["close"]), float(v)) for k, v in change.items()}
    assert not pullback(b)


def test_pullback_ignores_swings_older_than_the_top_and_dies_below_the_low():
    b = uptrend_pullback()
    b["high_at_15m"][:] = 5
    assert not pullback(b)
    b = uptrend_pullback()
    b["low"][16] = 99
    assert not pullback(b)


def broken_level() -> dict:
    b = chart([100, 100, 104, 106, 107, 103, 101.5, 103])
    swing(b, "high", "4h", 0, 100.5, 1)
    b["close_4h"][:2], b["close_4h"][2:] = 99, 104
    b["open"][6], b["low"][6], b["high"][6] = 101.4, 100.2, 101.6  # a long lower wick on the level
    return b


def test_retest_enters_on_the_rejection_of_the_broken_level():
    ((t, stop, objective, *_, level),) = retest(broken_level())
    assert (t, level, stop) == (6, 100.5, 100.2 - 2)
    assert objective == pytest.approx(101.5 + 3 * (101.5 - 98.2))


def test_retest_needs_the_wick_the_trend_and_the_level_to_hold():
    b = broken_level()
    b["low"][6] = 101.3
    assert not retest(b)
    b = broken_level()
    b["trend_1d"][:] = 0
    assert not retest(b)
    b = broken_level()
    b["close_4h"][5:] = 100
    assert not retest(b)


def swept_range() -> dict:
    b = chart([100, 103, 106, 109, 106, 103, 100.2, 98, 99, 101], trend_4h=0.0, trend_1d=0.0)
    b["volume"][[2, 4]] = 50  # the range traded around 106
    swing(b, "low", "4h", 0, 99.5, 2)
    swing(b, "high", "4h", 3, 109.5, 5)
    return b


def test_trap_enters_on_the_close_back_inside_and_aims_at_the_volume_node():
    ((t, stop, objective, _, low, high, level),) = trap(swept_range())
    assert t == 9 and stop == 97.5 - 0.5 and (low, high) == (97.5, 109.5)
    assert objective == level and 105.5 <= level <= 106.5


def test_trap_skips_deep_sweeps_and_trends():
    b = swept_range()
    b["low"][7] = 95
    assert not trap(b)
    b = swept_range()
    b["trend_4h"][:] = 1
    assert not trap(b)


def test_shorts_mirror_longs():
    up = uptrend_pullback()
    down = chart(list(200 - up["close"]), trend_4h=-1.0, trend_1d=-1.0) | {"volume": up["volume"]}
    swing(down, "high", "4h", 0, 100.5, 4)
    swing(down, "low", "15m", 15, 89.5, 16)
    ((t, stop, objective, *_),) = pullback(mirrored(down))
    assert (t, -stop, -objective) == (17, 93, 79.5)


def test_node_is_the_row_with_the_most_volume():
    high, low = np.array([24.0, 10.0, 12.0]), np.array([0.0, 9.0, 12.0])
    assert node(high, low, np.array([24.0, 5.0, 1.0])) == 9.5


def test_structure_follows_the_last_two_highs_and_lows():
    # legs with higher highs and higher lows, then a fall through the last low
    legs = [100, 130, 110, 150, 125, 170, 145, 160, 90]
    closes = np.concatenate(
        [np.linspace(a, b, 20, endpoint=False) for a, b in zip(legs[:-1], legs[1:], strict=True)]
    )
    c = pl.Series(closes)
    times = [T0 + timedelta(hours=i) for i in range(len(c))]
    s = structure(pl.DataFrame({"symbol": "X", "time": times, "close": c, "high": c + 0.5,
                                "low": c - 0.5}))  # fmt: skip
    assert s["trend"][0] is None
    assert s["trend"][125] == 1  # 170 confirmed over 150, and 125 over 110
    last_low = s["low"][-1]
    assert s.filter(pl.col("close") < last_low)["trend"].to_list()[-1] != 1


def small_world() -> pl.DataFrame:
    # 15m bars made of five steps, so that candles have wicks
    step = timedelta(minutes=3)
    return pl.concat(
        [resample(walk(200_000, step, s, i), "15m") for i, s in enumerate(("AUSDT", "BUSDT"))]
    )


def test_signals_do_not_depend_on_the_future():
    m15 = small_world()

    def per_bar(b: pl.DataFrame) -> pl.DataFrame:
        higher = [resample(b, tf) for tf in ("1h", "4h", "1d")]
        s = signals(context(b, *higher)).unique(["setup", "symbol", "time"], keep="first")
        wide = s.pivot("setup", index=["symbol", "time"],
                       values=["direction", "stop", "objective", "level"])  # fmt: skip
        return b.join(wide, on=["symbol", "time"], how="left")

    columns = [f"{v}_{s}" for v in ("direction", "stop", "objective", "level") for s in SETUPS]
    seen = per_bar(m15).select(pl.col(columns).count()).row(0, named=True)
    assert min(seen.values()) > 5  # the check must see every setup
    assert_causal(per_bar, m15, columns)


def test_a_signal_is_the_same_when_the_data_ends_at_its_bar():
    # cutting at every signal catches a detector that peeks one bar ahead, which random cuts miss
    m15 = small_world().filter(pl.col("symbol") == "AUSDT")
    ctx = context(m15, *(resample(m15, tf) for tf in ("1h", "4h", "1d")))
    found = signals(ctx)
    assert found["setup"].n_unique() == 3
    for time in found["time"].unique():
        past = pl.col("time") <= time
        assert signals(ctx.filter(past)).equals(found.filter(past))


def test_each_setup_carries_its_own_management():
    found = pl.DataFrame({"setup": list(SETUPS), "stop": 0.02, "objective": [0.05, 0.06, 0.04]})
    legs = trades(found).select("setup", "weight", "target", "hold", "breakeven", "trail_swing")
    assert legs.rows() == [
        ("pullback", 0.5, 0.05, 7200, None, True),
        ("pullback", 0.5, None, 7200, None, True),
        ("retest", 0.5, 0.02, 4320, 0.02, None),
        ("retest", 0.5, 0.06, 4320, 0.02, None),
        ("trap", 1.0, 0.04, 2880, None, None),
    ]
