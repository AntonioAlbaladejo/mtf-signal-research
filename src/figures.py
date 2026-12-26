"""Classical figures and one discretionary play (PROTOCOL §17): detectors, counts and power.

    uv run python -m src.figures quality   # signals, costs and power of each cell, no returns
    uv run python -m src.figures random    # the exit on series without direction, logged

Each detector reads long figures and returns one tuple per signal: bar, stop, objective, line at the
signal, a number that describes it, and its points as (bar, price). Shorts are longs on mirrored
prices. `outcome` is only ever called here on random series.
"""

import sys
from bisect import bisect_right
from concurrent.futures import ProcessPoolExecutor
from datetime import timedelta
from multiprocessing import get_context

import numpy as np
import polars as pl

from src import cells, closes, markets, registry
from src.events import OUT
from src.indicators import atr
from src.level_map import crypto_costs
from src.levels import bases
from src.price_action import IMPULSE, MIN_STOP, K
from src.reversal import BARS, member, minutes, mirrored, signless
from src.signals import swings
from src.stats import bootstrap_test
from src.universe import UNIVERSE

PATH = OUT / "figures.parquet"
GROUP = {m: g for g, ms in cells.GROUPS.items() for m in ms}  # everything else is crypto
ALIKE, MARGIN = 1.0, 0.25  # most ATR between like prices; ATR from the last low to the stop
APART, CONVERGE = 22, 0.75  # double: more bars than this between lows; wedge: last width over first
FLAG_BARS, FLAG_K, GIVEN = 15, 1, 0.5  # flag: most bars, size of its swings, share of the pole lost
SHALLOW, DEEP, PACE, REWARD = 1 / 3, 2 / 3, 0.5, 2.0  # play
LIMIT, PLAY_DAYS = 60, 60  # bars, and days for the play, after which a trade is closed
COSTS = 8  # least stop, in round trips
SEED, HISTORIES = 270, 4  # of the logged validation; random series per symbol
POINT = pl.Struct({"bar": pl.Int64, "price": pl.Float64})
PRICES = ["price", "stop_at", "objective_at", "line", "detail"]
SCHEMA = {"figure": pl.String, "bar": pl.Int64, "direction": pl.Int64,
          **dict.fromkeys(PRICES, pl.Float64), "points": pl.List(POINT)}  # fmt: skip


def through(a: tuple, b: tuple):
    """The line through two points, as a function of the bar."""
    slope = (b[1] - a[1]) / (b[0] - a[0])
    return lambda t: a[1] + slope * (t - a[0])


def breakout(x: dict, last: tuple, until: float, line, stop: float, floor=None) -> int | None:
    """First close above `line` once the swing `last` is confirmed, no later than bar `until`.

    None if price reaches the stop before, or closes below `floor`, the opposite line."""
    for t in range(last[0] + 1, min(int(until), len(x["close"]) - 1) + 1):
        if x["low"][t] <= stop or (floor and x["close"][t] < floor(t)):
            return None
        if t >= last[2] and x["close"][t] > line(t):
            return t
    return None


def meeting(upper, lower, at: int) -> float:
    """Bar at which two lines meet, given that they converge."""
    gap, later = upper(at) - lower(at), upper(at + 1) - lower(at + 1)
    return at + gap / (gap - later)


