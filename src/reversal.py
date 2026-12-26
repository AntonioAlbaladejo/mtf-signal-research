"""A reversal system on three timeframes (PROTOCOL §15): detector, exits, validation and power.

    uv run python -m src.reversal quality    # signals, funnel and costs, no returns
    uv run python -m src.reversal random     # both exits on series without direction, logged
    uv run python -m src.reversal power      # chance of seeing an assumed gain, from the counts

Shorts are longs on mirrored prices. `exits` is only ever called here on random series.
"""

import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from multiprocessing import get_context

import numpy as np
import polars as pl

from src import markets, registry
from src.data import scan
from src.events import OUT
from src.indicators import atr, ema
from src.level_map import MAP_END, crypto_costs
from src.price_action import K
from src.signals import swings
from src.stats import block_bootstrap, bootstrap_test
from src.universe import UNIVERSE

PATH = OUT / "reversal.parquet"
CRYPTO_END = datetime(2023, 1, 1, tzinfo=UTC)
STYLES = {"day": ("1d", "1h", "5m"), "swing": ("1w", "1d", "1h")}
BARS = ["open", "high", "low", "close"]
WIDTH, MEMORY = 0.5, 250  # half-height of a zone in ATR(large); large bars a swing is remembered
LAST, BEFORE = 3, 10  # large bars of the slowdown, of the arrival and of the life of an idea
SHALLOW, DEEP = 1 / 3, 0.75  # least and greatest retracement
STOP, EXTENSION, MEAN = 0.618, 1.618, 50
CAP = 20  # large bars after which a position is closed
LIMIT_MS = {"day": CAP * 86_400_000, "swing": CAP * 7 * 86_400_000}
FREE = 3  # one large bar in three gives an entry whatever it shows
CLOSED = ["half_at", "far_at", "trail_at"]
ORIGIN = int(datetime(2000, 1, 1, tzinfo=UTC).timestamp()) // 60  # minute 0 of `common`
FUNNEL = ["ideas", "turns", "retraced", "crossed", "signals"]
SEED, HISTORIES = 240, 4  # of the logged validation; random series per symbol
CLAIMED = 0.57  # R per trade after costs that users of such a rule report
EFFECTS = (0.0, 0.1, 0.2, 0.3, CLAIMED)


def group(symbol: str) -> str:
    if symbol in markets.CURRENCIES:
        return "currencies"
    return {"XAUUSD": "gold", "XAGUSD": "silver"}.get(
        symbol, "indices" if symbol in markets.RESEARCH else "crypto"
    )


def minutes(symbol: str) -> pl.DataFrame:
    """The 1m bars of the part of the history this map may read."""
    if symbol in markets.RESEARCH:
        lf = markets.scan([symbol]).filter(pl.col("time") < MAP_END)
    else:
        lf = scan("klines/1m", [symbol]).filter(
            pl.col("open_time") < CRYPTO_END, pl.col("volume") > 0
        )
        lf = lf.with_columns(time=pl.col("open_time").dt.offset_by("1m"))
    return lf.select("symbol", "open_time", "time", *BARS).sort("open_time").collect()


def frames(m1: pl.DataFrame) -> dict[str, pl.DataFrame]:
    """5m, 1h, daily and weekly bars, indexed by the hour at which each has to close."""
    ohlc = [pl.col("open").first(), pl.col("high").max(), pl.col("low").min(),
            pl.col("close").last()]  # fmt: skip

    def utc(every: str) -> pl.DataFrame:
        return (
            m1.set_sorted("open_time")
            .group_by_dynamic("open_time", every=every)
            .agg(*ohlc)
            .with_columns(time=pl.col("open_time").dt.offset_by(every))
        )

    if m1["symbol"][0] not in markets.RESEARCH:
        return {tf: utc(tf) for tf in ("5m", "1h", "1d", "1w")}
    h1, _, d1 = markets.bars(m1.lazy())  # days that end at 17:00 in New York, weeks on Friday
    friday = pl.col("week").cast(pl.Datetime("ms")).dt.offset_by("4d").dt.offset_by("17h")
    weeks = (
        h1.group_by("week", maintain_order=True)
        .agg(*ohlc)
        .with_columns(time=friday.dt.replace_time_zone(markets.NY).dt.convert_time_zone("UTC"))
    )
    return {"5m": utc("5m"), "1h": h1, "1d": d1, "1w": weeks}


