"""Multi-timeframe price-action setups: direction on 1d and 4h, zone on 4h, entry on 15m.

Three setups, each with its own entry, invalidation and position management. The detectors read
closed bars only and return one row per signal: symbol, time (the close of the 15m trigger bar),
direction, `stop` and `objective` (fractions of the trigger's close), and the levels they used.

    pullback    a trend's retracement to the volume node of its last impulse, ended by a 15m break
                of structure
    retest      a broken 4h swing level, revisited and rejected by a 15m candle
    trap        a sweep beyond the edge of a 4h range that closes back inside within hours

    uv run python -m src.price_action    # writes data/events/price_action.parquet; counts only

Shorts are longs on mirrored prices. Nothing here computes a return after a signal.
"""

from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context

import numpy as np
import polars as pl

from src.backtest import scale_out
from src.bars import asof
from src.data import scan
from src.events import OUT
from src.indicators import atr
from src.signals import zigzag
from src.universe import UNIVERSE

PATH = OUT / "price_action.parquet"
K = 2  # every swing is a 2-ATR swing of its own timeframe
MIN_STOP = 0.008  # closer stops are skipped: a round trip costs about 0.1 % of notional
BINS, HOUR = 24, 4  # rows of the volume profile; 15m bars in an hour
IMPULSE = 3.0  # pullback: least height of the impulse, in ATR(4h)
RETEST = 72 * HOUR  # retest: bars after the breakout in which the level may be revisited
SWEEP, DEPTH = 4 * HOUR, 1.0  # trap: most bars, and most ATR(4h), beyond the edge
MIN_REWARD = {"pullback": 1.0, "retest": 0.0, "trap": 1.5}  # least objective, in stops
LEVELS = ["from", "low", "high", "level"]
SCHEMA = {"setup": pl.String, "bar": pl.Int64, "direction": pl.Int64, "stop": pl.Float64,
          "objective": pl.Float64} | dict.fromkeys(LEVELS, pl.Float64)  # fmt: skip


def structure(bars: pl.DataFrame, k: float = K) -> pl.DataFrame:
    """Market structure known at each bar's close.

    `high` and `low` become the last confirmed swings, dated by `high_at` and `low_at`, the close
    of the bar of each extreme. `trend` is +1 while the last two highs and the last two lows rise
    and the close holds above the last low, -1 in the mirrored case and 0 otherwise; it is null
    until two swings of each kind exist.
    """
    pivots = zigzag(bars, k)
    out = bars.select("symbol", "time", "close")
    for name, kind in (("high", 1), ("low", -1)):
        swing = pivots.filter(pl.col("kind") == kind).select(
            "symbol",
            pl.col("price").alias(name),
            pl.col("time").alias(f"{name}_at"),
            pl.col("price").diff().over("symbol").alias(f"{name}_step"),
            time="confirmed_at",
        )
        out = out.sort("time").join_asof(
            swing.sort("time"), on="time", by="symbol", check_sortedness=False
        )
    rising = (pl.col("high_step") > 0) & (pl.col("low_step") > 0)
    falling = (pl.col("high_step") < 0) & (pl.col("low_step") < 0)
    return out.sort("symbol", "time").with_columns(
        trend=pl.when(pl.col("high_step").is_null() | pl.col("low_step").is_null())
        .then(None)
        .when(rising & (pl.col("close") >= pl.col("low")))
        .then(1)
        .when(falling & (pl.col("close") <= pl.col("high")))
        .then(-1)
        .otherwise(0)
    )


def context(
    m15: pl.DataFrame, h1: pl.DataFrame, h4: pl.DataFrame, d1: pl.DataFrame
) -> pl.DataFrame:
    """15m bars with what the higher timeframes had closed by then: structure on 1d and 4h, ATR on
    1h and 4h, the last 4h close, and the last swings of the 15m chart itself."""
    swings = ["high", "high_at", "low", "low_at"]
    s4 = structure(h4).join(
        h4.with_columns(atr=atr(14).over("symbol")).select("symbol", "time", "atr"),
        on=["symbol", "time"],
    )
    out = asof(m15, structure(d1), ["trend"], "1d")
    out = asof(out, s4, ["trend", "close", "atr", *swings], "4h")
    out = asof(out, h1.with_columns(atr=atr(14).over("symbol")), ["atr"], "1h")
    out = asof(out, structure(m15), swings, "15m")
    return out.sort("symbol", "time")


