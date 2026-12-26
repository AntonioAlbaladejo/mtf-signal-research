from datetime import UTC, datetime, timedelta

import numpy as np
import polars as pl
import pytest

from src import reversal as R
from src.reversal import exits, frames, ideas, last_fractal, longs, signless

T0 = datetime(2020, 1, 1, tzinfo=UTC)
HOUR = 3_600_000


def noise(days: int, symbol: str = "BTCUSDT", seed: int = 0) -> pl.DataFrame:
    rng = np.random.default_rng(seed)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.001, days * 1440)))
    first = np.r_[100.0, close[:-1]]
    spread = close * 0.0004
    at = pl.datetime_range(T0, T0 + timedelta(days=days), "1m", closed="left", eager=True)
    return pl.DataFrame(
        {
            "symbol": symbol,
            "open_time": at.cast(pl.Datetime("ms", "UTC")),
            "time": at.dt.offset_by("1m").cast(pl.Datetime("ms", "UTC")),
            "open": first,
            "high": np.maximum(first, close) + spread,
            "low": np.minimum(first, close) - spread,
            "close": close,
        }
    )


@pytest.mark.parametrize("symbol", ["BTCUSDT", "EURUSD"])
def test_signals_do_not_depend_on_later_minutes(symbol):
    m1 = noise(420, symbol)
    full, _, steps = R.detect(frames(m1), symbol)
    assert full.filter(pl.col("style") == "day").height > 10
    for cut in (200, 301, 390):
        until = T0 + timedelta(days=cut, hours=7, minutes=20)
        later = pl.col("time") > until
        for change in (
            m1.filter(~later),
            m1.with_columns(pl.when(later).then(pl.col(c) * 1.3).otherwise(c) for c in R.BARS),
        ):
            got, _, seen = R.detect(frames(change), symbol)
            known = pl.col("time") <= until
            assert got.filter(known).equals(full.filter(known))
            # the arbitrary bar of a large one depends on how many it has, so the last one may move
            old = pl.col("time") <= until - timedelta(days=8)
            assert seen.filter(old).equals(steps.filter(old))
            chain = known & ~pl.col("step").is_in(["free", "level"])
            assert seen.filter(chain).equals(steps.filter(chain))


def test_shorts_mirror_longs():
    m1 = noise(300)
    flipped = m1.with_columns(
        open=1e4 / pl.col("open"), high=1e4 / pl.col("low"), low=1e4 / pl.col("high"),
        close=1e4 / pl.col("close"),
    )  # fmt: skip
    # 1/price is close to the arithmetic mirror the rule uses, not equal to it
    a, z = (R.detect(frames(x), "BTCUSDT")[0]["direction"].value_counts() for x in (m1, flipped))
    a, z = (dict(x.iter_rows()) for x in (a, z))
    assert abs(a[1] - z[-1]) <= 0.4 * a[1] + 3


def large(**changes: float) -> dict:
    """Large bars that fall onto a level at 100 seen twice before, with shrinking bodies."""
    close = np.array([110.0] * 12 + [108, 106, 104, 102, 101, 100.5, 100.4, 103, 103])
    first = np.r_[110.0, close[:-1]]
    first[:12] = 112.0
    b = {"open": first, "close": close, "high": np.maximum(first, close) + 0.5,
         "low": np.minimum(first, close) - 0.5, "atr": np.full(len(close), 2.0)}  # fmt: skip
    for name, value in changes.items():
        column, at = name.rsplit("_", 1)
        b[column][int(at)] = value
    b["low"][3] = b["low"][7] = 100.0
    return b


PIVOTS = [(3, -1, 5), (5, 1, 7), (7, -1, 9)]


def test_an_idea_needs_two_touches_an_arrival_and_a_slowdown():
    alive = ideas(large(), PIVOTS)
    assert alive[16] is not None and alive[16][1:] == (100.0, 1.0)
    assert alive[15] is None  # the low of 101.5 has not reached the zone
    assert not any(ideas(large(), PIVOTS[:2]))  # one touch, and a high far from it
    big = large(open_14=106.0, open_15=104.0, open_16=102.0)
    big["high"] = np.maximum(big["open"], big["close"])
    big["low"] = np.where(np.arange(21) > 13, np.minimum(big["open"], big["close"]), big["low"])
    big["high"][:14] += 5
    assert ideas(big, PIVOTS)[16] is None  # bars that are all body do not slow down