def arrays(bars: pl.DataFrame) -> dict[str, np.ndarray]:
    bars = bars.with_columns(atr=atr(14), ema=ema(pl.col("close"), MEAN))
    x = {c: bars[c].cast(pl.Float64).fill_null(np.nan).to_numpy() for c in [*BARS, "atr", "ema"]}
    return x | {"time": bars["time"].dt.epoch("ms").to_numpy()}


def mirrored(x: dict) -> dict:
    flip = {"high": "low", "low": "high"}
    return {flip.get(c, c): v if c in ("time", "atr") else -v for c, v in x.items()}


def ideas(b: dict, pivots: list[tuple]) -> list[tuple | None]:
    """(large bar that completed it, level, half-height) of the idea alive at each large close."""
    high, low, close = b["high"], b["low"], b["close"]
    rng = np.maximum(high - low, 1e-300)
    body = np.abs(close - b["open"]) / rng
    price = np.array([(high if kind == 1 else low)[i] for i, kind, _ in pivots])
    made, known = (np.array([p[i] for p in pivots], dtype=int) for i in (0, 2))
    alive: list[tuple | None] = [None] * len(close)
    for t in range(LAST + BEFORE, len(close)):
        recent = slice(t - LAST + 1, t + 1)
        if not body[recent].mean() < body[t - LAST - BEFORE + 1 : t - LAST + 1].mean():
            continue
        half = WIDTH * b["atr"][t]
        levels = np.sort(price[(known <= t) & (made > t - MEMORY) & (made <= t - LAST)])
        if len(levels) < 2 or not half > 0:
            continue
        near = np.diff(levels) <= half
        levels = levels[np.r_[near, False] | np.r_[False, near]]
        bottom = low[recent].min()
        levels = levels[(bottom <= levels + half) & (close[t - LAST] > levels + half)]
        for level in levels[np.argsort(np.abs(levels - bottom))]:
            under = close < level - half
            for u in range(t - LAST + 2, min(t + LAST, len(close))):
                if under[u - 1] and close[u] < close[u - 1]:
                    break  # broken and confirmed: lost from this close on
                if u >= t:
                    alive[u] = (t, float(level), float(half))
            if alive[t] is not None and alive[t][0] == t:
                break
    return alive


def last_fractal(high: np.ndarray) -> np.ndarray:
    """At each bar, the last bar whose high beats the two on either side, once those have closed."""
    n = len(high)
    out = np.full(n, -1)
    i = np.arange(2, n - 2)
    top = i[np.all([high[i] > high[i + k] for k in (-2, -1, 1, 2)], axis=0)]
    out[top + 2] = top
    return np.maximum.accumulate(out)


def turns(m: dict) -> list[tuple[int, int]]:
    """(bar at which the structure had turned down, bar at which it turns up) of each turn up."""
    n = len(m["close"])
    side = np.zeros(n, dtype=int)
    for sign, x in ((1, m), (-1, mirrored(m))):
        swing = last_fractal(x["high"])
        side[(swing >= 0) & (x["close"] > x["high"][swing]) & (x["close"] > x["ema"])] = sign
    out, state, since = [], 0, 0
    for t in np.flatnonzero(side):
        if side[t] != state:
            if state == -1:
                out.append((since, int(t)))
            state, since = side[t], int(t)
    return out