def classical(x: dict, pivots: list[tuple]) -> list[tuple]:
    """Head and shoulders, double or triple, triangle and wedge that end at each swing."""
    out = []
    points = [(i, float(x["high" if kind == 1 else "low"][i])) for i, kind, _ in pivots]
    for j in range(3, len(pivots)):
        last, unit = pivots[j], x["atr"][pivots[j][0]]
        four = points[j - 3 : j + 1]
        highs, lows = (four[::2], four[1::2]) if last[1] == -1 else (four[1::2], four[::2])
        stop = lows[1][1] - MARGIN * unit
        upper, lower = through(*highs), through(*lows)
        first, final = (upper(p[0]) - lower(p[0]) for p in (four[0], four[-1]))
        falling = highs[1][1] < highs[0][1] and lows[1][1] < lows[0][1]
        if falling and 0 < final < CONVERGE * first:
            end = min(2 * last[0] - four[0][0], meeting(upper, lower, last[0]))
            t = breakout(x, last, end, upper, stop, lower)
            if t is not None:
                out.append(("wedge", t, stop, highs[0][1], upper(t), None, four))
        if j < 4:
            continue
        five = points[j - 4 : j + 1]
        end = 2 * last[0] - five[0][0]
        prices = [p[1] for p in five]
        if last[1] == -1:
            left, neck1, head, neck2, right = prices
            shoulders = max(abs(left - right), abs(neck1 - neck2)) <= ALIKE * unit
            if head < min(left, right) and shoulders:
                t = breakout(x, last, end, upper, stop)
                if t is not None:
                    goal = upper(t) + upper(five[2][0]) - head
                    slope = (neck2 - neck1) / unit
                    out.append(("head_shoulders", t, stop, goal, upper(t), slope, five))
            triple = np.ptp(prices[::2]) <= ALIKE * unit
            used = five if triple else five[2:]
            if abs(right - head) <= ALIKE * unit and last[0] - used[0][0] > APART:
                neck, bottom = max(p[1] for p in used[1::2]), min(p[1] for p in used[::2])
                under = bottom - MARGIN * unit
                line = through((0, neck), (1, neck))
                t = breakout(x, last, 2 * last[0] - used[0][0], line, under)
                if t is not None:
                    detail = len(used[::2])
                    out.append(("double", t, under, 2 * neck - bottom, neck, detail, used))
        side = last[1]  # the first and the last of five swings are of the same kind
        if side * prices[0] > side * prices[2] > side * prices[4] and (
            side * prices[1] < side * prices[3]
        ):
            apex = meeting(upper, lower, last[0])
            t = breakout(x, last, min(end, apex), upper, stop, lower)
            if t is not None:
                goal = upper(t) + abs(prices[0] - prices[1])
                share = (t - five[0][0]) / (apex - five[0][0])
                out.append(("triangle", t, stop, goal, upper(t), share, five))
    return out


def flags(x: dict, pivots: list[tuple], small: list[tuple]) -> list[tuple]:
    """Small channels or triangles that go against the pole before them, or flat."""
    out = []
    lows = [p for p in pivots if p[1] == -1]
    made = [p[0] for p in lows]
    points = [(i, float(x["high" if kind == 1 else "low"][i])) for i, kind, _ in small]
    for j in range(3, len(small)):
        if small[j][1] != -1:
            continue
        four, last = points[j - 3 : j + 1], small[j]
        top, low, high, low2 = four
        k = bisect_right(made, top[0] - 1) - 1
        if k < 0:
            continue
        origin = lows[k]
        base, unit = float(x["low"][origin[0]]), x["atr"][top[0]]
        pole = top[1] - base
        upper, lower = through(top, high), through(low, low2)
        widths = [upper(p[0]) - lower(p[0]) for p in (top, low2)]
        if (
            pole < IMPULSE * unit
            or x["high"][origin[0] : top[0] + 1].max() > top[1]
            or high[1] > top[1]
            or not 0 < widths[1] * CONVERGE <= widths[0]
            or min(low[1], low2[1]) < top[1] - GIVEN * pole
        ):
            continue
        stop = min(low[1], low2[1]) - MARGIN * unit
        # a swing of the pole that was still unconfirmed at the end of the pole may not be used
        known = (last[0], -1, max(last[2], origin[2]))
        t = breakout(x, known, top[0] + FLAG_BARS, upper, stop, lower)
        if t is not None:
            points_ = [(origin[0], base), *four]
            out.append(("flag", t, stop, upper(t) + pole, upper(t), float(pole / unit), points_))
    return out


