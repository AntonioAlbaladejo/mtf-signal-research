from datetime import timedelta

import numpy as np
import polars as pl
import pytest

from src.bars import resample
from src.levels import (
    APART,
    DAY,
    DRAWS,
    STRETCH,
    TYPES,
    arrays,
    bases,
    channels,
    comparable,
    controls,
    detect,
    impulse,
    pool,
    touches,
)
from tests.causality import assert_causal
from tests.test_bars import walk


def world(n: int = 14_000) -> pl.DataFrame:
    b = walk(n, timedelta(hours=1), seed=3)
    day = pl.col("open_time").dt.date()
    return b.with_columns(
        time=pl.col("open_time") + timedelta(hours=1), day=day, week=day.dt.truncate("1w"),
        hour=pl.col("open_time").dt.hour(), usable=pl.lit(True),
    )  # fmt: skip


def state(h1: pl.DataFrame) -> tuple[dict, dict]:
    return arrays(h1, resample(h1, "4h"), resample(h1, "1d"))


@pytest.fixture(scope="module")
def whole():
    h1 = world()
    x, d = state(h1)
    return h1, x, d, *detect(x, d)


def chart(closes: list[float]) -> dict:
    c = np.array(closes, float)
    return {"close": c, "high": c + 0.5, "low": c - 0.5, "atr": np.ones(len(c))}


def test_a_touch_needs_a_start_away_from_the_level_and_a_day_without_contact():
    closes = [104, 103, 102, 101, 100.2, 102, 100.3, *[103] * 30, 100.4, 98, *[97] * 30, 99.8]
    found = touches(chart(closes), 1, np.full(len(closes) - 1, 100.0))
    assert [(t, side, lag, number) for t, side, lag, _, number in found] == [
        (4, 1, 4, 1),  # down from 104, four bars after the level appears
        (37, 1, DAY, 2),  # the contact at bar 6 is too recent to count, and this one is not
        (69, -1, DAY, 3),  # from below: the same level is now a resistance
    ]
    assert found[0][3] == 4.0


def test_a_jump_over_the_level_is_a_contact_but_not_a_touch():
    closes = [104, 104, 97, 100]
    assert touches(chart(closes), 1, np.full(3, 100.0)) == []


def test_a_base_ends_when_price_leaves_it_and_counts_once_price_is_away():
    # six quiet days, a close just above the top, then one that is an ATR away
    close = np.array([100, 100, 101, 100, 101, 100, 101, 102, 104, 101.0])
    high, low, unit = close + 0.5, close - 0.5, np.ones(len(close))
    assert bases(high, low, close, unit) == [(1, 6, 99.5, 101.5, 8)]
    close[8] = 101.2  # back below the top before getting away
    assert bases(high, low, close, unit) == []
    assert bases(high, low, close, np.full(len(close), np.nan)) == []


def test_a_channel_needs_parallel_sides():
    pivots = [(0, -1, 2), (4, 1, 6), (10, -1, 12), (14, 1, 16)]
    low, high = np.zeros(20), np.zeros(20)
    low[[0, 10]], high[[4, 14]] = (100, 110), (109, 119)
    ((first, confirmed, sides),) = channels(high, low, pivots)
    assert (first, confirmed) == (0, 16)
    assert sides == [(-1, 100, 1), (1, 105, 1)]
    high[14] = 112  # the upper side flattens and the channel closes
    assert channels(high, low, pivots) == []


def test_retracement_is_measured_from_the_origin_of_the_daily_impulse():
    # up from 100 to 120 in 20 hours, and half of it back in 40
    x = chart([101, *np.linspace(100.5, 119.5, 21), *np.linspace(119, 110, 40)])
    d = {"at": np.array([24, 48, 72]), "pivots": [(0, -1, 0)]}
    retrace, pace = impulse(x, d, 61, 1, 110.0)
    assert retrace == pytest.approx(0.5)
    assert pace == pytest.approx(0.5 * 20 / 40)
    assert impulse(x, d, 61, -1, 110.0) == (None, None)  # no swing high is known