def longs(b: dict, m: dict, s: dict, pivots: list[tuple]) -> tuple[list, np.ndarray, list]:
    """Long signals, (small bar, stop, end of the impulse, its start, end of the retracement,
    level, half-height); how many impulses reached each step of FUNNEL; and (step, small bar) of
    each of those, with one arbitrary bar of each large bar with an idea alive (`level`) and of
    one large bar in FREE whatever it shows (`free`)."""
    alive = ideas(b, pivots)
    count = dict.fromkeys(FUNNEL, 0)
    count["ideas"] = sum(
        a is not None and (i == 0 or alive[i - 1] is None) for i, a in enumerate(alive)
    )
    in_large = np.searchsorted(b["time"], s["time"], "right") - 1  # last large bar closed by then
    moments = []
    edges = np.searchsorted(in_large, np.arange(len(b["close"]) + 1))
    for j in range(LAST + BEFORE, len(b["close"])):
        if edges[j] < edges[j + 1]:
            phase = j * 0.6180339887 % 1  # spread evenly over the bar, and fixed beforehand
            i = int(edges[j] + phase * (edges[j + 1] - edges[j]))
            moments += [("free", i)] * (j % FREE == 0) + [("level", i)] * (alive[j] is not None)
    out, free = [], 0
    high, low, close, mean = s["high"], s["low"], s["close"], s["ema"]
    before = np.r_[0, np.searchsorted(s["time"], m["time"], "right")]  # small bars up to a middle
    for down, t in turns(m):
        now = np.searchsorted(b["time"], m["time"][t], "right") - 1
        first = before[t + 1]
        if now < 0 or alive[now] is None or first < free or first >= len(close):
            continue
        count["turns"] += 1
        moments.append(("turns", int(first) - 1))
        start = down + int(np.argmin(m["low"][down : t + 1]))
        inside = slice(before[start], before[start + 1])
        if inside.start == inside.stop:
            continue
        origin = inside.start + int(np.argmin(low[inside]))
        base, top = low[origin], origin + int(np.argmax(high[origin:first]))
        bottom = low[top + 1 : first].min(initial=np.inf)
        steps = {"retraced": False, "crossed": False, "signals": False}
        i = first
        while i < len(close):
            idea = alive[in_large[i]]
            if idea is None:
                break
            ready = bottom <= high[top] - SHALLOW * (high[top] - base)  # by the bar before
            if high[i] > high[top]:
                top, bottom = i, np.inf
                i += 1
                continue
            bottom = min(bottom, low[i])
            size = high[top] - base
            depth = (high[top] - bottom) / size
            if depth > DEEP:
                break
            if depth >= SHALLOW and not steps["retraced"]:
                steps["retraced"] = True
                moments.append(("retraced", i))
            # the end of the impulse is known two middle bars after its own
            peak = np.searchsorted(m["time"], s["time"][top])
            settled = peak + 2 < len(m["time"]) and m["time"][peak + 2] <= s["time"][i]
            crossed = i >= 2 and close[i - 1] > mean[i - 1] and close[i - 2] <= mean[i - 2]
            if ready and settled and crossed and close[i] > max(close[i - 1], mean[i]):
                if not steps["crossed"]:
                    moments.append(("crossed", i))
                steps["crossed"] = True
                j = in_large[i]
                p = (b["high"][j] + b["low"][j] + b["close"][j]) / 3
                pivot = np.array([p, 2 * p - b["low"][j], p + b["high"][j] - b["low"][j]])
                if not ((pivot > close[i]) & (pivot < high[top])).any():
                    stop = high[top] - (STOP if depth < STOP else DEEP) * size
                    if stop < close[i]:
                        out.append((i, stop, high[top], base, bottom, *idea[1:]))
                        steps["signals"] = True
                        moments.append(("signals", i))
                        break
            i += 1
        free = i + 1
        for step, reached in steps.items():
            count[step] += reached
    return out, np.array([count[c] for c in FUNNEL]), moments


NUMBERS = ["price", "stop", "end", "start", "bottom", "level", "half", "atr"]


