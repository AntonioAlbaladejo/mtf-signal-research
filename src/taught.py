"""Bars, indicators and exits for the rules of PROTOCOL §38 (`src.taught_rules`, `src.taught_map`).

A `Bars` holds one market and timeframe seen from one side: for shorts every price is negated, so
each rule is written once, for longs. All of it is causal: a value at bar t uses bars up to t, and a
trade decided at the close of t opens at the open of t+1.
"""

from datetime import timedelta
from functools import cache, cached_property

import numpy as np
import polars as pl

from src import closes, figures, indices, markets
from src.cells import CRYPTO_END, STOCKS_END
from src.data import scan
from src.indicators import atr, ema, rma, rsi
from src.level_map import crypto_costs
from src.reversal import BARS, minutes
from src.signals import swings
from src.universe import UNIVERSE

SIZE = {"1m": 1, "5m": 5, "15m": 15, "30m": 30, "1h": 60, "4h": 240, "1d": 1440, "1w": 10080}
STOCK_COST = 5e-4  # round trip in the US stock index: twice the older figure of src.flows
LONG_FUNDING = 0.11  # a year, what a long in crypto pays at the exchange's base rate
FRACTAL = 2  # bars on each side of a swing, the source's own definition
NEAR, SEEN, KEPT = 0.5, 250, 40  # zone: ATRs, bars and swings of each kind that are remembered


def group(symbol: str) -> str:
    return "stocks" if symbol == "US" else figures.GROUP.get(symbol, "crypto")


def shift(x: np.ndarray, n: int = 1) -> np.ndarray:
    return np.r_[np.full(n, np.nan), x[: len(x) - n]] if n else x