def test_an_idea_dies_when_the_break_is_confirmed():
    b = large(close_17=98.5, close_18=98.0)
    alive = ideas(b, PIVOTS)
    assert alive[17] is not None  # closed below the zone, not confirmed yet
    assert alive[18] is None


def test_fractals_are_known_two_bars_later():
    assert last_fractal(np.array([1.0, 2, 5, 3, 2, 2, 2])).tolist() == [-1, -1, -1, -1, 2, 2, 2]
    assert last_fractal(np.array([1.0, 5, 5, 3, 2])).tolist() == [-1] * 5  # a tie is no swing


def test_only_the_first_break_after_a_fall_is_a_turn():
    close = np.array([107.0, 106, 105, 106, 107, 104, 101, 100, 104, 108, 106, 105, 109, 110])
    m = {"high": close, "low": close, "close": close, "ema": np.full(14, 104.5)}
    assert R.turns(m) == [(5, 9)]  # the close at 109, above the high of 108, goes on with it
    assert R.turns(R.mirrored(m)) == []  # it was not known to be up before its first fall


def staged(monkeypatch, small: list[float], pivot: float = 50.0) -> tuple:
    """An impulse from 100.5 to 110 on the middle bars, and `small` closes after it."""
    monkeypatch.setattr(R, "ideas", lambda b, pivots: [(0, 100.0, 1.0)])
    # turns down at 104, below the low of 105, and up at 107.5, above the high of 107
    middle = [107.0, 106, 105, 106, 107, 104, 101, 100.5, 104, 107.5, 110, 108, *[107.0] * 5]
    n = len(middle)
    m = {"high": np.array(middle), "low": np.array(middle), "close": np.array(middle),
         "ema": np.full(n, 104.5), "time": np.arange(1, n + 1) * HOUR}  # fmt: skip
    rest = np.array(small, float)
    # one small bar per middle bar until the change of structure, then four
    price = np.r_[middle[:10], rest]
    time = np.r_[np.arange(1, 11) * HOUR, 10 * HOUR + np.arange(1, len(rest) + 1) * HOUR // 4]
    s = {"high": price, "low": price, "close": price, "time": time,
         "ema": np.full(len(price), 107.0)}  # fmt: skip
    b = {"high": np.array([pivot]), "low": np.array([pivot]), "close": np.array([pivot]),
         "time": np.array([0])}  # fmt: skip
    return longs(b, m, s, [])[:2]


UP = [110.0] * 4


def test_entry_after_the_retracement_with_its_stop(monkeypatch):
    # impulse 100.5-110: a third is 106.83, 0.618 is 104.13 and three quarters 102.88
    path = UP + [106.5] * 8 + [107.5, 107.8]
    (signal,), count = staged(monkeypatch, path)
    bar, stop, end, start, bottom, *_ = signal
    assert (bar, end, start, bottom) == (10 + len(path) - 1, 110.0, 100.5, 106.5)
    assert stop == pytest.approx(110 - 0.618 * 9.5)
    assert count.tolist() == [1, 1, 1, 1, 1]
    (signal,), _ = staged(monkeypatch, UP + [103.5] * 8 + [107.5, 107.8])
    assert signal[1] == pytest.approx(110 - 0.75 * 9.5)


@pytest.mark.parametrize(
    ("path", "reached"),
    [
        (UP + [107.0, 106.9] * 4 + [107.5, 107.8], [1, 1, 0, 0, 0]),  # less than a third
        (UP + [102.0] * 8 + [107.5, 107.8], [1, 1, 0, 0, 0]),  # beyond three quarters
        (UP + [106.5] * 8 + [107.5, 107.4], [1, 1, 1, 0, 0]),  # the second bar does not confirm
        (UP + [106.5] * 2 + [107.5, 107.8], [1, 1, 1, 0, 0]),  # the end is not settled yet
    ],
)
def test_no_entry_without_every_step(monkeypatch, path, reached):
    found, count = staged(monkeypatch, path)
    assert not found and count.tolist() == reached


def test_a_pivot_in_the_way_blocks_the_entry(monkeypatch):
    found, count = staged(monkeypatch, UP + [106.5] * 8 + [107.5, 107.8], pivot=109.0)
    assert not found and count.tolist() == [1, 1, 1, 1, 0]


def played(path: list[float], direction: int = 1) -> tuple:
    """Result of a trade at 100, stop 99, end 101 and extension 103, minute by minute."""
    close = np.r_[np.array(path, float), np.full(30 * 1440, path[-1])]
    first = np.r_[100.0, close[:-1]]
    if direction == -1:
        first, close = 200 - first, 200 - close
    end = T0 + timedelta(minutes=len(close))
    at = pl.datetime_range(T0, end, "1m", closed="left", eager=True)
    m1 = pl.DataFrame({"open_time": at.cast(pl.Datetime("ms", "UTC")), "open": first,
                       "high": np.maximum(first, close), "low": np.minimum(first, close),
                       "close": close})  # fmt: skip
    small = m1.group_by_dynamic("open_time", every="5m").agg(
        pl.col("open").first(), pl.col("high").max(), pl.col("low").min(), pl.col("close").last()
    )
    small = small.with_columns(time=pl.col("open_time").dt.offset_by("5m"))
    m = lambda p: p if direction == 1 else 200 - p  # noqa: E731
    signal = pl.DataFrame({"style": ["day"], "time": [T0], "direction": [direction],
                           "price": [100.0], "stop": [m(99.0)], "end": [m(101.0)],
                           "start": [m(99.764)], "bottom": [m(101.0)]})  # fmt: skip
    signal = signal.with_columns(pl.col("time").cast(pl.Datetime("ms", "UTC")))
    out = exits(m1, dict.fromkeys(("5m", "1h"), small), signal)
    return out["whole"][0], out["parts"][0]


FAR = 101 + 1.618 * (101 - 99.764)


@pytest.mark.parametrize("direction", [1, -1])
def test_both_exits(monkeypatch, direction):
    mean = {"level": 100.2}

    def arrays(bars):
        x = {c: bars[c].to_numpy() for c in R.BARS}
        level = mean["level"] if direction == 1 else 200 - mean["level"]
        return x | {
            "ema": np.full(bars.height, level),
            "time": bars["time"].dt.epoch("ms").to_numpy(),
        }

    monkeypatch.setattr(R, "arrays", arrays)

    def play(*path):
        return pytest.approx(played(list(path), direction=direction))

    assert play(99.5, 98) == (-1, -1)
    # the end, then the extension, then down through the average: closed at the next open
    up = [101.5, 102, 104, 104, 104, 104, 104, 100.1, 100.1, 100.1]
    assert play(*up) == (1, 0.5 + (FAR - 100) / 4 + 0.1 / 4)
    # the end, then the average and later the stop for the quarter left
    assert play(101.5, 100.1, 100.1, 100.1, 100.1, 100, 98) == (1, 0.5 + 0.1 / 4 - 1 / 4)


def test_signless_minutes_keep_their_size_and_lose_their_direction():
    m1 = noise(20)
    out = signless(m1, 3)
    size = lambda d: np.abs(np.diff(np.log(d["close"].to_numpy())))  # noqa: E731
    assert np.allclose(size(m1)[1:], size(out))
    assert ((out["high"] >= out["close"]) & (out["low"] <= out["open"])).all()
    same = np.sign(np.diff(np.log(m1["close"].to_numpy())))[1:] == np.sign(
        np.diff(np.log(out["close"].to_numpy()))
    )
    assert abs(same.mean() - 0.5) < 0.02


def test_no_minute_after_the_part_this_map_may_read(monkeypatch):
    late = pl.DataFrame(
        {"symbol": "EURUSD", "open_time": [R.MAP_END - timedelta(minutes=2), R.MAP_END],
         "time": [R.MAP_END - timedelta(minutes=1), R.MAP_END + timedelta(minutes=1)]}
        | dict.fromkeys(R.BARS, 1.0)
    )  # fmt: skip
    monkeypatch.setattr(R.markets, "scan", lambda names: late.lazy())
    assert R.minutes("EURUSD").height == 1
    coin = late.with_columns(
        open_time=pl.Series([R.CRYPTO_END - timedelta(minutes=1), R.CRYPTO_END]), volume=1.0
    ).drop("time")
    monkeypatch.setattr(R, "scan", lambda kind, names: coin.lazy())
    assert R.minutes("BTCUSDT").height == 1


def test_power_is_the_level_without_a_gain_and_none_if_out_of_reach():
    n = 600
    g = pl.DataFrame(
        {"group": "gold", "direction": 1, "reward": 0.8, "cost": 0.1,
         "time": [T0 + timedelta(days=2 * i) for i in range(n)]}
    )  # fmt: skip
    assert R.chance(g, 0.0, 0.05) < 0.1
    assert R.chance(g, 0.3, 0.05) > 0.95
    assert R.chance(g, 0.75, 0.05) is None