def detect(f: dict[str, pl.DataFrame], symbol: str) -> tuple[pl.DataFrame, ...]:
    """Signals of both styles, the funnel of each, and the moments of every step.

    Prices are the real ones for shorts too. `atr` is that of the last large bar closed."""
    rows, counts, steps = [], [], []
    for style, names in STYLES.items():
        b, m, s = (arrays(f[tf]) for tf in names)
        pivots = swings(b["high"], b["low"], b["atr"], K)
        for d in (1, -1):
            bars = (b, m, s) if d == 1 else tuple(mirrored(x) for x in (b, m, s))
            found, count, moments = longs(*bars, [(i, d * kind, at) for i, kind, at in pivots])
            size = b["atr"][np.searchsorted(b["time"], s["time"], "right") - 1]
            for i, *prices, half in found:
                prices = [s["close"][i], *(d * p for p in prices), half, size[i]]
                rows.append((style, symbol, s["time"][i], d, *prices))
            steps += [(style, symbol, s["time"][i], d, s["close"][i], size[i], step)
                      for step, i in moments]  # fmt: skip
            counts.append((style, symbol, d, *count.tolist()))
    schema = {"style": pl.String, "symbol": pl.String, "time": pl.Int64, "direction": pl.Int64}
    found = pl.DataFrame(rows, schema=schema | dict.fromkeys(NUMBERS, pl.Float64), orient="row")
    schema |= {"price": pl.Float64, "atr": pl.Float64, "step": pl.String}
    moments = pl.DataFrame(steps, schema=schema, orient="row").filter(pl.col("atr") > 0)
    utc = pl.col("time").cast(pl.Datetime("ms")).dt.replace_time_zone("UTC")
    distance = (pl.col("price") - pl.col("stop")).abs()
    found = found.with_columns(
        utc,
        risk=distance / pl.col("price"),
        reward=(pl.col("end") - pl.col("price")).abs() / distance,
    )
    names = ["style", "symbol", "direction", *FUNNEL]
    counts = pl.DataFrame(counts, schema=names, orient="row")
    return found, counts, moments.with_columns(utc).drop_nans("atr")


def member(found: pl.DataFrame) -> pl.DataFrame:
    """Drop crypto signals of the months in which the symbol was not in the universe."""
    months = pl.read_parquet(UNIVERSE).select("symbol", pl.col("month").cast(pl.Date))
    listed = found.with_columns(month=pl.col("time").dt.date().dt.truncate("1mo")).join(
        months, on=["symbol", "month"], how="semi"
    )
    other = found.filter(pl.col("symbol").is_in(markets.RESEARCH))
    return pl.concat([listed.drop("month"), other])


def exits(m1: pl.DataFrame, f: dict[str, pl.DataFrame], found: pl.DataFrame) -> pl.DataFrame:
    """Gross result of both exits, in units of the planned risk, the hours held by `parts`, and when
    its half (the whole position in `whole`), the quarter at the extension and the last one closed.

    If a minute reaches the stop and a target, the stop comes first. A gap fills at the open.
    """
    minute = {c: m1[c].to_numpy() for c in BARS}
    opened = m1["open_time"].dt.epoch("ms").to_numpy()
    small = {style: arrays(f[names[2]]) for style, names in STYLES.items()}
    rows = []
    for r in found.iter_rows(named=True):
        d, at, s = r["direction"], int(r["time"].timestamp() * 1000), small[r["style"]]
        i = int(np.searchsorted(opened, at))
        j = int(np.searchsorted(opened, at + LIMIT_MS[r["style"]]))
        stop, end = d * r["stop"], d * r["end"]
        far = d * r["bottom"] + EXTENSION * abs(r["end"] - r["start"])
        if j >= len(opened) or not stop < d * minute["open"][i] < end:
            rows.append((None,) * 6)  # past the data, or a gap beyond a limit
            continue
        o = d * minute["open"][i : j + 1]
        high, low = (d * minute[c][i:j] for c in (("high", "low") if d == 1 else ("low", "high")))
        entry, unit, n = o[0], abs(r["price"] - r["stop"]), j - i

        def first(hit: np.ndarray, n: int = n) -> int:
            k = int(np.argmax(hit))
            return k if hit[k] else n

        stopped, reached, beyond = first(low <= stop), first(high >= end), first(high >= far)
        lost = min(o[stopped], stop) if stopped < n else o[n]

        def limit(k: int, price: float, stopped: int = stopped, lost: float = lost,
                  o: np.ndarray = o) -> float:  # fmt: skip
            return max(price, o[k]) if k < stopped else lost

        whole = limit(reached, end)
        parts, closed = whole, [min(stopped, reached)] * 3
        if reached < stopped:
            after = np.searchsorted(s["time"], opened[i + reached], "right")
            until = np.searchsorted(s["time"], opened[j], "right")
            gone = d * (s["close"][after:until] - s["ema"][after:until]) < 0
            under = after + np.flatnonzero(gone)[:1]
            k = np.searchsorted(opened, s["time"][under[0]]) - i if under.size else n
            trail = o[k] if k < min(stopped, n) else lost
            parts = whole / 2 + limit(beyond, far) / 4 + trail / 4
            closed[1:] = min(beyond, stopped), min(k, stopped, n)
        closed = [int(opened[min(i + c, j)]) for c in closed]
        hours = (max(closed) - opened[i]) / 3_600_000
        rows.append(((whole - entry) / unit, (parts - entry) / unit, hours, *closed))
    schema = dict.fromkeys(["whole", "parts", "hours"], pl.Float64) | dict.fromkeys(
        CLOSED, pl.Int64
    )
    out = pl.DataFrame(rows, schema=schema, orient="row").with_columns(
        pl.col(CLOSED).cast(pl.Datetime("ms")).dt.replace_time_zone("UTC")
    )
    return pl.concat([found, out], how="horizontal")