def node(high: np.ndarray, low: np.ndarray, volume: np.ndarray) -> float:
    """Point of control of a fixed-range volume profile: the middle of the price row with the most
    volume, each bar's volume being spread evenly over its range."""
    edges = np.linspace(low.min(), high.max(), BINS + 1)
    span = np.where(high > low, high - low, 1.0)  # a flat bar has no range to spread over
    inside = np.minimum(high[:, None], edges[1:]) - np.maximum(low[:, None], edges[:-1])
    row = int(np.argmax((inside.clip(0) / span[:, None] * volume[:, None]).sum(axis=0)))
    return float((edges[row] + edges[row + 1]) / 2)


def runs(at: np.ndarray):
    """(start, end) of each stretch of bars that shares the same last swing."""
    cuts = np.flatnonzero(np.r_[True, at[1:] != at[:-1]])
    for a, b in zip(cuts, np.r_[cuts[1:], len(at)], strict=True):
        if at[a] >= 0:
            yield int(a), int(b)


def extreme(x: np.ndarray, closed: int, price: float) -> int:
    """The 15m bar, among the 16 of the 4h bar that ended with bar `closed`, that made `price`."""
    first = max(closed - 15, 0)
    return first + int(np.argmin(np.abs(x[first : closed + 1] - price)))


def pullback(b: dict) -> list[tuple]:
    """Long pullbacks: (bar, stop price, objective price, first bar, low, high, level).

    The impulse runs from the last confirmed 4h low to the highest high since, at least IMPULSE
    ATR(4h) up. The zone is its volume node or its midpoint, whichever is lower. Once a bar has
    reached the zone without losing the low, the signal is the first 15m close above a swing high
    made during the pullback, with the 4h structure up and the 1d structure not down.
    """
    out, high, low, close = [], b["high"], b["low"], b["close"]
    for start, end in runs(b["low_at_4h"]):
        origin = extreme(low, b["low_at_4h"][start], b["low_4h"][start])
        base = low[origin]
        top = origin + int(np.argmax(high[origin : start + 1]))
        zone, bottom = None, np.inf
        # what the pullback had done by the time the low was confirmed counts as well
        for t in range(top + 1, end):
            if high[t] > high[top]:
                top, zone, bottom = t, None, np.inf
                continue
            bottom = min(bottom, low[t])
            if bottom <= base:
                break
            if zone is None and bottom <= (base + high[top]) / 2:
                part = slice(origin, top + 1)
                zone = min(node(high[part], low[part], b["volume"][part]), (base + high[top]) / 2)
            if t < start or zone is None or bottom > zone:
                continue
            if b["high_at_15m"][t] > top and close[t] > b["high_15m"][t]:
                if (
                    b["trend_4h"][t] == 1
                    and b["trend_1d"][t] >= 0
                    and high[top] - base >= IMPULSE * b["atr_4h"][t]
                ):
                    stop = bottom - 0.25 * b["atr_1h"][t]
                    out.append((t, stop, high[top], origin, base, high[top], zone))
                break
    return out


