"""The rules of PROTOCOL §38, each written once for longs (`side` = -1 sees prices negated).

A rule returns the bars and `Signal`: where it fires, its stop and objective as distances in price
(no objective: None), an optional flag that closes the trade at the next open, and an optional
filter. A rule with a filter is measured as what passes it against what does not.
"""

import hashlib
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
import polars as pl

from src import figures
from src.data import DATA
from src.taught import Bars, Market, shift
from src.taught import group as group_of

ALL = ("crypto", "currencies", "indices", "metals")
MAJORS = ("BTCUSDT", "ETHUSDT")
DAY_MS = 86_400_000
NEW_MOON, MONTH_DAYS = 947_182_440_000, 29.530588  # 6 January 2000, 18:14 UTC


@dataclass
class Signal:
    at: np.ndarray
    stop: np.ndarray
    goal: np.ndarray | None = None
    out: np.ndarray | None = None
    keep: np.ndarray | None = None


@dataclass
class Rule:
    fn: Callable[[Market, int], tuple[Bars, Signal]]
    where: tuple[str, ...] = ALL  # groups or symbols
    limit: int = 60
    sides: tuple[int, ...] = (1, -1)
    live: bool = True  # with a stop
    even: float | None = None  # gain, in risks, that moves the stop to the entry
    parts: tuple = ((1.0, 1.0, None),)  # weight, share of the objective, own limit
    days: bool = False  # random dates also change the day of the week


RULES: dict[str, Rule] = {}


def rule(name: str, *where: str, **options):
    def add(fn):
        RULES[name] = Rule(fn, where or ALL, **options)
        return fn

    return add


def up(a: np.ndarray, b) -> np.ndarray:
    """`a` crosses above `b` at the close of the bar."""
    b = np.broadcast_to(b, a.shape)
    return (a > b) & (shift(a) <= shift(b))


def within(flag: np.ndarray, n: int) -> np.ndarray:
    """The flag was true in one of the last `n` bars, this one included."""
    total = np.cumsum(flag)
    return total - np.r_[np.zeros(n, int), total[: len(total) - n]][: len(total)] > 0


def beyond(x: Bars, level: np.ndarray, margin: float = 0.25) -> np.ndarray:
    """Distance from the close to a stop a little under `level`."""
    return x.c - level + margin * x.atr()


def low_of(x: Bars) -> np.ndarray:
    """The lowest price since the last swing low known, included."""
    return np.fmin(x.swing(-1)[1], x.bottom(FEW))


FEW = 5  # bars that count as "just before"


def leg(x: Bars) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Impulse: from the last swing low before the last swing high, to that high. It has to break
    the swing high before it. Bars, start and end price."""
    h, top = x.swing(1)
    at = x.fractals[-1]
    k = np.searchsorted(at, h) - 1  # confirmed before the high is, two bars after it
    start = np.where((k >= 0) & (h >= 0), x.l[at[np.maximum(k, 0)]] if len(at) else np.nan, np.nan)
    good = (h >= 0) & (top > x.swing(1, 1)[1]) & (start < top)
    return h, np.where(good, start, np.nan), np.where(good, top, np.nan)


def deepest(x: Bars, since: np.ndarray) -> np.ndarray:
    """Lowest low after bar `since`, up to each bar."""
    out, low, last = np.full(x.n, np.nan), np.inf, -2
    for t in range(x.n):
        if since[t] != last:
            last = since[t]
            low = x.l[last + 1 : t + 1].min(initial=np.inf) if last >= 0 else np.inf
        elif x.l[t] < low:
            low = x.l[t]
        out[t] = low if last >= 0 else np.nan
    return out


def once(at: np.ndarray, key: np.ndarray) -> np.ndarray:
    """Only the first signal of each value of `key`, which has to come in order."""
    t = np.flatnonzero(at)
    out = np.zeros(len(at), bool)
    if t.size:
        out[t[np.r_[True, key[t][1:] != key[t][:-1]]]] = True
    return out


def follow(m: Market, side: int, small: str, big: Bars, at, invalid, goal, life: int):
    """A setup on `big` that waits, on `small`, for a close above the last swing high there.

    It lasts `life` big bars, unless price loses `invalid`. The stop goes under the lowest low since
    the setup. Returns the small bars and the signal."""
    x = m.bars(small, side)
    k = x.last(big)
    set_at = np.where(at, np.arange(big.n), -1)
    set_at = np.maximum.accumulate(set_at)
    s = np.where(k >= 0, set_at[np.maximum(k, 0)], -1)
    j = np.maximum(s, 0)
    low = deepest(x, np.where(s >= 0, np.searchsorted(x.time, big.time[j], "right") - 1, -1))
    good = (s >= 0) & (k - s < life) & (low > invalid[j]) & up(x.c, x.swing(1)[1])
    target = goal[j] - x.c
    return x, Signal(once(good & (target > 0), s), beyond(x, low), target)


def flat(x: Bars, size: float = 2.0) -> np.ndarray:
    return size * x.atr()


def yesterday(m: Market, side: int, x: Bars) -> tuple[np.ndarray, Bars]:
    """Index of the last complete day at each bar, and the days."""
    d = m.bars("1d", side)
    k = np.searchsorted(d.time, x.start, "right") - 1
    return k, d


def pick(v: np.ndarray, k: np.ndarray) -> np.ndarray:
    return np.where(k >= 0, v[np.maximum(k, 0)], np.nan)


def vwap(x: Bars) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Average price by volume since midnight UTC, its deviation, and the day."""
    day = x.start // DAY_MS
    p, v = (x.h + x.l + x.c) / 3, x.v
    f = pl.DataFrame({"d": day, "v": v, "pv": p * v, "ppv": p * p * v})
    s = f.select(pl.col("v", "pv", "ppv").cum_sum().over("d"))
    mean = (s["pv"] / s["v"]).to_numpy()
    var = (s["ppv"] / s["v"]).to_numpy() - mean**2
    return mean, np.sqrt(np.maximum(var, 0)), day


# Candles and sequences ------------------------------------------------------------------------


@rule("inside_break", sides=(1,))
def inside_break(m, side):
    x = m.bars("4h", side)
    inside = (shift(x.h) <= shift(x.h, 2)) & (shift(x.l) >= shift(x.l, 2))
    at = inside & (x.c > shift(x.h)) & (x.c > x.ema(40))
    return x, Signal(at, 2 * x.atr(21), 2 * x.atr(21))


def closes(m, side, which):
    x = m.bars("1h", side)
    c = [shift(x.c, k) for k in range(5)]  # c[0] is the last close, C1
    if which == "a":
        at = (c[0] > c[1]) & (c[1] > c[2]) & (c[2] > c[3])
    elif which == "b":
        inside = (shift(x.h) <= shift(x.h, 2)) & (shift(x.l) >= shift(x.l, 2))
        at = inside & (c[0] > shift(x.h, 2))
    elif which == "c":
        at = (c[0] > shift(x.top(20))) & (c[1] > c[2]) & (c[2] > c[3])
    else:
        at = (c[4] < c[2]) & (c[2] < c[3]) & (c[1] < c[4]) & (c[0] < c[1])
    return x, Signal(at, flat(x))