def test_every_type_appears_and_no_touch_is_repeated(whole):
    found = whole[3]
    assert set(found["type"]) == set(TYPES)
    assert not found.select("type", "bar", "side").is_duplicated().any()
    assert found["distance"].abs().min() >= 1
    assert (found["distance"].sign() == found["side"]).all()


def test_touches_do_not_depend_on_the_future():
    def per_bar(b: pl.DataFrame) -> pl.DataFrame:
        found = detect(*state(b))[0]
        times = b.sort("time")["time"]
        wide = (
            found.with_columns(time=times.gather(found["bar"]), name=pl.format("{}{}", "type",
                               pl.col("side").replace_strict({1: "_s", -1: "_r"})))
            .pivot("name", index="time", values=["level", "distance", "retrace", "pace", "reached"])
        )  # fmt: skip
        out = b.join(wide, on="time", how="left")
        return out.with_columns(pl.lit(None, pl.Float64).alias(c) for c in columns
                                if c not in out.columns)  # fmt: skip

    values = ("level", "distance", "retrace", "pace", "reached")
    columns = [f"{v}_{t}_{s}" for v in values for t in TYPES for s in "sr"]
    counts = [c for c in columns if c.startswith("reached")]
    assert_causal(lambda b: per_bar(b).with_columns(pl.col(counts).cast(pl.Float64)), world(),
                  columns)  # fmt: skip


def test_a_touch_is_the_same_when_the_data_ends_at_its_bar(whole):
    # cutting at the touches catches a level that is known one bar early
    h1, _, _, found, _ = whole
    for name in TYPES:
        bars = found.filter(pl.col("type") == name)["bar"].unique().sort()
        for t in bars.gather_every(max(len(bars) // 4, 1)):
            again = detect(*state(h1.head(t + 1)))[0]
            assert again.equals(found.filter(pl.col("bar") <= t))


def test_controls_repeat_the_approach_of_their_touch(whole):
    _, x, _, found, levels = whole
    drawn = controls(x, found, levels)
    assert drawn.group_by("event").len()["len"].max() <= DRAWS
    assert drawn["event"].n_unique() > 0.8 * found.height
    for r in drawn.sample(300, seed=0).iter_rows(named=True):
        real, t = found.row(r["event"], named=True), r["bar"]
        start, unit = t - real["lag"], x["atr"][t - real["lag"]]
        # the level where the approach starts, then its path up to the touch
        first = r["level"] - real["shape"][-1] * unit
        ratio = (x["close"][start] - first) / unit / real["distance"]
        assert min(abs(ratio - s) for s in STRETCH) < 1e-6
        path = first + np.array(real["shape"]) * unit
        assert touches(x, start + 1, path)[0][:3] == (t, real["side"], real["lag"])
        assert x["cell"][t] == real["cell"]
        assert abs(t - real["bar"]) >= DAY
        gap = np.abs(levels[real["type"]][:, t] - r["level"])
        assert not (gap < APART * x["atr"][t - 1]).any()


def test_a_control_is_defined_by_what_was_known_at_its_bar(whole):
    h1, x, _, found, levels = whole
    cut = 10_000
    past, known = state(h1.head(cut))
    before = detect(past, known)[1]
    for r in found.filter(pl.col("bar") < cut).sample(200, seed=1).iter_rows(named=True):
        near = np.arange(5_000, cut)
        full, cropped = (pool(a, b[r["type"]], r, near) for a, b in ((x, levels), (past, before)))
        assert all(np.array_equal(a, b) for a, b in zip(full, cropped, strict=True))


def test_comparable_places_the_level_at_the_distance_asked():
    x = chart([100, 99, 98, 97, 96, 95])
    # two below the close two bars before, and touched at the bar, not before
    assert comparable(x, np.array([3, 4]), 2.0, np.zeros(2)).tolist() == [97.0, 96.0]
    assert np.isnan(comparable(x, np.array([4]), 1.0, np.zeros(2))).all()  # touched too early