def retest(b: dict) -> list[tuple]:
    """Long retests of a broken level, the last confirmed 4h swing high.

    The breakout is the first 4h close above it. Price must then get 1 ATR(1h) away, and come back
    within RETEST bars, before any 4h close back below. The signal is a 15m candle that reaches
    within 0.25 ATR(1h) of the level and rejects it: a close above the level and in the upper third
    of the bar, a lower wick of at least half of it, and a range of at least 1 ATR(15m), with the
    1d structure up. The objective is three stops away.
    """
    out, high, low, close = [], b["high"], b["low"], b["close"]
    rng = np.maximum(high - low, 1e-300)
    wick = (np.minimum(b["open"], close) - low) / rng
    pin = (wick >= 0.5) & ((high - close) / rng <= 1 / 3) & (rng >= b["atr"])
    for start, end in runs(b["high_at_4h"]):
        level = b["high_4h"][start]
        above = np.flatnonzero(b["close_4h"][start:end] > level)
        if not above.size:
            continue
        first, away = start + int(above[0]), False
        for t in range(first + 1, min(first + 1 + RETEST, len(close))):
            if b["close_4h"][t] <= level:
                break
            near = level + 0.25 * b["atr_1h"][t]
            if away and low[t] <= near and close[t] > level and pin[t] and b["trend_1d"][t] == 1:
                stop = min(low[t], level) - b["atr_1h"][t]
                origin = extreme(high, b["high_at_4h"][start], level)
                floor, peak = low[origin : t + 1].min(), high[origin : t + 1].max()
                out.append((t, stop, close[t] + 3 * (close[t] - stop), origin, floor, peak, level))
                break
            away = away or high[t] >= level + b["atr_1h"][t]
    return out


def trap(b: dict) -> list[tuple]:
    """Long traps at the lower edge of a 4h range, between its last confirmed low and high.

    The sweep starts at the first 15m low below the edge. The signal is the first close back above
    it, at most SWEEP bars later and with no more than DEPTH ATR(4h) of excursion, while the 4h
    structure has no trend and the 1d structure is not down. The objective is the volume node of
    the range.
    """
    out, high, low, close = [], b["high"], b["low"], b["close"]
    for start, end in runs(b["low_at_4h"]):
        edge = b["low_4h"][start]
        below = np.flatnonzero(low[start:end] < edge)
        if not below.size:
            continue
        first = start + int(below[0])
        if b["high_at_4h"][first] < 0:
            continue
        back = np.flatnonzero(close[first : min(first + SWEEP + 1, end)] > edge)
        if not back.size:
            continue
        t = first + int(back[0])
        bottom = low[first : t + 1].min()
        if (
            b["trend_4h"][t] != 0
            or not b["trend_1d"][t] >= 0
            or edge - bottom > DEPTH * b["atr_4h"][t]
        ):
            continue
        top = b["high_4h"][first]
        origin = min(
            extreme(low, b["low_at_4h"][start], edge), extreme(high, b["high_at_4h"][first], top)
        )
        part = slice(origin, first)
        level = node(high[part], low[part], b["volume"][part])
        out.append((t, bottom - 0.25 * b["atr_1h"][t], level, origin, bottom, top, level))
    return out


SETUPS = {"pullback": pullback, "retest": retest, "trap": trap}


def mirrored(b: dict) -> dict:
    """The same bars upside down, so that a short reads like a long."""
    flip = {"high": "low", "low": "high"}
    out = {}
    for name, x in b.items():
        head, _, tail = name.partition("_")
        if head in flip:
            name = "_".join(filter(None, (flip[head], tail)))
        out[name] = (
            -x if head in ("open", "high", "low", "close", "trend") and "_at_" not in name else x
        )
    return out