for _k in "abcd":
    RULES[f"close_sequence {_k}"] = Rule(
        lambda m, side, k=_k: closes(m, side, k), limit=5, live=False
    )


@rule("range_close_outside", limit=1, live=False)
def close_outside(m, side):
    x = m.bars("4h", side)
    return x, Signal((x.c > shift(x.h)) & (x.l >= shift(x.l)), flat(x))


@rule("range_wick_outside", limit=1, live=False)
def wick_outside(m, side):
    x = m.bars("4h", side)
    at = (x.l < shift(x.l)) & (x.c > shift(x.l)) & (x.h <= shift(x.h))
    return x, Signal(at, flat(x), (shift(x.h) + shift(x.l)) / 2 - x.c)


@rule("engulfing_at_zone")
def engulfing_at_zone(m, side):
    x = m.bars("1h", side)
    return x, Signal(x.engulfing, beyond(x, x.bottom(2)), 2 * beyond(x, x.bottom(2)),
                     keep=x.touches() >= 2)  # fmt: skip


@rule("candle_at_ema50")
def candle_at_average(m, side):
    x = m.bars("1h", side)
    e, low = x.ema(50), x.swing(-1)[1]
    at = (shift(x.c) > e) & (x.l <= e) & (x.engulfing | x.rejection) & (low > x.swing(-1, 1)[1])
    return x, Signal(at, beyond(x, x.l), x.swing(1)[1] - x.c)


@rule("confluence")
def confluence(m, side):
    x = m.bars("1h", side)
    near = np.abs(x.swing(-1)[1] - x.bottom(FEW)) <= 0.5 * x.atr()
    signs = (x.touches() >= 3) * 1 + (x.slowdown < 1) + near + (x.c > x.ema(200))
    at = x.engulfing & (x.touches() >= 2)
    low = low_of(x)
    return x, Signal(at, beyond(x, low), x.swing(1)[1] - x.c, keep=signs >= 3)


@rule("inside_retest", limit=60)
def inside_retest(m, side):
    b = m.bars("4h", side)
    at = (shift(b.h) <= shift(b.h, 2)) & (shift(b.l) >= shift(b.l, 2)) & (b.c > shift(b.h))
    x = m.bars("15m", side)
    k = x.last(b)
    s = np.maximum.accumulate(np.where(at, np.arange(b.n), -1))
    s = np.where(k >= 0, s[np.maximum(k, 0)], -1)
    edge, floor = pick(shift(b.h), s), pick(shift(b.l), s)
    good = (s >= 0) & (k - s < 6) & (x.l <= edge) & (x.c > edge) & (x.c > x.o)
    stop = beyond(x, floor, 0)
    return x, Signal(once(good, s), stop, stop)


@rule("four_candle_steps")
def four_steps(m, side):
    x = m.bars("1h", side)
    doji = (shift(x.body <= 0.1 * x.width) == 1) & (x.c > x.o)
    big = x.engulfing & (x.body >= shift(x.width) / 2)
    at = within(x.rsi() < 30, 3) & (x.touches() >= 2) & (doji | big)
    stop = beyond(x, low_of(x))
    return x, Signal(at, stop, 2 * stop)


@rule("kicker", "currencies", "indices", "metals", limit=20)
def kicker(m, side):
    x = m.bars("1d", side)
    at = (shift(x.c) < x.ema(50)) & (x.o < shift(x.c) - 0.5 * x.atr()) & (x.c > shift(x.c))
    return x, Signal(at, beyond(x, x.l), beyond(x, x.l))


# Levels, breaks and what follows them ---------------------------------------------------------


@rule("volume_break", "crypto")
def volume_break(m, side):
    x = m.bars("15m", side)
    usual = np.mean([shift(x.v, 96 * d) for d in range(1, 6)], axis=0)
    at = shift(x.broken[0] & (x.v >= 2 * usual)) == 1
    return x, Signal(at & (x.c > x.o), flat(x), 2 * flat(x))


@rule("confirmed_break")
def confirmed_break(m, side):
    x = m.bars("1h", side)
    at = (shift(x.broken[0]) == 1) & (x.c > shift(x.c))
    return x, Signal(at, flat(x), 1.5 * flat(x))


@rule("failed_break")
def failed_break(m, side):
    x = m.bars("1h", side)
    y = m.bars("1h", -side)  # the break goes the other way
    lost = -y.broken[1]
    k = np.maximum.accumulate(np.where(y.broken[0], np.arange(x.n), -1))
    level = pick(lost, k)
    at = (np.arange(x.n) - k <= 3) & (np.arange(x.n) > k) & (k >= 0) & x.engulfing & (x.c > level)
    return x, Signal(once(at, k), beyond(x, x.bottom(FEW)), x.swing(1)[1] - x.c)


@rule("spread_volume", "crypto", limit=10, live=False)
def spread_and_volume(m, side):
    """Against the level unless a wide bar comes with a lot of volume, which breaks it."""
    x, y = m.bars("1h", side), m.bars("1h", -side)

    def third(v, q):
        return shift(pl.Series(v).rolling_quantile(q, "linear", 100).fill_null(np.nan).to_numpy())

    wide, narrow = x.width > third(x.width, 2 / 3), x.width < third(x.width, 1 / 3)
    much, little = x.v > third(x.v, 2 / 3), x.v < third(x.v, 1 / 3)
    turn = (x.touches() >= 2) & (narrow | (wide & little))
    through = (y.touches() >= 2) & wide & much & (x.c > x.o)
    return x, Signal(turn | through, flat(x))


@rule("arrival_speed", limit=10, live=False)
def arrival(m, side):
    x = m.bars("1h", side)
    at = (x.touches() >= 2) & (shift(x.touches()) < 2) & np.isfinite(x.slowdown)
    return x, Signal(at, flat(x), keep=x.slowdown < 1)


@rule("many_touches", limit=10, live=False)
def many_touches(m, side):
    x = m.bars("1h", side)
    at = (x.touches() >= 2) & (shift(x.touches()) < 2)
    return x, Signal(at, flat(x), keep=x.touches() >= 4)


@rule("tired_trend", limit=20, live=False)
def tired(m, side):
    """A fall of at least 3 ATR in 20 bars, with bodies that shrink or not."""
    x = m.bars("1h", side)
    fell = (x.c < shift(x.c, 20) - 3 * x.atr()) & (x.l <= x.bottom(20))
    return x, Signal(fell, flat(x), keep=x.slowdown < 1)


@rule("yesterday_break", limit=95, live=False)
def day_break(m, side):
    x = m.bars("15m", side)
    k, d = yesterday(m, side, x)
    at = x.c > pick(d.h, k)
    last = np.r_[k[1:] != k[:-1], True]
    return x, Signal(once(at, k), pick(d.atr(), k), out=ends(last))


def ends(last: np.ndarray) -> np.ndarray:
    """The flag closes at the next open, so the bar before the last of the day carries it."""
    return np.r_[last[1:], True]