class Bars:
    def __init__(self, raw: dict[str, np.ndarray], side: int = 1):
        self.side, self.raw = side, raw
        self.start, self.time = raw["start"], raw["time"]  # epoch ms of the opening and the close
        self.v = raw.get("volume")
        high, low = ("high", "low") if side == 1 else ("low", "high")
        self.o, self.c = side * raw["open"], side * raw["close"]
        self.h, self.l = side * raw[high], side * raw[low]
        self.n = len(self.c)
        for name in ("ema", "atr", "rsi", "stoch", "adx", "macd", "touches", "swing"):
            setattr(self, name, cache(getattr(self, name)))

    def of(self, e: pl.Expr) -> np.ndarray:
        prices = {"open": self.o, "high": self.h, "low": self.l, "close": self.c}
        return (
            pl.DataFrame(prices).select(e.cast(pl.Float64).fill_null(np.nan)).to_series().to_numpy()
        )

    def roll(self, x: np.ndarray, how: str, n: int) -> np.ndarray:
        s = pl.Series(x).fill_nan(None)
        return getattr(s, f"rolling_{how}")(n).fill_null(np.nan).to_numpy()

    def smooth(self, x: np.ndarray, n: int) -> np.ndarray:
        return (
            pl.select(ema(pl.lit(pl.Series(x).fill_nan(None)), n))[:, 0]
            .fill_null(np.nan)
            .to_numpy()
        )  # noqa: E501

    def ema(self, n: int) -> np.ndarray:
        return self.of(ema(pl.col("close"), n))

    def sma(self, n: int) -> np.ndarray:
        return self.roll(self.c, "mean", n)

    def sd(self, n: int) -> np.ndarray:
        return self.roll(self.c, "std", n)

    def atr(self, n: int = 14) -> np.ndarray:
        return self.of(atr(n))

    def rsi(self, n: int = 14) -> np.ndarray:
        return self.of(rsi(n))

    def top(self, n: int) -> np.ndarray:
        return self.roll(self.h, "max", n)

    def bottom(self, n: int) -> np.ndarray:
        return self.roll(self.l, "min", n)

    def stoch(self, k: int, slow: int, d: int) -> tuple[np.ndarray, np.ndarray]:
        low, width = self.bottom(k), self.top(k) - self.bottom(k)
        with np.errstate(invalid="ignore", divide="ignore"):
            raw = np.where(
                width > 0, 100 * (self.c - low) / width, np.where(width == 0, 50, np.nan)
            )
        fast = self.roll(raw, "mean", slow)
        return fast, self.roll(fast, "mean", d)

    def adx(self, n: int) -> np.ndarray:
        up, down = pl.col("high").diff(), -pl.col("low").diff()
        plus = pl.when((up > down) & (up > 0)).then(up).otherwise(0.0)
        minus = pl.when((down > up) & (down > 0)).then(down).otherwise(0.0)
        p, m = self.of(rma(plus, n)), self.of(rma(minus, n))
        with np.errstate(invalid="ignore", divide="ignore"):
            dx = np.nan_to_num(100 * np.abs(p - m) / (p + m))
        return pl.select(rma(pl.lit(pl.Series(dx)), n))[:, 0].fill_null(np.nan).to_numpy()

    def macd(self, fast: int = 12, slow: int = 26, signal: int = 9) -> tuple[np.ndarray, ...]:
        line = self.ema(fast) - self.ema(slow)
        return line, self.smooth(line, signal)

    # Candles
    @cached_property
    def body(self) -> np.ndarray:
        return np.abs(self.c - self.o)

    @cached_property
    def width(self) -> np.ndarray:
        return self.h - self.l

    @cached_property
    def engulfing(self) -> np.ndarray:
        """A rising body that covers the falling body before it."""
        o, c = shift(self.o), shift(self.c)
        return (c < o) & (self.c > self.o) & (self.o <= c) & (self.c >= o) & (self.body > o - c)

    @cached_property
    def rejection(self) -> np.ndarray:
        """A lower shadow of at least twice the body, and longer than the upper one."""
        under = np.minimum(self.o, self.c) - self.l
        return (
            (under >= 2 * self.body) & (under > self.h - np.maximum(self.o, self.c)) & (under > 0)
        )

    @cached_property
    def slowdown(self) -> np.ndarray:
        """Body over range: the last three bars against the ten before."""
        share = np.where(self.width > 0, self.body / np.where(self.width > 0, self.width, 1), 0)
        return self.roll(share, "mean", 3) / shift(self.roll(share, "mean", 10), 3)

    # Swings of five bars, known FRACTAL bars later
    @cached_property
    def fractals(self) -> dict[int, np.ndarray]:
        out = {}
        for kind, x in ((1, self.h), (-1, -self.l)):
            good = np.zeros(self.n, bool)
            k, mid = FRACTAL, x[FRACTAL : self.n - FRACTAL]
            sides = [x[k - i : self.n - k - i] for i in (*range(-k, 0), *range(1, k + 1))]
            good[k : self.n - k] = np.all([mid > s for s in sides], axis=0)
            out[kind] = np.flatnonzero(good)
        return out

    def swing(self, kind: int, back: int = 0) -> tuple[np.ndarray, np.ndarray]:
        """Bar and price of the last high (1) or low (-1) known at each bar, or `back` before it."""
        at = self.fractals[kind]
        k = np.searchsorted(at + FRACTAL, np.arange(self.n), "right") - 1 - back
        if not len(at):
            return np.full(self.n, -1), np.full(self.n, np.nan)
        price = (self.h if kind == 1 else self.l)[at]
        return np.where(k >= 0, at[np.maximum(k, 0)], -1), np.where(
            k >= 0, price[np.maximum(k, 0)], np.nan
        )

    def recent(self, t: np.ndarray, kinds: tuple[int, ...] = (1, -1)) -> np.ndarray:
        """Prices of the last KEPT swings of each kind known at `t`, at most SEEN bars old."""
        out = []
        for kind in kinds:
            at = self.fractals[kind]
            price = (self.h if kind == 1 else self.l)[at]
            k = np.searchsorted(at + FRACTAL, t, "right")[:, None] - 1 - np.arange(KEPT)
            j = np.maximum(k, 0)
            good = (k >= 0) & (len(at) > 0)
            if len(at):
                good &= at[j] >= t[:, None] - SEEN
                out.append(np.where(good, price[j], np.nan))
            else:
                out.append(np.full(k.shape, np.nan))
        return np.hstack(out)

    def touches(self) -> np.ndarray:
        """Earlier swings within NEAR ATR of each bar's low: a zone needs two."""
        unit = NEAR * self.atr()
        out = np.zeros(self.n, int)
        for first in range(0, self.n, 50_000):
            t = np.arange(first, min(first + 50_000, self.n))
            near = np.abs(self.recent(t - 1) - self.l[t, None])
            out[t] = (near <= unit[t, None]).sum(1)
        return out

    @cached_property
    def broken(self) -> tuple[np.ndarray, np.ndarray]:
        """Whether each close crosses upwards a zone of two swings, and its highest price."""
        before = shift(self.c)
        level = np.full(self.n, np.nan)
        for first in range(0, self.n, 20_000):
            t = np.arange(max(first, 1), min(first + 20_000, self.n))
            t = t[self.c[t] > before[t]]
            p = self.recent(t - 1)
            for j in range(KEPT):  # each high as the candidate
                high = p[:, j]
                inside = (before[t] <= high) & (high < self.c[t])
                rows = np.flatnonzero(inside)
                enough = (
                    np.abs(p[rows] - high[rows, None]) <= NEAR * self.atr()[t[rows], None]
                ).sum(1)
                good = rows[enough >= 2]
                level[t[good]] = np.fmax(level[t[good]], high[good])
        return np.isfinite(level), level

    @cached_property
    def pivots(self) -> np.ndarray:
        """Swings of 2 ATR: their extreme bars, and the bars at which they are known."""
        found = swings(self.h, self.l, self.atr(), 2.0)
        return np.array([(p[0], p[2]) for p in found], int).reshape(-1, 2).T

    def last(self, big: "Bars") -> np.ndarray:
        """Index of the latest bar of `big` closed by the close of each bar here; -1 before."""
        return np.searchsorted(big.time, self.time, "right") - 1

    def take(self, big: "Bars", x: np.ndarray) -> np.ndarray:
        k = self.last(big)
        return np.where(k >= 0, x[np.maximum(k, 0)].astype(float), np.nan)

    @cached_property
    def clock(self) -> np.ndarray:
        """Minute of the day in New York at which each bar opens."""
        t = pl.Series(self.start).cast(pl.Datetime("ms", "UTC")).dt.convert_time_zone(markets.NY)
        return (t.dt.hour().cast(pl.Int32) * 60 + t.dt.minute()).to_numpy()

    def next_true(self, flag: np.ndarray) -> np.ndarray:
        """First bar at or after each one with the flag; `n` if there is none."""
        at = np.flatnonzero(flag)
        return np.r_[at, self.n][np.searchsorted(at, np.arange(self.n))]