def play(h: dict, d: dict, small: list[tuple], large: list[tuple]) -> list[tuple]:
    """Retracement of a daily impulse to an earlier base, entered on the 1h chart."""
    out, used, n = [], set(), len(h["close"])
    high, low, close = h["high"], h["low"], h["close"]
    at = np.searchsorted(h["time"], d["time"])  # 1h bar at whose close each day is known
    found = bases(d["high"], d["low"], d["close"], d["atr"])
    origins = []  # (1h bar of the low, its day, 1h bar at which it is confirmed)
    for o, kind, c in large:
        if kind == -1 and at[c] < n:
            first = at[o - 1] + 1 if o else 0
            origins.append((first + int(np.argmin(low[first : at[o] + 1])), o, at[c]))
    # last confirmed 1h swing of each kind at each close
    last = {1: np.full(n, -1), -1: np.full(n, -1)}
    for i, kind, c in small:
        last[kind][c:] = i
    b, c = last[1], last[-1]
    for t in np.flatnonzero((b >= 0) & (c > b) & (close > high[b])):
        unit = d["atr"][np.searchsorted(at, t, "right") - 1]
        since, top, bottom = t, t, t  # the first bar, the highest and the lowest one looked at
        k = bisect_right(origins, t, key=lambda q: q[2])
        for start, o, _ in reversed(origins[:k]):
            top = max(start + int(np.argmax(high[start : since + 1])), top, key=high.__getitem__)
            floor_at = start + int(np.argmin(low[start : since + 1]))
            since, bottom = start, min(floor_at, bottom, key=low.__getitem__)
            if bottom != start or not start < top < b[t]:
                continue  # a low that was lost later, or an impulse that has not ended
            turn = top + 1 + int(np.argmin(low[top + 1 : t + 1]))
            size = high[top] - low[start]
            given = (high[top] - low[turn]) / size
            if (
                not turn < b[t] < c[t]
                or not size >= IMPULSE * unit
                or not SHALLOW <= given <= DEEP
                or given * (top - start) > PACE * (turn - top)
            ):
                continue
            # left before the top of the impulse, with its ceiling reached and its floor kept
            inside = [
                q
                for q in found
                if q[0] >= o and at[q[1]] < top and at[q[4]] <= t and q[2] < low[turn] <= q[3]
            ]
            if not inside:
                continue
            first, _, floor, ceiling, _ = inside[-1]
            stop = floor - MARGIN * unit
            if high[top] - close[t] < REWARD * (close[t] - stop) or (top, first) in used:
                continue
            used.add((top, first))
            points = [(start, low[start]), (top, high[top]), (turn, low[turn]),
                      (b[t], high[b[t]]), (c[t], low[c[t]])]  # fmt: skip
            out.append(("play", t, stop, high[top], ceiling, given, points))
            break
    return out


def frames(m1: pl.DataFrame) -> dict[str, pl.DataFrame]:
    """1h, 4h and daily bars, indexed by the hour at which each has to close."""
    if m1["symbol"][0] in GROUP:
        return dict(zip(("1h", "4h", "1d"), markets.bars(m1.lazy()), strict=True))
    return {
        tf: m1.set_sorted("open_time")
        .group_by_dynamic("open_time", every=tf)
        .agg(pl.col("open").first(), pl.col("high").max(), pl.col("low").min(),
             pl.col("close").last())
        .with_columns(time=pl.col("open_time").dt.offset_by(tf))
        for tf in ("1h", "4h", "1d")
    }  # fmt: skip


def arrays(bars: pl.DataFrame) -> dict[str, np.ndarray]:
    bars = bars.with_columns(atr=atr(14))
    x = {c: bars[c].cast(pl.Float64).fill_null(np.nan).to_numpy() for c in [*BARS, "atr"]}
    return x | {"time": bars["time"].dt.epoch("ms").to_numpy()}