@rule("yesterday_fade", limit=1920, live=False)
def day_fade(m, side):
    x = m.bars("15m", side)
    k, d = yesterday(m, side, x)
    return x, Signal(x.c < pick(d.l, k), pick(d.atr(), k), out=x.c > pick(d.h, k))


@rule("opening_range", "NSXUSD", "SPXUSD", limit=75, parts=((0.75, 0.5, None), (0.25, 1.0, None)))
def opening_range(m, side):
    x = m.bars("5m", side)
    day = np.maximum.accumulate(np.where(x.clock == 570, np.arange(x.n), -1))
    first = np.maximum(day, 0)
    high = np.max([x.h[np.minimum(first + j, x.n - 1)] for j in range(3)], axis=0)
    low = np.min([x.l[np.minimum(first + j, x.n - 1)] for j in range(3)], axis=0)
    inday = (day >= 0) & (x.clock >= 585) & (x.clock < 955) & (np.arange(x.n) - day < 78)
    outside = inday & ((x.c > high) | (x.c < low))
    at = once(outside, day) & (x.c > high)
    half = (high - low) / 2
    return x, Signal(at, half, 2 * half, out=x.clock == 955)


@rule("turtles", limit=250)
def turtles(m, side):
    x = m.bars("1d", side)
    return x, Signal(x.c > shift(x.top(20)), 2 * x.atr(30), out=x.c < shift(x.bottom(10)))


@rule("weekly_boxes", "US", limit=104, sides=(1,))
def boxes(m, side):
    x = m.bars("1w", side)
    top, floor = shift(x.top(10)), shift(x.bottom(10))
    at = (x.c > top) & (top - floor >= x.atr()) & (x.ema(50) > x.ema(200))
    return x, Signal(at, x.c - floor, 5 * (x.c - floor))


@rule("strong_pause", "crypto", limit=100, sides=(1,), even=None,
      parts=((1 / 3, 1.0, 5), (2 / 3, 1.0, None)))  # fmt: skip
def strong_pause(m, side):
    x = m.bars("1d", side)
    top, floor = shift(x.top(10)), shift(x.bottom(10))
    start = shift(x.bottom(60), 11)
    grew = top / start - 1
    at = (x.c > top) & (grew >= 0.3) & (grew <= 1.0) & (top - floor < (top - start) / 2)
    return x, Signal(at, x.c - floor, out=x.c < x.sma(20))


@rule("candle_range_theory", "EURUSD", "XAUUSD", "NSXUSD", "SPXUSD", limit=96)
def candle_range(m, side):
    x = m.bars("15m", side)
    at = (x.l < shift(x.l)) & (x.c > shift(x.l))
    goal = None
    for tf in ("1h", "4h", "1d"):
        b = m.bars(tf, side)
        k = np.searchsorted(b.time, x.start, "right") - 1
        low = pick(b.l, k)
        since = pl.DataFrame({"k": k, "l": x.l}).select(pl.col("l").cum_min().over("k"))
        at &= (since.to_series().to_numpy() < low) & (x.c > low - x.atr()) & (k >= 0)
        goal = pick(b.h, k) - x.c if tf == "4h" else goal
    return x, Signal(at, beyond(x, x.bottom(2)), goal)


@rule("rejected_extreme", limit=288)
def rejected_extreme(m, side):
    b = m.bars("1h", side)
    low = b.swing(-1)[1]
    before = shift(low)
    at = (b.l < before) & (b.c > before) & b.rejection
    return follow(m, side, "5m", b, at, b.l - b.atr(), b.swing(1)[1], 12)


@rule("week_open_sweep", limit=192)
def week_open(m, side):
    x = m.bars("15m", side)
    b = m.bars("4h", side)
    rising = (b.swing(1)[1] > b.swing(1, 1)[1]) & (b.swing(-1)[1] > b.swing(-1, 1)[1])
    trend = x.take(b, rising) == 1
    t = pl.Series(x.start).cast(pl.Datetime("ms", "UTC")).dt.offset_by("2h")
    week = t.dt.truncate("1w").dt.epoch("ms").to_numpy()
    first = np.maximum.accumulate(np.where(np.r_[True, week[1:] != week[:-1]], np.arange(x.n), 0))
    k, d = yesterday(m, side, x)
    since = pl.DataFrame({"k": k, "l": x.l}).select(pl.col("l").cum_min().over("k"))
    swept = since.to_series().to_numpy() < pick(d.l, k)
    at = trend & swept & (x.c < x.o[first]) & up(x.c, x.swing(1)[1])
    low = since.to_series().to_numpy()
    return x, Signal(once(at, k), beyond(x, low), pick(d.h, k) - x.c)


@rule("asian_range", "EURUSD", limit=180)
def asian_range(m, side):
    x = m.bars("5m", side)
    b = m.bars("1h", side)
    trend = x.take(b, b.c > b.ema(200)) == 1
    night = (x.clock >= 1200) | (x.clock < 120)
    start = np.maximum.accumulate(np.where(night & ~np.r_[False, night[:-1]], np.arange(x.n), -1))
    f = pl.DataFrame({"s": start, "h": np.where(night, x.h, -np.inf),
                      "l": np.where(night, x.l, np.inf)})  # fmt: skip
    f = f.select(pl.col("h").cum_max().over("s"), pl.col("l").cum_min().over("s"))
    high, low = f["h"].to_numpy(), f["l"].to_numpy()
    lows = x.recent(np.arange(x.n) - 1, (-1,))
    under = np.where(lows < low[:, None], lows, -np.inf).max(1)  # nearest swing below the range
    at = trend & ~night & (x.clock < 1020) & (start >= 0) & (x.l <= under) & (x.c > under - x.atr())
    return x, Signal(once(at, start), x.c - under + x.atr(), high - x.c, out=x.clock == 1015)


def sweep(m, side, before: int, turn: int, margin: float, reward: float):
    """Between 20:00 and 22:00 in New York price breaks the range before, and turns."""
    x, b = m.bars("1m", side), m.bars("15m", side)
    evening = (x.clock >= 1200) & (x.clock < 1320)
    start = np.maximum.accumulate(
        np.where(evening & ~np.r_[False, evening[:-1]], np.arange(x.n), -1)
    )
    k = np.searchsorted(b.time, x.start[np.maximum(start, 0)], "right") - 1
    floor = pick(b.bottom(before), k)
    f = pl.DataFrame({"s": start, "l": x.l}).select(pl.col("l").cum_min().over("s"))
    low = f.to_series().to_numpy()
    at = evening & (start >= 0) & (low < floor) & (x.c > shift(x.top(turn)))
    stop = x.c - low + margin
    return x, Signal(once(at, start), stop, reward * stop)


@rule("evening_sweep_gold", "XAUUSD", limit=1140, even=1.0)
def sweep_gold(m, side):
    return sweep(m, side, 15, 25, 0.5, 2)


@rule("evening_sweep_euro", "EURUSD", limit=1140)
def sweep_euro(m, side):
    return sweep(m, side, 7, 10, 0.0005, 5)


