from datetime import UTC, date, datetime, timedelta

import numpy as np
import polars as pl
import pytest
from test_reversal import T0, noise

from src import figures as F


def path(*turns: tuple[int, float]) -> dict:
    """Bars that go in straight lines through (bar, price), with an ATR of 1."""
    x = np.interp(np.arange(turns[-1][0] + 1), *zip(*turns, strict=True))
    return {"high": x, "low": x, "close": x, "atr": np.ones(len(x))}


def pivots(*turns: tuple[int, int]) -> list[tuple]:
    return [(i, kind, i + 2) for i, kind in turns]


def names(found: list[tuple]) -> list[str]:
    return [f[0] for f in found]


@pytest.mark.parametrize("tf", ["1h", "4h"])
@pytest.mark.parametrize("symbol", ["BTCUSDT", "EURUSD"])
def test_signals_do_not_depend_on_later_minutes(symbol, tf, monkeypatch):
    # the play is too rare for a year of noise, so its limits are opened
    for name, value in {"PACE": 9.0, "REWARD": 0.0, "SHALLOW": 0.0, "DEEP": 1.0}.items():
        monkeypatch.setattr(F, name, value)
    m1 = noise(600, symbol, seed=3)
    full = F.detect(F.frames(m1), symbol, tf)
    assert full["figure"].n_unique() == 6
    seen = []
    for cut in (200, 301, 390, 480, 570):
        until = T0 + timedelta(days=cut, hours=7, minutes=20)
        later = pl.col("time") > until
        other = m1.with_columns(pl.when(later).then(pl.col(c) * 1.3).otherwise(c) for c in F.BARS)
        # a bar still open at the cut closes after it
        known = pl.col("time") <= until
        got = F.detect(F.frames(other), symbol, tf)
        assert got.filter(known).equals(full.filter(known))
        seen.append(full.filter(known, figure="play").height)
    assert seen[-1] > 0


def test_shorts_are_mirrored_longs():
    m1 = noise(300)
    flipped = m1.with_columns(
        open=10_000 / pl.col("open"), close=10_000 / pl.col("close"),
        high=10_000 / pl.col("low"), low=10_000 / pl.col("high"),
    )  # fmt: skip
    a, b = (F.detect(F.frames(x), "BTCUSDT", "1h") for x in (m1, flipped))
    a, b = (x.group_by("figure", "direction").agg(pl.len().cast(pl.Int64)) for x in (a, b))
    both = a.join(b.with_columns(-pl.col("direction")), on=["figure", "direction"])
    # prices are inverted and not negated, so a few signals at the edge of a rule may differ
    assert both.height >= 8
    assert (both["len"] - both["len_right"]).abs().sum() <= 0.15 * both["len"].sum()


HEAD = [(0, 20.0), (10, 10.0), (20, 15.0), (30, 6.0), (40, 15.5), (50, 10.5), (70, 20.5)]
SHOULDERS = pivots((10, -1), (20, 1), (30, -1), (40, 1), (50, -1))


def test_head_and_shoulders_breaks_its_neckline():
    (signal,) = F.classical(path(*HEAD), SHOULDERS)
    name, t, stop, goal, line, slope, points = signal
    # the neckline goes through 15 and 15.5, and price rises half a point a bar from 10.5
    assert (name, t, stop, slope) == ("head_shoulders", 62, 10.25, 0.5)
    assert line == pytest.approx(15 + 0.025 * 42) and goal == pytest.approx(line + 15.25 - 6)
    assert points[2] == (30, 6.0)
    uneven = [*HEAD[:5], (50, 11.5), HEAD[6]]  # one shoulder 1.5 ATR above the other
    assert F.classical(path(*uneven), SHOULDERS) == []


def test_a_figure_waits_as_long_as_it_lasted_and_dies_at_its_stop():
    slow = [*HEAD[:6], (100, 15.0), (110, 25.0)]  # it breaks after bar 90
    assert F.classical(path(*slow), SHOULDERS) == []
    lost = [*HEAD[:6], (53, 13.0), (56, 10.2), (70, 25.0)]
    assert F.classical(path(*lost), SHOULDERS) == []


def test_a_break_counts_from_the_confirmation_of_the_last_swing():
    late = [*SHOULDERS[:4], (50, -1, 65)]
    assert F.classical(path(*HEAD), late)[0][1] == 65


def test_double_and_triple_bottoms():
    two = path((0, 20), (5, 9), (12, 14), (20, 10.0), (32, 15.0), (44, 10.5), (60, 18.5))
    p = pivots((5, -1), (12, 1), (20, -1), (32, 1), (44, -1))
    (signal,) = F.classical(two, p)
    assert signal[:6] == ("double", 54, 9.75, 20.0, 15.0, 3 - 1)
    near = pivots((5, -1), (12, 1), (23, -1), (32, 1), (44, -1))
    assert F.classical(two, near) == []  # 21 bars apart
    three = path((0, 20), (5, 10.2), (12, 16), (20, 10.0), (32, 15.0), (44, 10.5), (60, 18.5))
    # its middle low is a little lower, so it is a head and shoulders as well
    other, signal = F.classical(three, p)
    assert (other[0], signal[0]) == ("head_shoulders", "double") and signal[4:6] == (16.0, 3)


def test_triangle_breaks_before_its_lines_meet():
    turns = [(0, 5), (10, 20.0), (20, 10.0), (30, 18.0), (40, 12.0), (50, 16.0)]
    p = pivots((10, 1), (20, -1), (30, 1), (40, -1), (50, 1))
    x = path(*turns, (53, 14.0), (60, 18.0))
    (signal,) = F.classical(x, p)
    # the upper line falls 0.1 a bar from 16 at bar 50; the lower one rises 0.1 from 12 at 40
    assert signal[:2] == ("triangle", 56) and signal[2] == 11.75
    assert signal[3] == pytest.approx(16 - 0.6 + 10)
    assert signal[5] == pytest.approx((56 - 10) / (65 - 10))
    assert F.classical(path(*turns, (66, 14.0), (80, 30.0)), p) == []  # past the meeting point
    below = path(*turns, (54, 12.3), (60, 25.0))
    assert F.classical(below, p) == []  # it closed under the lower line first