def signless(m1: pl.DataFrame, seed: int, common: bool = False) -> pl.DataFrame:
    """The same minutes with the sign of each one drawn at random: every size, no direction.

    `common` flips the same minutes in every market, which keeps how they move together."""
    x = np.log(m1.select(BARS).to_numpy())
    x = x[1:] - x[:-1, 3:]
    minute = m1["open_time"][1:].dt.epoch("s").to_numpy() // 60 - ORIGIN if common else None
    draws = np.random.default_rng(seed).random(minute[-1] + 1 if common else len(x))
    up = (draws[minute] if common else draws) < 0.5
    x = np.where(up[:, None], x, -x[:, [0, 2, 1, 3]])
    close = np.log(m1["close"][0]) + np.cumsum(x[:, 3])
    prices = np.exp(x + np.r_[np.log(m1["close"][0]), close[:-1]][:, None])
    return m1[1:].with_columns(pl.Series(c, prices[:, k]) for k, c in enumerate(BARS))


def real(symbol: str) -> tuple[pl.DataFrame, pl.DataFrame]:
    return detect(frames(minutes(symbol)), symbol)[:2]


def random(symbol: str, seed: int) -> tuple[pl.DataFrame, pl.DataFrame]:
    m1 = signless(minutes(symbol), seed + sum(symbol.encode()) * 1000)
    f = frames(m1)
    found, counts, _ = detect(f, symbol)
    return exits(m1, f, member(found)), counts


def everywhere(work, *args) -> list[pl.DataFrame]:
    months = pl.read_parquet(UNIVERSE).filter(pl.col("month").cast(pl.Date) < CRYPTO_END.date())
    symbols = markets.RESEARCH + months["symbol"].unique().sort().to_list()
    with ProcessPoolExecutor(4, mp_context=get_context("spawn")) as pool:
        jobs = [pool.submit(work, s, *args) for s in symbols]
        parts = [j.result() for j in jobs]
    by_group = pl.col("symbol").map_elements(group, return_dtype=pl.String).alias("group")
    return [pl.concat(p).with_columns(by_group) for p in zip(*parts, strict=True)]


def funnel(counts: pl.DataFrame) -> pl.DataFrame:
    return counts.group_by("style", "group").agg(pl.col(FUNNEL).sum()).sort("style", "group")


def quality() -> None:
    found, counts = everywhere(real)
    found = member(found)
    cost = {m: markets.round_trip(m) for m in markets.RESEARCH} | crypto_costs()
    found = found.with_columns(cost=pl.col("symbol").replace_strict(cost) / pl.col("risk"))
    found = found.sort("style", "group", "time", "symbol")
    found.write_parquet(PATH)
    print(funnel(counts))
    print(
        found.group_by("style", "group", maintain_order=True).agg(
            pl.len(),
            a_year=pl.len() / pl.col("time").dt.year().n_unique(),
            months=pl.col("time").dt.truncate("1mo").n_unique(),
            longs=(pl.col("direction") == 1).mean(),
            risk_pct=100 * pl.col("risk").median(),
            reward=pl.col("reward").median(),
            cost=pl.col("cost").median(),
            cost_mean=pl.col("cost").mean(),
            cost_p90=pl.col("cost").quantile(0.9),
            break_even=((1 + pl.col("cost")) / (1 + pl.col("reward"))).median(),
        )
    )