@rule("range_sweep", "currencies")
def range_sweep(m, side):
    x = m.bars("1h", side)
    top, floor = shift(x.top(20)), shift(x.bottom(20))
    at = (top - floor <= 5 * x.atr()) & (x.l < floor) & (x.c > floor)
    return x, Signal(at, beyond(x, x.l), top - x.c)


@rule("sweep_and_gap", "EURUSD", "XAUUSD", "NSXUSD", limit=1440)
def sweep_and_gap(m, side):
    b, x = m.bars("15m", side), m.bars("1m", side)
    before = shift(b.swing(-1)[1])
    at = (b.l < before) & (b.c > before)
    k = x.last(b)
    s = np.maximum.accumulate(np.where(at, np.arange(b.n), -1))
    s = np.where(k >= 0, s[np.maximum(k, 0)], -1)
    gap = (x.l > shift(x.h, 2)) & (shift(x.c) > x.swing(1)[1])  # leaves a gap and breaks a high
    g = np.maximum.accumulate(np.where(gap, np.arange(x.n), -1))
    edge, floor = pick(x.l, g), pick(shift(x.l, 2), g)
    age = np.arange(x.n) - g
    good = (s >= 0) & (k - s < 4) & (g >= 0) & (age > 0) & (age <= 20) & (x.l <= edge)
    good &= (x.c > floor) & (x.start[np.maximum(g, 0)] >= pick(b.time.astype(float), s))
    return x, Signal(once(good, s), x.c - floor, 2 * (x.c - floor))