def detect(f: dict[str, pl.DataFrame], symbol: str, tf: str) -> pl.DataFrame:
    """Every signal of the five figures on `tf`, and of the play, which has its own timeframes.

    `stop` and `objective` are fractions of the closing price of the signal, `first` is the
    close of the bar of the first point, and `until` the time at which the trade is closed.
    """
    x = {k: arrays(b) for k, b in f.items()}
    pivots = {k: swings(b["high"], b["low"], b["atr"], K) for k, b in x.items()}
    small = swings(x[tf]["high"], x[tf]["low"], x[tf]["atr"], FLAG_K)
    out = []
    for name in ("figures", "play"):
        at, rows = tf if name == "figures" else "1h", []
        for side in (1, -1):
            y = x if side == 1 else {k: mirrored(b) for k, b in x.items()}
            p = {k: [(i, side * kind, c) for i, kind, c in v] for k, v in pivots.items()}
            if name == "play":
                found = play(y["1h"], y["1d"], p["1h"], p["1d"])
            else:
                s = [(i, side * kind, c) for i, kind, c in small]
                found = classical(y[tf], p[tf]) + flags(y[tf], p[tf], s)
            for figure, t, stop, goal, line, detail, points in found:
                price = y[at]["close"][t]
                if stop < price < goal:
                    points = [{"bar": int(i), "price": float(side * v)} for i, v in points]
                    rows.append((figure, int(t), side, *(float(side * v) for v in
                                 (price, stop, goal, line)), detail, points))  # fmt: skip
        s = pl.DataFrame(rows, schema=SCHEMA, orient="row")
        time = f[at]["time"]
        if name == "play":
            until = time.gather(s["bar"]).dt.offset_by(f"{PLAY_DAYS}d")
        else:
            until = time.gather((s["bar"] + LIMIT).clip(upper_bound=len(time) - 1))
            s, until = s.filter(k := s["bar"] + LIMIT < len(time)), until.filter(k)
        first = s["points"].list.first().struct.field("bar")
        out.append(
            s.with_columns(
                symbol=pl.lit(symbol),
                time=time.gather(s["bar"]),
                first=time.gather(first),
                until=until,
                stop=(pl.col("price") - pl.col("stop_at")).abs() / pl.col("price"),
                objective=(pl.col("objective_at") - pl.col("price")).abs() / pl.col("price"),
            )
        )
    key = ["figure", "symbol", "time", "direction"]
    found = pl.concat(out).with_columns(pl.col("time", "first", "until").dt.cast_time_unit("ms"))
    return found.sort(*key, "stop").unique(key, keep="first", maintain_order=True)


def usable(found: pl.DataFrame, f: dict[str, pl.DataFrame], symbol: str) -> pl.DataFrame:
    """Drop what cannot be traded or measured: close stops, trades that end after the data, months
    outside the universe, and indices with an expiry between the first point and the limit."""
    if symbol in GROUP:
        cost = markets.round_trip(symbol)
        least = COSTS * cost
    else:
        cost, least = crypto_costs()[symbol], MIN_STOP
    found = found.with_columns(cost=cost / pl.col("stop")).filter(
        pl.col("stop") >= least, pl.col("until") <= f["1h"]["time"].max()
    )
    if found.is_empty():
        return found
    if GROUP.get(symbol) != "indices":
        return member(found)
    days = f["1h"]["day"].unique().sort().to_list()
    steps = sorted(closes.expiries(symbol, days))
    near = timedelta(days=1)

    def crossed(first, until) -> bool:
        k = bisect_right(steps, first.date() - near - near)
        return k < len(steps) and steps[k] <= until.date() + near

    return found.filter([not crossed(*r) for r in found.select("first", "until").iter_rows()])


def outcome(m1: pl.DataFrame, found: pl.DataFrame) -> pl.DataFrame:
    """Gross result `r` of each trade, over the distance from the signal's price to its stop.

    Entry at the first price after the signal; null if that price is already beyond a limit. If a
    minute reaches both limits, the stop comes first. A gap fills at the open.
    """
    minute = {c: m1[c].to_numpy() for c in BARS}
    opened = m1["open_time"].dt.epoch("ms").to_numpy()
    begin = np.searchsorted(opened, found["time"].dt.epoch("ms").to_numpy())
    end = np.searchsorted(opened, found["until"].dt.epoch("ms").to_numpy())
    out = []
    for r, i, j in zip(found.iter_rows(named=True), begin, end, strict=True):
        d = r["direction"]
        stop, goal = d * r["stop_at"], d * r["objective_at"]
        if i >= j or j >= len(opened) or not stop < d * minute["open"][i] < goal:
            out.append(None)
            continue
        high, low = (d * minute[c][i:j] for c in (("high", "low") if d == 1 else ("low", "high")))
        hit = np.flatnonzero((low <= stop) | (high >= goal))
        k = i + int(hit[0]) if hit.size else j
        price = d * minute["open"][k]
        if hit.size:
            price = min(price, stop) if low[k - i] <= stop else max(price, goal)
        out.append(float((price - d * minute["open"][i]) / abs(r["price"] - r["stop_at"])))
    return found.with_columns(r=pl.Series(out, dtype=pl.Float64))