def signals(ctx: pl.DataFrame, min_stop: float = MIN_STOP) -> pl.DataFrame:
    """Every signal of the three setups on the bars of `context`, one symbol at a time."""
    out = []
    for (symbol,), g in ctx.group_by("symbol", maintain_order=True):
        g = g.with_columns(atr=atr(14))
        closed = g["time"].dt.epoch("ms").to_numpy()
        b = {}
        for c in g.columns:
            if "_at_" in c:  # swings are dated by bar number, -1 before the first one
                at = g[c].dt.epoch("ms").fill_null(-1).to_numpy()
                b[c] = np.where(at < 0, -1, np.searchsorted(closed, at, "right") - 1)
            elif g[c].dtype.is_numeric():
                b[c] = g[c].cast(pl.Float64).fill_null(np.nan).to_numpy()
        rows = []
        for direction, x in ((1, b), (-1, mirrored(b))):
            for setup, find in SETUPS.items():
                for t, stop, objective, origin, low, high, level in find(x):
                    entry = x["close"][t]
                    risk = (entry - stop) / abs(entry)
                    reward = (objective - entry) / abs(entry)
                    if risk < min_stop or not reward >= MIN_REWARD[setup] * risk:
                        continue
                    low, high = sorted((direction * low, direction * high))
                    rows.append((setup, t, direction, risk, reward, origin, low, high,
                                 direction * level))  # fmt: skip
        s = pl.DataFrame(rows, schema=SCHEMA, orient="row")
        out.append(
            s.select(
                "setup",
                pl.lit(symbol).alias("symbol"),
                g["time"].gather(s["bar"]).alias("time"),
                "direction", "stop", "objective",
                g["open_time"].gather(s["from"].cast(pl.Int64)).alias("from"),
                "low", "high", "level",
            )
        )  # fmt: skip
    # one candle may reject two levels: the closer stop is kept
    key = ["setup", "symbol", "time", "direction"]
    return pl.concat(out).sort(*key, "stop").unique(key, keep="first", maintain_order=True)


def trades(found: pl.DataFrame) -> pl.DataFrame:
    """The legs of each signal under the management of its setup (FOUNDATIONS §6), for `simulate`.

    pullback: half at the end of the impulse, half behind the 1h swings (X6), 5 days.
    retest: half at 1 stop, half at 3, stop at the entry price after the first (X7, X8), 3 days.
    trap: everything at the volume node (X5), 2 days.
    """
    at_objective = pl.when(pl.col("target").is_not_null()).then("objective").alias("target")
    s = {name: found.filter(pl.col("setup") == name) for name in SETUPS}
    legs = [
        scale_out(s["pullback"], [(0.5, 1.0), (0.5, None)]).with_columns(
            at_objective, trail_swing=pl.lit(True), hold=pl.lit(5 * 1440)
        ),
        scale_out(s["retest"], [(0.5, 1.0), (0.5, 3.0)]).with_columns(
            breakeven="stop", hold=pl.lit(3 * 1440)
        ),
        scale_out(s["trap"], [(1.0, 1.0)]).with_columns(at_objective, hold=pl.lit(2 * 1440)),
    ]
    return pl.concat(legs, how="diagonal")


def load(symbol: str) -> pl.DataFrame:
    """The context of one symbol before the hold-out."""
    columns = ["symbol", "open_time", "time", "open", "high", "low", "close", "volume", "tradable"]
    bars = [scan(f"bars/{tf}", [symbol]).select(columns).collect() for tf in
            ("15m", "1h", "4h", "1d")]  # fmt: skip
    return context(*bars)


def detect(symbol: str) -> pl.DataFrame:
    """One symbol's signals on tradable bars of the months in which it is in the universe."""
    ctx = load(symbol)
    member = pl.read_parquet(UNIVERSE).select("symbol", "month")
    return (
        signals(ctx)
        .join(ctx.filter("tradable").select("symbol", "time"), on=["symbol", "time"])
        .with_columns(month=pl.col("time").dt.truncate("1mo"))
        .join(member, on=["symbol", "month"], how="semi")
    )


def main() -> None:
    symbols = pl.read_parquet(UNIVERSE)["symbol"].unique().sort().to_list()
    with ProcessPoolExecutor(4, mp_context=get_context("spawn")) as pool:
        found = pl.concat(pool.map(detect, symbols)).sort("setup", "time", "symbol")
    found.write_parquet(PATH)
    year = pl.col("time").dt.year().alias("year")
    with pl.Config(tbl_rows=-1):
        print(found.group_by("setup", year).len().pivot("setup", index="year").sort("year"))
        print(
            found.group_by("setup", "direction").agg(
                pl.len(),
                *(pl.col("stop").quantile(q).alias(f"stop_{q}") for q in (0.1, 0.5, 0.9)),
                reward=(pl.col("objective") / pl.col("stop")).median(),
            )
        )


if __name__ == "__main__":
    main()