def test_wedge_falls_and_narrows():
    turns = [(0, 10), (10, 20.0), (20, 12.0), (30, 15.0), (40, 10.0), (50, 16.0)]
    p = pivots((10, 1), (20, -1), (30, 1), (40, -1))
    (signal,) = F.classical(path(*turns), p)
    assert signal[0] == "wedge" and signal[2:4] == (9.75, 20.0)
    parallel = [(0, 10), (10, 20.0), (20, 12.0), (30, 17.0), (40, 9.0), (50, 20.0)]
    assert F.classical(path(*parallel), p) == []


def test_flag_needs_a_pole_and_a_shallow_drift():
    turns = [(0, 12), (5, 10.0), (15, 20.0), (18, 18.0), (21, 19.5), (24, 17.5), (32, 21.5)]
    large, small = pivots((5, -1)), pivots((15, 1), (18, -1), (21, 1), (24, -1))
    (signal,) = F.flags(path(*turns), large, small)
    assert signal[0] == "flag" and signal[2] == 17.25 and signal[5] == 10.0
    assert signal[1] <= 15 + F.FLAG_BARS and signal[3] == pytest.approx(signal[4] + 10)
    deep = [*turns[:5], (24, 14.0), (28, 21.5)]
    assert F.flags(path(*deep), large, small) == []
    short_pole = [(0, 18), (5, 17.5), *turns[2:]]
    assert F.flags(path(*short_pole), large, small) == []


def staged(slow: int = 60) -> tuple:
    """Ten days up with a base in the middle, `slow` bars back to it, and a turn on the 1h chart."""
    turns = [(0, 110), (24, 100), (48, 108), (192, 108), (240, 120), (240 + slow, 108.5)]
    end = 240 + slow
    turns += [(end + 6, 110), (end + 12, 109.5), (end + 30, 113)]
    h = path(*turns) | {"time": np.arange(1, end + 32) * 1.0}
    wave = np.where((np.arange(end + 31) > 48) & (np.arange(end + 31) < 192), 1.0, 0.0)
    h["high"], h["low"] = h["high"] + wave, h["low"] - wave
    days = (end + 31) // 24
    part = [slice(24 * k, 24 * k + 24) for k in range(days)]
    d = {"high": np.array([h["high"][s].max() for s in part]),
         "low": np.array([h["low"][s].min() for s in part]),
         "close": np.array([h["close"][s][-1] for s in part]),
         "atr": np.full(days, 2.0), "time": np.arange(1, days + 1) * 24.0}  # fmt: skip
    small = pivots((240, 1), (end, -1), (end + 6, 1), (end + 12, -1))
    return h, d, small, [(1, -1, 2)]


def test_play_needs_a_slow_retracement_to_the_base():
    h, d, small, large = staged(400)
    (signal,) = F.play(h, d, small, large)
    name, t, stop, goal, ceiling, given, points = signal
    assert (name, goal, ceiling) == ("play", 120.0, 109.0)
    assert stop == 107 - 0.5 and given == pytest.approx(11.5 / 20)
    assert h["close"][t] > 110 >= h["close"][t - 1]
    assert [p[0] for p in points] == [24, 240, 640, 646, 652]
    # lows made in the base or on the way back do not hide where the impulse began
    assert F.play(h, d, small, [*large, (5, -1, 9), (18, -1, 20)]) == [signal]
    assert F.play(*staged(200)) == []  # as fast as the impulse, more or less


def test_indices_leave_out_the_expiries():
    # third Friday of March 2013: the 15th
    days = pl.date_range(date(2013, 1, 1), date(2013, 6, 30), eager=True)
    f = {"1h": pl.DataFrame({"day": days, "time": days.cast(pl.Datetime("ms", "UTC"))})}
    at = [datetime(2013, 2, 1, tzinfo=UTC), datetime(2013, 3, 1, tzinfo=UTC)]
    found = pl.DataFrame({"symbol": "SPXUSD", "first": at, "stop": 0.02,
                          "until": [t + timedelta(days=15) for t in at]})  # fmt: skip
    assert F.usable(found, f, "SPXUSD")["first"].to_list() == at[:1]
    assert F.usable(found.with_columns(stop=1e-4), f, "SPXUSD").is_empty()


def test_outcome_takes_the_worst_when_a_minute_reaches_both():
    at = pl.datetime_range(T0, T0 + timedelta(minutes=5), "1m", closed="left", eager=True)
    m1 = pl.DataFrame({"open_time": at.cast(pl.Datetime("ms", "UTC")),
                       "open": [10.0, 10, 10, 10, 10], "high": [10.0, 10.5, 13, 10, 10],
                       "low": [10.0, 9.5, 8, 10, 10], "close": 10.0})  # fmt: skip
    trade = {"time": m1["open_time"][:1], "direction": 1, "price": 10.0}
    end = m1["open_time"][4]
    found = pl.concat(
        pl.DataFrame(trade | {"stop_at": s, "objective_at": g, "until": u})
        for s, g, u in [(9.0, 12.0, end), (7.0, 12.0, end), (7.0, 20.0, end), (10.5, 12.0, end)]
    )
    r = F.outcome(m1, found)["r"].to_list()
    assert r == pytest.approx([-1.0, 2 / 3, 0.0, None])