class Market:
    """The minutes of one symbol and its bars of every timeframe, from either side."""

    def __init__(self, symbol: str, m1: pl.DataFrame | None = None):
        self.symbol, self.group = symbol, group(symbol)
        self.m1 = m1 if m1 is not None else self.read()
        self.bars = cache(self.bars)
        self.raw = cache(self.raw)
        self.other = cache(self.other)

    def read(self) -> pl.DataFrame:
        if self.group == "stocks":
            return stocks()
        if self.group != "crypto":
            return minutes(self.symbol)
        lf = scan("klines/1m", [self.symbol])
        return (
            lf.filter(pl.col("open_time") < CRYPTO_END, pl.col("volume") > 0)
            .with_columns(time=pl.col("open_time").dt.offset_by("1m"))
            .select("symbol", "open_time", "time", *BARS, "volume")
            .sort("open_time")
            .collect()
        )

    def other(self, symbol: str) -> "Market":
        """Another market of the same kind, with its bars of 1h and longer only."""
        m = Market(symbol)
        m.m1 = None if m.long else m.m1  # built first: the minutes of six pairs take gigabytes
        return m

    def raw(self, tf: str) -> dict[str, np.ndarray]:
        ohlc = [pl.col("open").first(), pl.col("high").max(), pl.col("low").min(),
                pl.col("close").last()]  # fmt: skip
        if self.group == "crypto":
            ohlc.append(pl.col("volume").sum())
        if self.group == "stocks" and tf == "1d" or tf == "1m":
            b = self.m1
        elif self.group in ("crypto", "stocks") or SIZE[tf] < 60:
            b = (
                self.m1.set_sorted("open_time")
                .group_by_dynamic("open_time", every=tf)
                .agg(*ohlc)
                .with_columns(time=pl.col("open_time").dt.offset_by(tf))
            )
        else:
            b = dict(zip(("1h", "4h", "1d"), self.long, strict=True))[tf]
        out = {c: b[c].cast(pl.Float64).to_numpy() for c in [*BARS, "volume"] if c in b.columns}
        return out | {
            "start": b["open_time"].dt.epoch("ms").to_numpy(),
            "time": b["time"].dt.epoch("ms").to_numpy(),
        }

    @cached_property
    def long(self) -> tuple[pl.DataFrame, ...]:
        return markets.bars(self.m1.drop("time").lazy())

    def bars(self, tf: str, side: int = 1) -> Bars:
        return Bars(self.raw(tf), side)

    @cached_property
    def cost(self) -> float:
        if self.group == "stocks":
            return STOCK_COST
        crypto = self.group == "crypto"
        return crypto_costs()[self.symbol] if crypto else markets.round_trip(self.symbol)

    def carry(self, side: int) -> float:
        """Yearly charge of a held position; zero for excess returns and for shorts in crypto."""
        if self.group == "crypto":
            return LONG_FUNDING if side == 1 else 0.0
        return 0.0 if self.group == "stocks" else markets.FINANCING[self.symbol]

    def allowed(self, x: Bars, limit: int) -> np.ndarray:
        """Bars at which a trade may start: the coin is in the universe, and no expiry of the index
        falls next to the entry or before the limit."""
        good = np.ones(x.n, bool)
        day = pl.Series(x.time).cast(pl.Datetime("ms")).dt.date()
        if self.group == "crypto":
            months = pl.read_parquet(UNIVERSE).filter(pl.col("symbol") == self.symbol)["month"]
            good = day.dt.truncate("1mo").is_in(months.cast(pl.Date).implode()).to_numpy().copy()
        if self.group == "indices":
            days = day.unique().sort().to_list()
            steps = pl.Series(sorted(closes.expiries(self.symbol, days)))
            until = day.gather(np.minimum(np.arange(x.n) + 1 + limit, x.n - 1))
            near = timedelta(days=1)
            k = np.searchsorted(steps.to_numpy(), (day - near).to_numpy())
            following = steps.extend_constant(days[-1] + timedelta(days=999), 1).gather(k)
            good = (following > until + near).to_numpy().copy()
        return good