def real(symbol: str, tf: str) -> pl.DataFrame:
    f = frames(minutes(symbol))
    return usable(detect(f, symbol, tf), f, symbol).with_columns(tf=pl.lit(tf))


def random(symbol: str, seed: int, tf: str) -> pl.DataFrame:
    m1 = signless(minutes(symbol), seed + sum(symbol.encode()) * 1000)
    f = frames(m1)
    return outcome(m1, usable(detect(f, symbol, tf), f, symbol))


def everywhere(work, *args) -> pl.DataFrame:
    end = cells.CRYPTO_END.date()
    months = pl.read_parquet(UNIVERSE).filter(pl.col("month").cast(pl.Date) < end)
    symbols = [*GROUP, *months["symbol"].unique().sort()]
    with ProcessPoolExecutor(4, mp_context=get_context("spawn")) as pool:
        jobs = [pool.submit(work, s, *args) for s in symbols]
        found = pl.concat([j.result() for j in jobs])
    group = pl.col("symbol").replace_strict(GROUP, default="crypto")
    return found.with_columns(group=group).sort("figure", "group", "time", "symbol", "direction")


def table(found: pl.DataFrame) -> pl.DataFrame:
    """Power of every cell, and of each figure with the four groups together."""
    rows = []
    for (figure,), g in found.group_by("figure", maintain_order=True):
        parts = [(k[0], x) for k, x in g.group_by("group", maintain_order=True)]
        for name, x in [*parts, ("all", g)]:
            row = cells.in_r(x, name, figure)
            reward = (x["objective"] / x["stop"]).median()
            rows.append({k: row[k] for k in ("cell", "events", "bets", "smallest", "power", "cost",
                                            "years_needed")} | {"reward": reward})  # fmt: skip
    return pl.DataFrame(rows)


def quality() -> None:
    parts = [everywhere(real, tf) for tf in ("4h", "1h")]
    pl.concat(parts).write_parquet(PATH)
    for tf, found in zip(("4h", "1h"), parts, strict=True):
        t = table(found)
        alone = t.filter(~pl.col("cell").str.ends_with(", all"))
        enough = (alone["power"] >= cells.MIN_POWER).sum()
        print(f"{tf}: {enough} of 24 cells with power", t)
        print(found.group_by("figure", "group", maintain_order=True).agg(
            longs=(pl.col("direction") == 1).mean(), stop_pct=100 * pl.col("stop").median(),
            detail=pl.col("detail").median(), symbols=pl.col("symbol").n_unique()))  # fmt: skip


def validate(tf: str) -> None:
    found = pl.concat([everywhere(random, SEED + k, tf) for k in range(HISTORIES)])
    played = found.drop_nulls("r")
    results = {"signals": found.height, "played": played.height}
    for (figure,), g in played.group_by("figure", maintain_order=True):
        month = g["time"].dt.truncate("1mo").to_list()
        t = bootstrap_test(g["r"], month, "two-sided", seed=SEED)
        fair = (g["objective"] / g["stop"]).sqrt().mean()  # spread that the power assumes
        results[figure] = {k: round(v, 4) for k, v in t.items() if isinstance(v, float)}
        results[figure] |= {
            "n": g.height,
            "spread": round(g["r"].std(), 3),
            "assumed": round(fair, 3),
        }
    print(results)
    config = {"seed": SEED, "histories": HISTORIES, "timeframe": tf}
    registry.log("validation", "figures.random", config, results)


def main() -> None:
    pl.Config.set_tbl_rows(-1).set_tbl_cols(-1).set_tbl_width_chars(170)
    pl.Config.set_fmt_str_lengths(40)
    if sys.argv[1:] == ["quality"]:
        quality()
    elif sys.argv[1:2] == ["random"]:
        validate(sys.argv[2] if len(sys.argv) > 2 else "4h")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