def gap_return(x: Bars, life: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Last gap of three bars upwards: where price first comes back to it, its bar and its edge."""
    gap = x.l > shift(x.h, 2)
    g = np.maximum.accumulate(np.where(gap, np.arange(x.n), -1))
    before = np.r_[-1, g[:-1]]
    edge, age = pick(x.l, before), np.arange(x.n) - before
    at = (before >= 0) & (age <= life) & (x.l <= edge)
    return once(at, before), before, edge


@rule("gap_return")
def gap_fill(m, side):
    x = m.bars("1h", side)
    at, g, edge = gap_return(x, 20)
    h, start, top = leg(x)
    at = at & (g >= 2) & (edge <= (start + top) / 2) & (edge > start)
    return x, Signal(at, beyond(x, start), top - x.c)


@rule("ten_oclock_gap", "NSXUSD", limit=72)
def gap_ten(m, side):
    x, y = m.bars("5m", side), m.bars("5m", -side)
    hour = (x.clock >= 600) & (x.clock < 660)
    gap = hour & (x.clock >= 610)
    mine, other = gap & (x.l > shift(x.h, 2)), gap & (y.l > shift(y.h, 2))
    day = x.start // DAY_MS
    first = once(mine | other, day) & mine
    g = np.maximum.accumulate(np.where(first, np.arange(x.n), -1))
    before = np.r_[-1, g[:-1]]
    floor = pick(shift(x.l, 2), before)
    at = hour & (before >= 0) & (np.arange(x.n) - before < 12) & (x.l <= pick(x.l, before))
    at &= x.c > floor
    return x, Signal(once(at, before), x.c - floor, 2 * (x.c - floor), out=x.clock == 950)


def last_red(x: Bars, big: bool = False) -> tuple[np.ndarray, ...]:
    """Zone of the last falling bar before a close that breaks the last swing high: bar of the
    break, bottom and top of the zone, and the high of the impulse since."""
    red = np.maximum.accumulate(np.where(x.c < x.o, np.arange(x.n), -1))
    broke = up(x.c, x.swing(1)[1]) & (red >= 0)
    b = np.maximum.accumulate(np.where(broke, np.arange(x.n), -1))
    z = pick(red.astype(float), b)
    j = np.where(np.isfinite(z), z, -1).astype(int)
    return b, pick(x.l, j), pick(x.h, j)


@rule("last_red_box")
def the_box(m, side):
    x = m.bars("1h", side)
    b, floor, top = last_red(x)
    inside = shift(x.l, 2) <= top
    at = (b >= 0) & (np.arange(x.n) - b > 2) & (x.c > x.ema(50)) & inside
    at &= (shift(x.c) > top) & (x.c > shift(x.c)) & (deepest(x, b) > floor)
    stop = beyond(x, floor, 0)
    return x, Signal(once(at, b), stop, 2 * stop)


@rule("order_block")
def order_block(m, side):
    x = m.bars("1h", side)
    b, floor, top = last_red(x)
    b0 = np.r_[-1, b[:-1]]
    floor, top = shift(floor), shift(top)
    at = (b0 >= 0) & (np.arange(x.n) > b0) & (x.c > x.ema(50)) & (x.l <= top) & (x.c > floor)
    high = -deepest(m.bars("1h", -side), b0 - 1)
    return x, Signal(once(at, b0), beyond(x, np.fmin(floor, x.swing(-1)[1])), high - x.c)


@rule("exhaustion")
def exhaustion(m, side):
    x = m.bars("1h", side)
    low, before = x.swing(-1)[1], x.swing(-1, 1)[1]
    at = (low > before) & up(x.c, x.swing(1)[1])
    stop = beyond(x, before)
    return x, Signal(at, stop, stop)


@rule("index_divergence", "NSXUSD", "SPXUSD")
def indices_disagree(m, side):
    """This market makes a lower low that the other does not."""
    x = m.bars("1h", side)
    o = m.other({"NSXUSD": "SPXUSD", "SPXUSD": "NSXUSD"}[m.symbol]).bars("1h", side)
    same = x.take(o, o.swing(-1)[1] > o.swing(-1, 1)[1]) == 1
    low = x.swing(-1)[1]
    at = same & (low < x.swing(-1, 1)[1]) & up(x.c, x.swing(1)[1])
    stop = beyond(x, low)
    return x, Signal(at, stop, 2 * stop)


@rule("figure_at_zone", "currencies", "crypto")
def figure_at_zone(m, side):
    """The reversal figures of §17, at a zone or away from one."""
    x = m.bars("1h", side)
    f = figures.detect(figures.frames(m.m1.select("symbol", "open_time", *figures.BARS)),
                       m.symbol, "1h")  # fmt: skip
    f = f.filter(pl.col("figure").is_in(["double", "head_shoulders", "wedge"]),
                 pl.col("direction") == side).unique("time", keep="first").sort("time")  # fmt: skip
    k = np.searchsorted(x.time, f["time"].dt.epoch("ms").to_numpy())
    stop, goal, at = np.full(x.n, np.nan), np.full(x.n, np.nan), np.zeros(x.n, bool)
    at[k] = True
    stop[k], goal[k] = f["stop"] * np.abs(x.c[k]), f["objective"] * np.abs(x.c[k])
    begun = np.zeros(x.n, bool)  # zones known before the figure, whose own swings do not count
    first = np.searchsorted(x.time, f["first"].dt.epoch("ms").to_numpy())
    begun[k] = x.touches()[np.minimum(first, x.n - 1)] >= 2
    return x, Signal(at, stop, goal, keep=begun)


# Diagonals ------------------------------------------------------------------------------------


def diagonal(x: Bars) -> tuple[np.ndarray, np.ndarray]:
    """Falling line through the last two swing highs, at each bar, and the bar of the second."""
    (b, q), (a, p) = x.swing(1), x.swing(1, 1)
    with np.errstate(invalid="ignore", divide="ignore"):
        line = q + (q - p) / (b - a) * (np.arange(x.n) - b)
    return np.where((a >= 0) & (q < p), line, np.nan), b


@rule("diagonal_and_swing")
def diagonal_and_high(m, side):
    x = m.bars("1h", side)
    line, b = diagonal(x)
    at = (x.c > line) & (shift(x.c) > shift(line)) & (x.c > x.swing(1)[1])
    return x, Signal(once(at, b), flat(x), 2 * flat(x))


@rule("diagonal_break", limit=250)
def diagonal_break(m, side):
    """Break and confirmation; the stop that follows every higher low is an exit at its close."""
    x = m.bars("1h", side)
    line, b = diagonal(x)
    at = (x.c > line) & (shift(x.c) > shift(line)) & (x.c > shift(x.c))
    return x, Signal(once(at, b), beyond(x, low_of(x)), out=x.c < x.swing(-1)[1])


@rule("diagonal_touch")
def diagonal_touch(m, side):
    x = m.bars("1h", side)
    y = m.bars("1h", -side)
    line = -diagonal(y)[0]  # rising line through two lows
    k = x.stoch(5, 3, 3)[0]
    at = within(x.l <= line + 0.25 * x.atr(), 3) & (x.c > line) & up(k, 20)
    stop = beyond(x, np.fmin(low_of(x), line))
    return x, Signal(once(at, diagonal(y)[1]), stop, 2 * stop)


# Retracements ---------------------------------------------------------------------------------


@rule("fib_resume", even=1.0)
def fib_resume(m, side):
    x = m.bars("1h", side)
    h, start, top = leg(x)
    low, size = deepest(x, h), top - start
    at = (low <= top - 0.382 * size) & (low > top - 0.75 * size) & (x.c > shift(x.h)) & (x.c < top)
    return x, Signal(once(at, h), x.c - (top - 0.75 * size), top - x.c)


@rule("golden_zone", limit=576)
def golden_zone(m, side):
    b = m.bars("1h", side)
    h, start, top = leg(b)
    low, size = deepest(b, h), top - start
    at = once((low <= top - 0.618 * size) & (low > top - 0.786 * size), h)
    return follow(m, side, "5m", b, at, top - 0.786 * size, top, 24)


@rule("fib_reclaim", limit=120)
def fib_reclaim(m, side):
    d, x = m.bars("1d", side), m.bars("4h", side)
    h, start, top = leg(d)
    k = x.last(d)
    s, e, first = pick(start, k), pick(top, k), pick(h.astype(float), k)
    first = np.where(np.isfinite(first), first, -1).astype(int)
    since = np.where(first >= 0, np.searchsorted(x.time, d.time[np.maximum(first, 0)]), -1)
    low, size = deepest(x, since), e - s
    at = (low < e - 0.5 * size) & (low > e - 0.75 * size) & up(x.c, e - 0.5 * size)
    return x, Signal(once(at, first), x.c - (e - 0.75 * size), low + 1.272 * size - x.c)


@rule("turn_and_candle")
def turn_and_candle(m, side):
    x = m.bars("1h", side)
    h, start, top = leg(x)
    low, size = deepest(x, h), top - start
    zone = x.touches() >= 2
    at = (low <= top - 0.382 * size) & (low > start) & (x.engulfing | x.rejection) & (x.c < top)
    at &= within(zone, 60)
    deep = low <= top - 0.75 * size
    stop = np.where(deep, beyond(x, start), x.c - (top - 0.75 * size))
    return x, Signal(once(at, h), stop, top - x.c)


@rule("bat_pattern")
def harmonic(m, side):
    """The bat: X and B are lows, A and C highs, and D at 0.886 of XA."""
    x = m.bars("1h", side)
    (cb, c), (ab, a) = x.swing(1), x.swing(1, 1)
    at_low = x.fractals[-1]
    b = x.l[at_low[np.maximum(np.searchsorted(at_low, cb) - 1, 0)]]
    x0 = x.l[at_low[np.maximum(np.searchsorted(at_low, ab) - 1, 0)]]
    size = a - x0
    shape = (a - b >= 0.382 * size) & (a - b <= 0.5 * size) & (c < a) & (ab >= 0)
    shape &= (c - b >= 0.382 * (a - b)) & (c - b <= 0.886 * (a - b))
    d = a - 0.886 * size
    at = shape & (x.l <= d) & (x.c > x0)
    return x, Signal(once(at, cb), beyond(x, x0), d + 0.382 * (a - d) - x.c)


@rule("fib_cluster", limit=10, live=False)
def fib_cluster(m, side):
    """Levels of three impulses, from the last three swing lows to the highest high since."""
    x = m.bars("1h", side)
    near = np.zeros(x.n, int)
    for back in range(3):
        b, start = x.swing(-1, back + 1)
        top = -deepest(m.bars("1h", -side), b)
        size = top - start
        hit = [np.abs(top - f * size - x.l) <= 0.25 * x.atr() for f in (0.382, 0.5, 0.618, 0.75)]
        near += np.any(hit, axis=0) & (b >= 0)
    return x, Signal((near >= 3) & (shift(near) < 3), flat(x))


@rule("fib_time", limit=2, sides=(1,), live=False)
def fib_time(m, side):
    """Not a trade: whether a swing of 2 ATR falls within two bars of the projected one."""
    x = m.bars("1h", side)
    p, known = x.pivots
    at = np.zeros(x.n, bool)
    if len(p) > 2:
        due = p[2:] + np.round(1.618 * (p[1:-1] - p[:-2])).astype(int)
        at[due[(due < x.n) & (due > known[2:])]] = True  # later than what projects it
    return x, Signal(at, flat(x))


@rule("valid_pullback")
def valid_pullback(m, side):
    """Pullbacks that closed below the low of the last rising bar, against the shallower ones."""
    x = m.bars("1h", side)
    red = x.c < x.o
    green = np.maximum.accumulate(np.where(~red, np.arange(x.n), -1))
    lost = x.c < pick(x.l, np.r_[-1, green[:-1]])
    at = (
        (x.c > shift(x.h))
        & within(shift(red) == 1, 1)
        & (x.c > x.ema(50))
        & (x.ema(50) > x.ema(200))
    )
    return x, Signal(at, flat(x), 2 * flat(x), keep=within(lost, 4))


def pullback(x: Bars) -> np.ndarray:
    """Common entry of the filters: a touch of the EMA of 20 and a close above the last high."""
    return within(x.l <= x.ema(20), 3) & up(x.c, shift(x.h)) & (x.c > x.ema(20))


@rule("adx_filter")
def trend_filter(m, side):
    x = m.bars("1h", side)
    return x, Signal(pullback(x), flat(x), 2 * flat(x), keep=(x.c > x.ema(50)) & (x.adx(14) > 30))


@rule("ema50_filter")
def average_filter(m, side):
    x = m.bars("1h", side)
    return x, Signal(pullback(x), flat(x), 2 * flat(x), keep=x.c > x.ema(50))


@rule("crossed_average_filter")
def no_direction(m, side):
    x = m.bars("1h", side)
    above = x.c > x.sma(200)
    crosses = x.roll((above != np.r_[False, above[:-1]]).astype(float), "sum", 50)
    at = pullback(x) & np.isfinite(x.sma(200))
    return x, Signal(at, flat(x), 2 * flat(x), keep=crosses <= 4)


@rule("quiet_break")
def quiet_break(m, side):
    x = m.bars("1h", side)
    at = up(x.c, shift(x.top(20)))
    return x, Signal(at, flat(x), 2 * flat(x), keep=x.adx(15) < 20)


@rule("smaller_frame", limit=960)
def smaller_frame(m, side):
    """A break on 4h, entered at the next break on 15m with its stop and the objective of 4h."""
    b, x = m.bars("4h", side), m.bars("15m", side)
    at = up(b.c, shift(b.top(20)))
    k = x.last(b)
    s = np.maximum.accumulate(np.where(at, np.arange(b.n), -1))
    s = np.where(k >= 0, s[np.maximum(k, 0)], -1)
    good = (s >= 0) & (k - s < 6) & up(x.c, shift(x.top(20)))
    goal = pick(b.c + 2 * flat(b), s) - x.c
    return x, Signal(once(good, s), flat(x), goal)


# Averages and indicators ----------------------------------------------------------------------


@rule("rsi25_sma185", "currencies", sides=(1,), limit=500)
def oversold_uptrend(m, side):
    x = m.bars("15m", side)
    return x, Signal((x.rsi(25) < 30) & (x.c > x.sma(185)), flat(x), 1.5 * flat(x))


@rule("gold_80_280", "XAUUSD", limit=2000, live=False)
def gold_cross(m, side):
    x = m.bars("5m", side)
    return x, Signal(up(x.sma(80), x.sma(280)), 20 * x.atr(), out=x.sma(80) < x.sma(280))


@rule("ema70_band", "currencies", sides=(1,), limit=240)
def average_over_band(m, side):
    x = m.bars("1h", side)
    band = x.sma(60) - x.sd(60)
    return x, Signal(up(x.ema(70), band), 2 * x.atr(60), 4 * x.atr(60))


@rule("deep_fall", "crypto", sides=(1,), limit=120)
def deep_fall(m, side):
    x, d = m.bars("4h", side), m.bars("1d", side)
    gap = d.c / d.ema(25) - 1
    fell = x.take(d, (gap <= -0.2) & (gap >= -0.35) & (d.rsi() < 30)) == 1
    line, signal = x.macd()
    return x, Signal(fell & up(line, signal), beyond(x, x.bottom(12)), out=x.c > x.ema(25))


@rule("six_percent_away", *MAJORS, limit=60, live=False)
def far_from_average(m, side):
    x = m.bars("4h", side)
    gap = (x.c - x.sma(20)) / np.abs(x.sma(20))
    return x, Signal(gap <= -0.06, flat(x), out=gap > -0.05)


@rule("bitcoin_band", "BTCUSDT", sides=(1,), limit=100)
def above_band(m, side):
    x = m.bars("1h", side)
    band = x.sma(20) + 2 * x.sd(20)
    growing = x.atr() > x.roll(x.atr(), "mean", 14)
    at = (x.c > band) & (x.c > x.sma(200)) & growing
    return x, Signal(at, 3.5 * x.atr(), 24.5 * x.atr())


@rule("fear_peak", sides=(1,))
def fear_peak(m, side):
    x = m.bars("1h", side)
    top = x.roll(x.c, "max", 22)
    fear = 100 * (top - x.l) / top
    band = x.roll(fear, "mean", 20) + 2 * x.roll(fear, "std", 20)
    peak = (fear >= band) | (fear >= 0.85 * x.roll(fear, "max", 50))
    k, d = x.stoch(5, 3, 3)
    stop = beyond(x, low_of(x))
    return x, Signal(within(peak, 5) & up(k, d) & (k < 20), stop, 2 * stop)


@rule("band30_rsi13")
def band_and_rsi(m, side):
    x = m.bars("4h", side)
    mid = x.sma(30)
    band = mid - 2 * x.sd(30)
    extreme = (x.l <= band) & (x.rsi(13) < 30)
    at = within(extreme, 3) & up(x.c, band)
    return x, Signal(at, beyond(x, x.bottom(FEW)), mid - x.c)


@rule("macd_3_10")
def fast_macd(m, side):
    x = m.bars("1h", side)
    line = x.ema(3) - x.ema(10)
    signal = x.roll(line, "mean", 16)
    before = shift(line)
    near = (before <= shift(line, 2)) & (before - shift(signal) <= 0.1 * x.atr())
    at = near & (before >= shift(signal)) & (line > before) & (signal > shift(signal))
    at &= x.c > x.sma(200)
    return x, Signal(at, flat(x), x.swing(1)[1] - x.c)


@rule("macd_ema100")
def macd_trend(m, side):
    x = m.bars("1h", side)
    line, signal = x.macd()
    stop = x.c - x.ema(100) + 0.5 * x.atr()
    return x, Signal(up(line, signal) & (x.c > x.ema(100)), stop, 2 * stop)


@rule("pullback_20_200")
def average_pullback(m, side):
    x = m.bars("1h", side)
    k = x.stoch(14, 3, 3)[0]
    at = within((x.l <= x.ema(20)) & (k < 20), FEW) & up(x.c, shift(x.h)) & (x.c > x.ema(200))
    stop = beyond(x, low_of(x))
    return x, Signal(at, stop, 3 * stop)


@rule("vwap_pullback", "crypto", limit=96)
def vwap_pullback(m, side):
    x = m.bars("15m", side)
    line, _, day = vwap(x)
    at = (shift(x.c) > shift(line)) & (x.l <= line) & (x.c > line) & (shift(day) == day)
    stop = beyond(x, np.fmin(line, x.bottom(FEW)))
    return x, Signal(at, stop, 2 * stop)


@rule("vwap_band", "crypto", limit=288)
def vwap_band(m, side):
    x = m.bars("5m", side)
    line, dev, _ = vwap(x)
    at = within(x.l <= line - dev, 2) & x.engulfing & (dev > 0)
    return x, Signal(at, beyond(x, x.bottom(FEW), 0.5), line - x.c)


@rule("vwap_ema9", "crypto", limit=288)
def vwap_cross(m, side):
    x = m.bars("5m", side)
    line, _, day = vwap(x)
    at = (x.ema(9) > line) & (shift(x.ema(9)) <= shift(line)) & (shift(day) == day)
    stop = (x.c - x.swing(-1)[1]) / 3
    return x, Signal(at, stop, 3 * stop)


@rule("three_averages", "EURUSD", "GRXEUR", limit=240)
def three_averages(m, side):
    x = m.bars("1m", side)
    a, b, c = x.ema(50), x.ema(100), x.ema(150)
    open_at = 180  # New York: 8:00 in London and 9:00 in Frankfurt
    at = (a > b) & (b > c) & up(x.c, a) & (x.roll(x.c - b, "min", 30) > 0)
    at &= (x.clock >= open_at) & (x.clock < open_at + 180) & (x.l > c)
    stop = beyond(x, x.bottom(30))
    return x, Signal(at, stop, 1.5 * stop)


@rule("rsi_21_30", sides=(1,), limit=240)
def rsi_band(m, side):
    x = m.bars("1h", side)
    r = shift(x.rsi())
    at = (r >= 21) & (r <= 30) & (x.rsi() > 30)
    return x, Signal(at, 0.0034 * x.c, 0.0068 * x.c)


@rule("three_sigma_band")
def wide_band(m, side):
    x = m.bars("1h", side)
    mid = x.sma(20)
    at = (x.l <= mid - 3 * x.sd(20)) & (np.abs(mid - shift(mid, 20)) < 0.5 * x.atr())
    return x, Signal(at, flat(x), mid - x.c)


@rule("rsi_far_from_ema")
def far_and_oversold(m, side):
    x = m.bars("1h", side)
    e = x.ema(50)
    at = (x.rsi() < 30) & (shift(x.rsi()) >= 30) & (x.c < e - 3 * x.atr())
    return x, Signal(at, flat(x), e - x.c)


@rule("rsi_50")
def rsi_half(m, side):
    x = m.bars("4h", side)
    return x, Signal(up(x.rsi(), 50.0) & (x.c > x.ema(200)), flat(x), 2 * flat(x))


@rule("rsi_at_zone")
def rsi_zone(m, side):
    x = m.bars("1h", side)
    stop = beyond(x, low_of(x))
    at = within(x.rsi() < 30, 2) & (x.touches() >= 2) & x.engulfing
    return x, Signal(at, stop, 2 * stop)


@rule("rsi3_adx5")
def scalp(m, side):
    x = m.bars("5m", side)
    at = up(x.rsi(3), 20.0) & (x.c > x.o) & (x.c > x.ema(50)) & (x.adx(5) > 30)
    at &= x.body >= x.width / 2
    return x, Signal(at, x.c - x.l, 1.5 * (x.c - x.l))


@rule("macd_divergence")
def macd_divergence(m, side):
    x = m.bars("1h", side)
    line, signal = x.macd()
    (b, low), (a, before) = x.swing(-1), x.swing(-1, 1)
    at = (low < before) & (pick(line, b) > pick(line, a)) & up(line, signal)
    stop = beyond(x, np.fmin(low, x.bottom(FEW)))
    return x, Signal(once(at, b), stop, 2 * stop)


@rule("impulse_macd")
def dead_zone(m, side):
    """Distance from a fast average to a channel of slow averages, zero inside it."""
    x = m.bars("1h", side)
    h, low = (rma_of(v, 34) for v in (x.h, x.l))
    mid = (x.h + x.l + x.c) / 3
    e = x.smooth(mid, 34)
    fast = 2 * e - x.smooth(e, 34)
    line = np.where(fast > h, fast - h, np.where(fast < low, fast - low, 0.0))
    signal = x.roll(line, "mean", 9)
    floor = shift(pl.Series(line).rolling_quantile(0.1, "linear", 500).fill_null(np.nan).to_numpy())
    stop = beyond(x, low_of(x))
    return x, Signal(up(line, signal) & (line < floor), stop, 1.5 * stop)


def rma_of(v: np.ndarray, n: int) -> np.ndarray:
    return (
        pl.Series(v).ewm_mean(alpha=1 / n, adjust=False, min_samples=n).fill_null(np.nan).to_numpy()
    )


def heikin(o, h, low, c) -> tuple[np.ndarray, ...]:
    close = (o + h + low + c) / 4
    opened = np.empty(len(o))
    prev = np.nan
    for t in range(len(o)):
        prev = (
            (o[t] + c[t]) / 2
            if np.isnan(prev) or np.isnan(close[t - 1])
            else (prev + close[t - 1]) / 2
        )
        opened[t] = prev
    return opened, np.fmax(h, np.fmax(opened, close)), np.fmin(low, np.fmin(opened, close)), close


@rule("heikin_smooth")
def heikin_smooth(m, side):
    x = m.bars("1h", side)
    o, h, low, c = heikin(*(x.smooth(v, 10) for v in (x.o, x.h, x.l, x.c)))
    green = c > o
    since = np.maximum.accumulate(np.where(green & ~np.r_[False, green[:-1]], np.arange(x.n), -1))
    dipped = shift(x.l) <= shift(h)
    at = (
        green
        & (since >= 0)
        & (np.arange(x.n) > since)
        & dipped
        & (shift(x.c) < shift(x.o))
        & (x.c > x.o)
    )
    stop = beyond(x, low_of(x))
    return x, Signal(once(at, since), stop, 2 * stop)


@rule("heikin_doji")
def heikin_doji(m, side):
    x = m.bars("4h", side)
    o, h, low, c = heikin(x.o, x.h, x.l, x.c)
    doji = np.abs(c - o) <= 0.1 * (h - low)
    clean = (c < o) & (h <= np.maximum(o, c) + 1e-12)  # falling, without an upper shadow
    at = (c > o) & (shift(c) > shift(o)) & (shift(doji, 2) == 1) & (shift(clean, 3) == 1)
    at &= within(x.stoch(14, 3, 3)[0] < 20, FEW)
    stop = beyond(x, low_of(x))
    return x, Signal(at, stop, 2 * stop)


@rule("currency_strength", "currencies", limit=20, live=False)
def strongest_weakest(m, side):
    """Strength of a currency: where it is within its last 20 bars against each of the other seven,
    from -100 to 100, averaged. The source does not give the formula of its index."""
    x = m.bars("4h", side)
    level = {"USD": np.zeros(x.n)}
    for s in figures.GROUP:
        if group_of(s) == "currencies":
            b = (m if s == m.symbol else m.other(s)).bars("4h", 1)
            p = np.log(x.take(b, b.c))
            level[s[3:] if s[:3] == "USD" else s[:3]] = -p if s[:3] == "USD" else p

    def strength(name: str) -> np.ndarray:
        out = []
        for other in level:
            if other != name:
                p = level[name] - level[other]
                low, high = x.roll(p, "min", 20), x.roll(p, "max", 20)
                out.append(200 * (p - low) / (high - low) - 100)
        return np.mean(out, axis=0)

    base, quote = strength(m.symbol[:3]), strength(m.symbol[3:])
    cheap = (base < -50) & (quote > 50) if side == 1 else (base > 50) & (quote < -50)
    return x, Signal(cheap, flat(x))


# Dates and single markets ---------------------------------------------------------------------


@rule("value_area", "crypto", limit=1, live=False)
def value_area(m, side):
    """The most traded price of the day against the area with 70 % of the volume of the day before.
    Fifty price steps a day."""
    x, y = m.bars("1d", side), m.bars("5m", 1)
    day = np.searchsorted(x.start, y.start, "right") - 1
    typical = (y.h + y.l + y.c) / 3
    poc, high, low = (np.full(x.n, np.nan) for _ in range(3))
    edges = np.searchsorted(day, np.arange(x.n + 1))
    for d in range(x.n):
        p, v = typical[edges[d] : edges[d + 1]], y.v[edges[d] : edges[d + 1]]
        if len(p) < 100 or p.max() <= p.min():
            continue
        traded, at = np.histogram(p, 50, weights=v)
        a = z = int(traded.argmax())
        poc[d] = (at[a] + at[a + 1]) / 2
        while traded[a : z + 1].sum() < 0.7 * traded.sum():
            left, right = traded[a - 1] if a else -1, traded[z + 1] if z < 49 else -1
            a, z = (a - 1, z) if left > right else (a, z + 1)
        low[d], high[d] = at[a], at[z + 1]
    at = poc > shift(high) if side == 1 else poc < shift(low)
    return x, Signal(at, flat(x))


def dates(x: Bars) -> pl.Series:
    return pl.Series(x.time).cast(pl.Datetime("ms")).dt.date()


@rule("bnb_trend", "BNBUSDT", sides=(1,), limit=60)
def long_trend(m, side):
    x = m.bars("1d", side)
    return x, Signal((x.c > shift(x.c, 60)) & (x.c > 1.005 * shift(x.c, 14)), 3 * x.atr())


TREASURY = DATA / "taught" / "2026-12-28"
TREASURY_SHA = "31c5f61b52694e707bea3c906f33e7c0469e0bbe5219f00df4e590965af59a03"


def breakeven() -> pl.DataFrame:
    """Expected inflation: the ten-year par yield less the ten-year real one, by day."""
    raw = {f.name: f.read_bytes() for f in sorted(TREASURY.glob("*.csv"))}
    if hashlib.sha256(b"".join(raw.values())).hexdigest() != TREASURY_SHA:
        raise ValueError("the copy of the yields has changed")
    out = {}
    for kind in ("nominal", "real"):
        tables = [pl.read_csv(v, infer_schema=False) for k, v in raw.items() if k.startswith(kind)]
        column = next(c for c in tables[0].columns if c.upper() == "10 YR")
        out[kind] = pl.concat([
            t.select(date=pl.col("Date").str.to_date("%m/%d/%Y"),
                     rate=pl.col(column).cast(pl.Float64, strict=False)) for t in tables
        ]).drop_nulls()  # fmt: skip
    both = out["nominal"].join(out["real"], on="date", suffix="_real").sort("date")
    return both.select("date", rate=pl.col("rate") - pl.col("rate_real"))


@rule("pound_inflation", "GBPUSD", sides=(1,), limit=40)
def expected_inflation(m, side):
    """Ten-year nominal less real yield, from the US Treasury, known the day after."""
    x = m.bars("30m", side)
    d = breakeven().filter(pl.col("date") < pl.date(2015, 1, 1))
    change = d["rate"].diff().fill_null(0).to_numpy()
    wide = change > shift(pl.Series(change).rolling_std(250).fill_null(np.nan).to_numpy())
    known = (d["date"].cast(pl.Datetime("ms")).dt.epoch("ms") + 2 * DAY_MS).to_numpy()
    k = np.searchsorted(known, x.time, "right") - 1
    fresh = x.time - pick(known.astype(float), k) < DAY_MS
    at = (
        fresh
        & (pick(wide.astype(float), k) == 1)
        & (x.l <= x.sma(30))
        & (shift(x.c) > shift(x.sma(30)))
    )
    return x, Signal(at, 3.5 * x.atr(), x.top(10) - x.c)


@rule("three_falls", "US", sides=(1,), limit=60, live=False)
def three_falls(m, side):
    x = m.bars("1d", side)
    at = (x.c < shift(x.c)) & (shift(x.c) < shift(x.c, 2)) & (shift(x.c, 2) < shift(x.c, 3))
    return x, Signal(at & (x.c > x.sma(200)), flat(x), out=x.c > x.sma(5))


@rule("month_start", "US", sides=(1,), limit=60)
def month_start(m, side):
    x = m.bars("1d", side)
    d = dates(x)
    early = (d.dt.day() <= 12).to_numpy() & (d.dt.weekday() != 5).to_numpy()
    high, low = x.top(14), x.bottom(14)
    at = early & (x.c > shift(x.c)) & (x.c < high - 0.2 * (high - low))
    month = (d.dt.year() * 12 + d.dt.month()).to_numpy()
    return x, Signal(once(at, month), 0.025 * x.c, 1e-4 * x.c)


@rule("month_end", "US", sides=(1,), limit=12, live=False)
def month_end(m, side):
    x = m.bars("1d", side)
    d = dates(x)
    month = (d.dt.year() * 12 + d.dt.month()).to_numpy()
    last = np.r_[month[1:] != month[:-1], True]
    # bought at the close of the 20th or the next session: the signal is the session before
    at = once(np.r_[(d.dt.day() >= 20).to_numpy()[1:], False], np.r_[month[1:], 0])
    return x, Signal(at, flat(x), out=np.r_[last[1:], True])


@rule("friday_extreme", "currencies", "indices", "metals", limit=1, live=False)
def friday_high(m, side):
    x = m.bars("1d", side)
    friday = (dates(x).dt.weekday() == 5).to_numpy()
    return x, Signal(friday & (x.c >= shift(x.roll(x.c, "max", 20))), flat(x))


@rule("gold_friday", "XAUUSD", limit=1, sides=(1,), live=False, days=True)
def gold_friday(m, side):
    x = m.bars("1d", side)
    return x, Signal((dates(x).dt.weekday() == 4).to_numpy(), flat(x))


@rule("moon", "US", "crypto", limit=14, live=False)
def moon(m, side):
    """Fifteen days around each new moon for longs, around each full moon for shorts."""
    x = m.bars("1d", side)
    phase = ((x.time - NEW_MOON) / DAY_MS / MONTH_DAYS + (0 if side == 1 else 0.5)) % 1
    before = phase >= 1 - 7.5 / MONTH_DAYS
    return x, Signal(before & ~np.r_[True, before[:-1]], flat(x))


# What the exit adds, on one common entry ------------------------------------------------------

BASE = {"limit": 60, "even": None, "parts": ((1.0, 1.0, None),), "average": None, "add": False}
MANAGED = {  # what changes against the stop of 2 ATR and the objective of twice the risk
    "stop to the entry at 1 R": {"even": 1.0},
    "three quarters at 1 R": {"parts": ((0.75, 0.5, None), (0.25, 1.0, None))},
    "exit at the EMA of 20": {"average": 20},
    "exit at the EMA of 50": {"average": 50},
    "add half at 1 R": {"even": 1.0, "add": True},
}


def common_entry(m: Market, side: int) -> tuple[Bars, Signal]:
    """A close above the last 20 highs, on the right side of the EMA of 50, on 1h."""
    x = m.bars("1h", side)
    return x, Signal(up(x.c, shift(x.top(20))) & (x.c > x.ema(50)), flat(x), 2 * flat(x))