def stocks() -> pl.DataFrame:
    """The US market in excess of the bill, by its closes. The entry after a signal is one session
    later, because the closes of those years include prices of shares that had not traded."""
    d = indices.research().filter(pl.col("date") < STOCKS_END)
    level = (1 + d["mkt_rf"]).cum_prod()
    day = d["date"].cast(pl.Datetime("ms")).dt.replace_time_zone("UTC")
    return pl.DataFrame({"symbol": ["US"] * len(d), "open_time": day, "time": day}).with_columns(
        pl.Series(c, level) for c in BARS
    )


def simulate(
    x: Bars, b: np.ndarray, stop: np.ndarray, goal: np.ndarray, end: np.ndarray,
    live: bool = True, even: float | None = None, m1: Bars | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:  # fmt: skip
    """Gross result in units of `stop`, bars held, and whether the stop went to the entry.

    `stop` and `goal` are fractions of the entry price, the open of bar b + 1; `end` is the bar at
    whose open the trade is closed. `live` false measures without a stop. With `even`, the stop goes
    to the entry from the bar after a gain of that many risks. If a bar reaches both limits its
    minutes decide, and within a minute the stop comes first. A gap fills at the open.
    """
    i = b + 1
    entry = x.o[i]
    unit = stop * np.abs(entry)
    low = entry - unit if live else np.full(len(b), -np.inf)
    high = entry + goal * np.abs(entry)
    out, held = x.o[end].copy(), end - i
    moved = np.zeros(len(b), bool)
    active = np.flatnonzero(end > i) if live or np.isfinite(goal).any() else np.empty(0, int)
    bar = i.copy()
    while active.size:
        k = bar[active]
        o, h, lo = x.o[k], x.h[k], x.l[k]
        s, g = low[active], high[active]
        stopped, reached = lo <= s, h >= g
        both = stopped & reached
        if both.any():
            j = np.flatnonzero(both)
            stopped[j] = first_stop(x, m1, k[j], s[j], g[j])
        done = stopped | reached
        price = np.where(stopped, np.minimum(o, s), np.maximum(o, g))
        out[active[done]] = price[done]
        held[active[done]] = k[done] - i[active[done]]
        if even is not None:
            up = ~done & (h >= entry[active] + even * unit[active])
            moved[active[up]] = True
            low[active[up]] = np.maximum(low[active[up]], entry[active[up]])
        bar[active] += 1
        active = active[~done]
        active = active[bar[active] < end[active]]
    return (out - entry) / unit, held, moved


def first_stop(x: Bars, m1: Bars | None, k, s, g) -> np.ndarray:
    """Whether the stop comes before the objective inside bars that reach both."""
    out = np.where(x.o[k] >= g, False, True)
    if m1 is None:
        return out
    ask = np.flatnonzero((x.o[k] > s) & (x.o[k] < g))
    for part in np.array_split(ask, len(ask) // 5_000 + 1):
        if not part.size:
            continue
        a = np.searchsorted(m1.start, x.start[k[part]])
        z = np.searchsorted(m1.start, x.time[k[part]])
        at = np.minimum(a[:, None] + np.arange(max((z - a).max(), 1)), m1.n - 1)
        inside = at < z[:, None]
        hit_s = (m1.l[at] <= s[part, None]) & inside
        hit_g = (m1.h[at] >= g[part, None]) & inside
        never = at.shape[1]
        first_s = np.where(hit_s.any(1), hit_s.argmax(1), never)
        first_g = np.where(hit_g.any(1), hit_g.argmax(1), never)
        out[part] = first_s <= first_g
    return out