def validate(seed: int) -> None:
    runs = [everywhere(random, seed + k) for k in range(HISTORIES)]
    found, counts = (pl.concat(r) for r in zip(*runs, strict=True))
    print(funnel(counts).with_columns(pl.col(FUNNEL) / HISTORIES))
    played = found.drop_nulls("whole")
    results = {"signals": found.height, "played": played.height}
    for (style,), g in played.group_by("style", maintain_order=True):
        month = g["time"].dt.truncate("1mo").to_list()
        fair = (1 / (1 + g["reward"])).mean()
        results[style] = {
            "n": g.height,
            "won": round((g["whole"] > 0).mean(), 4),
            "fair": round(fair, 4),
            "hours": round(g["hours"].median(), 1),
            "hours_p90": round(g["hours"].quantile(0.9), 1),
        }
        for name in ("whole", "parts"):
            t = bootstrap_test(g[name], month, "two-sided", seed=seed)
            results[style][name] = {k: round(v, 4) for k, v in t.items() if isinstance(v, float)}
    print(results)
    registry.log("validation", "reversal.random", {"seed": seed, "histories": HISTORIES}, results)


def chance(g: pl.DataFrame, effect: float, level: float, sims: int = 400) -> float | None:
    """Share of simulated histories in which the net mean is above zero at `level`, one-sided.

    Each trade wins its reward or loses 1. A trade with no gain wins just enough to pay its costs;
    `effect` turns the same share of the losses of every trade into wins. None if even winning
    every trade would not give that much. Trades of the same group, side and day win or lose
    together: markets that move as one count as one bet.
    """
    reward, cost = g["reward"].to_numpy(), g["cost"].to_numpy()
    even = np.minimum((1 + cost) / (1 + reward), 1)
    none = (even * (1 + reward) - 1 - cost).mean()  # below zero where costs exceed the reward
    share = (effect - none) / ((1 - even) * (1 + reward)).mean()
    if share > 1:
        return None
    p = even + share * (1 - even)
    day = g.select(pl.struct("group", "direction", pl.col("time").dt.date()).rank("dense"))
    day = day.to_series().to_numpy() - 1
    month = g["time"].dt.truncate("1mo")
    rng, seen = np.random.default_rng(SEED), 0
    for k in range(sims):
        won = rng.random(day.max() + 1)[day] < p
        net = np.where(won, reward, -1.0) - cost
        seen += np.quantile(block_bootstrap(net, month, 1000, seed=k), level) > 0
    return seen / sims


def power() -> None:
    found = pl.read_parquet(PATH)
    cells = [(k, g) for k, g in found.group_by("style", "group", maintain_order=True)]
    cells += [((k[0], "all"), g) for k, g in found.group_by("style", maintain_order=True)]
    with ProcessPoolExecutor(4, mp_context=get_context("spawn")) as pool:
        for level in (0.05, 0.05 / len(cells)):
            jobs = [[pool.submit(chance, g, e, level) for e in EFFECTS] for _, g in cells]
            rows = [
                (*k, g.height, *(j.result() for j in row))
                for (k, g), row in zip(cells, jobs, strict=True)
            ]
            print(f"one-sided level {level:.4f}")
            names = ["style", "group", "n", *map(str, EFFECTS)]
            print(pl.DataFrame(rows, schema=names, orient="row"))


def main() -> None:
    pl.Config.set_tbl_rows(-1).set_tbl_cols(-1).set_tbl_width_chars(170)
    if sys.argv[1] == "random":
        validate(int(sys.argv[2]) if len(sys.argv) > 2 else SEED)
    else:
        {"quality": quality, "power": power}[sys.argv[1]]()


if __name__ == "__main__":
    main()
