"""Support and resistance levels, their touches, and comparable control levels (PROTOCOL §10).

Touches are read on 1h bars. A level is a line with a value for each bar in which it is alive, and
that value is known before the bar opens:

    day, week   high and low of the previous day and of the previous week
    round       multiples of a step of 1 or 5 times a power of ten, at least STEP daily ATR apart
    swing       confirmed daily swing highs and lows
    base        the ceiling of a sideways stretch of several days that price left upwards, or the
                floor of one it left downwards
    range20     highest high and lowest low of the last 20 days
    ma200       200-day simple moving average
    band        daily Bollinger bands (20, 2)
    channel     both sides of a 1h channel through four consecutive swings

    uv run python -m src.levels    # writes data/events/levels.parquet and level_controls.parquet

Nothing here computes a return after a touch: the output is counts, and the balance between the
touches and their controls as measured before each touch.
"""

from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context

import numpy as np
import polars as pl

from src import markets
from src.data import scan
from src.events import OUT
from src.indicators import atr
from src.price_action import K
from src.regime import r0
from src.signals import swings
from src.universe import UNIVERSE

TOUCHES, CONTROLS = OUT / "levels.parquet", OUT / "level_controls.parquet"
TYPES = ["day", "week", "round", "swing", "base", "range20", "ma200", "band", "channel"]
DAY = 24  # 1h bars without contact before a touch counts, and the span of the approach
AWAY = 1.0  # least distance to the level at the start of the approach, in ATR(1h)
LIFE = 60 * DAY  # bars in which a swing or a base is remembered
BASE_DAYS, BASE_WIDTH, LEAVE = 5, 2.5, 1.0  # least days; greatest height and least exit, in ATR(1d)
STEP = 0.5  # keeps every cent of EURUSD, where orders are known to gather, in the grid
PARALLEL = 0.75  # channel: least ratio between its widths at the first and the last swing
DRAWS, YEAR = 10, 365  # controls kept per touch, and days around it in which they are sought
CLOCK = 2  # greatest difference in hour of the day between a touch and its controls
STRETCH = [
    1.0,
    0.95,
    1.05,
    0.9,
    1.1,
    0.85,
    1.15,
]  # their distance, over the touch's: first that fits
APART = 0.5  # controls closer than this to a real level of the same type are dropped, in ATR(1h)


def bases(high: np.ndarray, low: np.ndarray, close: np.ndarray, atr_: np.ndarray) -> list[tuple]:
    """(first day, last day, bottom, top, day it is known) of each base left upwards.

    A base is at least BASE_DAYS days in a row within BASE_WIDTH times the ATR of the day before
    it. It grows while days close inside and the height allows it. It counts once a day closes
    LEAVE times that ATR above the top, before any close back below the top.
    """
    out, first, n = [], 1, len(close)
    while first + BASE_DAYS <= n:
        end, unit = first + BASE_DAYS, atr_[first - 1]
        top, bottom = high[first:end].max(), low[first:end].min()
        if not top - bottom <= BASE_WIDTH * unit:  # also while the ATR warms up
            first += 1
            continue
        while end < n and bottom <= close[end] <= top:
            grown = max(top, high[end]), min(bottom, low[end])
            if grown[0] - grown[1] > BASE_WIDTH * unit:
                break
            (top, bottom), end = grown, end + 1
        for t in range(end, n):
            if close[t] <= top:
                break
            if close[t] >= top + LEAVE * unit:
                out.append((first, end - 1, bottom, top, t))
                break
        first = end
    return out


def channels(high: np.ndarray, low: np.ndarray, pivots: list[tuple]) -> list[tuple]:
    """(first bar, confirming bar, [(kind, price at the first bar, slope)] of both sides).

    Four consecutive swings give two highs and two lows, and one line through each pair. They are a
    channel when the widths at the first and at the last swing are alike.
    """
    out = []
    for four in zip(pivots, pivots[1:], pivots[2:], pivots[3:], strict=False):
        first, last = four[0][0], four[3][0]
        sides = []
        for (i, kind, _), (j, _, _) in (four[::2], four[1::2]):
            x = high if kind == 1 else low
            slope = (x[j] - x[i]) / (j - i)
            sides.append((kind, x[i] - slope * (i - first), slope))
        (k, a, u), (_, b, v) = sides
        w0, w1 = k * (a - b), k * (a - b + (u - v) * (last - first))
        if min(w0, w1) > 0 and min(w0, w1) >= PARALLEL * max(w0, w1):
            out.append((first, four[3][2], sides))
    return out


def lines(x: dict, d: dict) -> list[tuple]:
    """(type, kind, first bar, value at each bar from it on) of every level of one symbol.

    `x` holds 1h bars and `d` daily ones; `d["at"]` is the first 1h bar that opens once the daily
    bar has closed. `kind` is +1 for a high, -1 for a low and 0 for a level that is neither.
    """
    out, n, at = [], len(x["close"]), d["at"]
    sides = ((1, "high", np.max), (-1, "low", np.min))

    def flat(name: str, kind: int, born: int, end: int, price: float) -> None:
        if born < min(end, n):
            out.append((name, kind, born, np.full(min(end, n) - born, price)))

    for name in ("day", "week"):
        cuts = np.r_[np.flatnonzero(np.r_[True, np.diff(x[name]) != 0]), n]
        for before, a, b in zip(cuts, cuts[1:], cuts[2:], strict=False):
            for kind, side, best in sides:
                flat(name, kind, a, b, best(x[side][before:a]))

    # the step is set by the last daily ATR of the previous week, and kept while it stays the same
    known = np.searchsorted(at, np.arange(n), "right") - 1
    unit = np.where(known < 0, np.nan, STEP * d["atr"][known])
    start = np.flatnonzero(np.r_[True, np.diff(x["week"]) != 0])
    unit = unit[start]
    power = 10.0 ** np.floor(np.log10(unit))
    step = np.where(unit <= power, power, np.where(unit <= 5 * power, 5 * power, 10 * power))
    new = np.flatnonzero(np.r_[True, ~np.isclose(step[1:], step[:-1], rtol=1e-6, atol=0)])
    for i, j in zip(new, np.r_[new[1:], len(start)], strict=True):
        a, b = start[i], start[j] if j < len(start) else n
        # not while the ATR warms up, nor on a halted symbol, whose ATR decays towards zero
        if step[i] > 1e-4 * x["close"][a]:
            lowest, highest = x["low"][a:b].min() // step[i], x["high"][a:b].max() // step[i]
            for rung in range(max(int(lowest), 1), int(highest) + 2):
                flat("round", 0, a, b, rung * step[i])

    for bar, kind, confirmed in d["pivots"]:
        born = at[confirmed]
        flat("swing", kind, born, born + LIFE, d["high" if kind == 1 else "low"][bar])

    for kind, hi, lo in ((1, d["high"], d["low"]), (-1, -d["low"], -d["high"])):
        for *_, top, t in bases(hi, lo, kind * d["close"], d["atr"]):
            flat("base", kind, at[t], at[t] + LIFE, kind * top)

    for kind, side, _ in sides:
        best = d[f"{side}20"]
        new = np.flatnonzero(np.r_[True, best[1:] != best[:-1]])
        for i, j in zip(new, np.r_[new[1:], len(best)], strict=True):
            if not np.isnan(best[i]):
                flat("range20", kind, at[i], at[j] if j < len(best) else n, best[i])

    for name, kind, column in (("ma200", 0, "ma200"), ("band", 1, "upper"), ("band", -1, "lower")):
        path = np.where(known < 0, np.nan, d[column][known])
        alive = np.flatnonzero(~np.isnan(path))
        if alive.size:
            out.append((name, kind, int(alive[0]), path[alive[0] :]))

    found = channels(x["high"], x["low"], swings(x["high"], x["low"], x["atr"], K))
    for i, (first, confirmed, both) in enumerate(found):
        # drawn for as long as it took to form, or until the next channel replaces it
        end = min(2 * confirmed - first, n, found[i + 1][1] + 1 if i + 1 < len(found) else n)
        bars = np.arange(confirmed + 1, end)
        for kind, price, slope in both:
            if bars.size:
                out.append(("channel", kind, confirmed + 1, price + slope * (bars - first)))
    return out


def touches(x: dict, born: int, path: np.ndarray) -> list[tuple]:
    """(bar, side, bars of approach, distance at its start, number of the touch) of one level.

    A touch is the first contact in DAY bars, or since the level exists. The approach starts at the
    close before that span, and price must be at least AWAY ATR(1h) from the level there. `side` is
    +1 when price comes down to the level (support) and -1 when it comes up to it. A bar that jumps
    over the level is a contact, but not a touch: nothing traded at that price.
    """
    skip = max(1 - born, 0)  # the first bar of the data has no close before it
    born, path = born + skip, path[skip:]
    bars = slice(born, born + len(path))
    before = x["close"][born - 1 : born - 1 + len(path)]
    high, low = x["high"][bars], x["low"][bars]
    contact = np.flatnonzero((np.minimum(low, before) <= path) & (path <= np.maximum(high, before)))
    fresh = contact[np.r_[True, np.diff(contact) >= DAY]] if contact.size else contact
    out = []
    for number, i in enumerate(fresh, 1):
        lag = int(min(DAY, i + 1))
        start = born + i - lag  # the bar at whose close the approach starts
        distance = (x["close"][start] - path[i - lag + 1]) / x["atr"][start]
        side = 1 if distance > 0 else -1
        if (
            abs(distance) >= AWAY
            and low[i] <= path[i] <= high[i]
            and side * (before[i] - path[i]) > 0
        ):
            out.append((int(born + i), side, lag, float(distance), number))
    return out


def comparable(x: dict, bars: np.ndarray, distance: float, shape: np.ndarray) -> np.ndarray:
    """Value at each of `bars` of a control level first touched there, nan where there is none.

    The control repeats the approach of a real touch at another time: it lies at the same distance
    from price, in ATR(1h), as many bars before, and moves like the real level did (`shape`, its
    change in ATR since then). It must be touched exactly at the bar and not before.
    """
    lag = len(shape)
    start = bars - lag
    unit = x["atr"][start][:, None]
    level = x["close"][start][:, None] + (shape - distance) * unit
    span = start[:, None] + np.arange(1, lag + 1)
    before, high, low = x["close"][span - 1], x["high"][span], x["low"][span]
    side = np.sign(distance)
    contact = (np.minimum(low, before) <= level) & (level <= np.maximum(high, before))
    good = (
        ~contact[:, :-1].any(axis=1)
        & (low[:, -1] <= level[:, -1])
        & (level[:, -1] <= high[:, -1])
        & (side * (before[:, -1] - level[:, -1]) > 0)
    )
    return np.where(good, level[:, -1], np.nan)


def impulse(x: dict, d: dict, t: int, side: int, level: float) -> tuple:
    """How far into the last daily impulse the level lies, and how fast price came back to it.

    For a support, the impulse runs from the last confirmed daily swing low to the highest high
    since. `retrace` is the share of it given back at the level; `pace`, the speed of the way back
    over the speed of the impulse, below 1 when the retracement is the slower one.
    """
    origin = next(
        (b for b, kind, c in reversed(d["pivots"]) if kind == -side and d["at"][c] <= t), None
    )
    if origin is None:
        return None, None
    a = d["at"][origin - 1] if origin else 0  # the first 1h bar of the day of the swing
    up, down = (x["high"], x["low"]) if side == 1 else (-x["low"], -x["high"])
    a += int(np.argmin(down[a : max(d["at"][origin], a + 1)]))
    top = a + int(np.argmax(up[a:t]))
    if top == a or up[top] <= side * level:
        return None, None
    retrace = (up[top] - side * level) / (up[top] - down[a])
    return float(retrace), float(retrace * (top - a) / (t - top))


def alive(found: list[tuple], n: int) -> np.ndarray:
    """Values of the levels of one type at each bar, one row for each that can coexist."""
    rows, free = [], []
    for _, _, born, path in sorted(found, key=lambda line: line[2]):
        row = next((r for r, end in enumerate(free) if end <= born), None)
        if row is None:
            row = len(rows)
            rows.append(np.full(n, np.nan))
            free.append(0)
        rows[row][born : born + len(path)] = path
        free[row] = born + len(path)
    return np.array(rows).reshape(-1, n)


def arrays(h1: pl.DataFrame, h4: pl.DataFrame, d1: pl.DataFrame) -> tuple[dict, dict]:
    """The 1h and daily bars of one symbol as arrays, with the indicators the levels need.

    `h1` also brings `day` and `week` (the session of each bar), `hour` (local) and `usable`.
    """
    h1 = r0(h1.sort("time").with_columns(atr=atr(14)), h4, d1).sort("time")
    d1 = d1.sort("time").with_columns(
        atr=atr(14),
        high20=pl.col("high").rolling_max(20),
        low20=pl.col("low").rolling_min(20),
        ma200=pl.col("close").rolling_mean(200),
        ma20=pl.col("close").rolling_mean(20),
        sd20=pl.col("close").rolling_std(20, ddof=0),
    )
    d1 = d1.with_columns(
        upper=pl.col("ma20") + 2 * pl.col("sd20"), lower=pl.col("ma20") - 2 * pl.col("sd20")
    )
    prices = ["high", "low", "close", "atr"]
    x = {c: h1[c].cast(pl.Float64).fill_null(np.nan).to_numpy() for c in prices}
    x |= {c: h1[c].cast(pl.Date).to_physical().to_numpy() for c in ("day", "week")}
    x["hour"], x["usable"] = h1["hour"].to_numpy(), h1["usable"].to_numpy()
    # the background is the one known before the bar of the touch opens
    x["cell"] = h1["cell"].shift(1).to_numpy()
    x["move"] = np.full(len(h1), np.nan)
    month = 20 * DAY  # 20 daily bars; the ATR is scaled to what a random walk would cover in them
    change = x["close"][month:-1] - x["close"][: -month - 1]
    x["move"][month + 1 :] = change / (x["atr"][month:-1] * month**0.5)
    d = {c: d1[c].cast(pl.Float64).fill_null(np.nan).to_numpy()
         for c in [*prices, "high20", "low20", "ma200", "upper", "lower"]}  # fmt: skip
    opened = h1["open_time"].dt.epoch("ms").to_numpy()
    d["at"] = np.searchsorted(opened, d1["time"].dt.epoch("ms").to_numpy())
    d["pivots"] = swings(d["high"], d["low"], d["atr"], K)
    return x, d


def detect(x: dict, d: dict, found: list[tuple] | None = None) -> tuple[pl.DataFrame, dict]:
    """Every usable touch, one row per type, bar and side; and the live levels of each type.

    When a bar reaches several levels of a type from the same side, the first one reached is kept
    and `reached` counts them all. `shape` is the level's path during the approach, in ATR(1h).
    `found` replaces the levels of `lines`.
    """
    rows, found = [], lines(x, d) if found is None else found
    for name, kind, born, path in found:
        for t, side, lag, distance, number in touches(x, born, path):
            if not x["usable"][t] or x["cell"][t] is None:
                continue
            i, start = t - born, t - lag
            shape = (path[i - lag + 1 : i + 1] - path[i - lag + 1]) / x["atr"][start]
            level = float(path[i])
            # the count means nothing for a line that never ends
            number = None if name in ("ma200", "band") else number
            rows.append((name, kind, t, side, level, lag, distance, number, x["cell"][t],
                         *impulse(x, d, t, side, level), shape.tolist()))  # fmt: skip
    schema = {"type": pl.String, "kind": pl.Int64, "bar": pl.Int64, "side": pl.Int64,
              "level": pl.Float64, "lag": pl.Int64, "distance": pl.Float64, "touch": pl.Int64,
              "cell": pl.String, "retrace": pl.Float64, "pace": pl.Float64,
              "shape": pl.List(pl.Float64)}  # fmt: skip
    key = ["type", "bar", "side"]
    out = (
        pl.DataFrame(rows, schema=schema, orient="row")
        .with_columns(reached=pl.len().over(key))
        .sort(*key, pl.col("level") * pl.col("side"), "touch", descending=[False] * 3 + [True] * 2)
        .unique(key, keep="first", maintain_order=True)
    )
    n = len(x["close"])
    return out, {name: alive([f for f in found if f[0] == name], n) for name in TYPES}


def pool(x: dict, levels: np.ndarray, touch: dict, near: np.ndarray) -> tuple:
    """Every control of one touch among the bars `near` of its background: (bars, values)."""
    near = near[(near >= touch["lag"]) & (np.abs(near - touch["bar"]) >= DAY)]
    value = np.full(len(near), np.nan)
    for ratio in STRETCH:
        left = np.flatnonzero(np.isnan(value))
        value[left] = comparable(x, near[left], ratio * touch["distance"], np.array(touch["shape"]))
    near, value = near[~np.isnan(value)], value[~np.isnan(value)]
    gap = np.abs(levels[:, near] - value)
    real = (gap < APART * x["atr"][near - 1]).any(axis=0)
    return near[~real], value[~real]


def pools(x: dict, found: pl.DataFrame, levels: dict):
    """(touch, bars, values) of every control that fits each touch, in the order of `found`.

    They come from the same symbol, trend and volatility cell and time of day, within YEAR days
    before or after. As in any matched baseline, a control may be later than its touch; each is
    defined with nothing later than its own bar.
    """
    ready, dates = x["usable"] & ~np.isnan(x["move"]), x["day"]
    groups = {}
    for cell in {c for c in x["cell"] if c is not None}:
        same = ready & (x["cell"] == cell)
        for hour in range(24):
            apart = np.abs(x["hour"] - hour)
            groups[cell, hour] = np.flatnonzero(same & (np.minimum(apart, 24 - apart) <= CLOCK))
    for r in found.iter_rows(named=True):
        t = r["bar"]
        near = groups[r["cell"], x["hour"][t]]
        a, b = np.searchsorted(dates[near], (dates[t] - YEAR, dates[t] + YEAR + 1))
        yield r, *pool(x, levels[r["type"]], r, near[a:b])


def closest(x: dict, bars: np.ndarray, t: int) -> np.ndarray:
    """Positions in `bars` of the DRAWS whose previous 20-day move is closest to that of bar t."""
    return np.argsort(np.abs(x["move"][bars] - x["move"][t]), kind="stable")[:DRAWS]


def controls(x: dict, found: pl.DataFrame, levels: dict) -> pl.DataFrame:
    """Up to DRAWS control touches for each touch: (event, bar, value), and `pool`, how many fit."""
    out = []
    for event, (r, bars, values) in enumerate(pools(x, found, levels)):
        for i in closest(x, bars, r["bar"]):
            out.append((event, int(bars[i]), float(values[i]), len(bars)))
    schema = {"event": pl.Int64, "bar": pl.Int64, "level": pl.Float64, "pool": pl.Int64}
    return pl.DataFrame(out, schema=schema, orient="row")


def load(symbol: str) -> tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame]:
    """1h, 4h and daily bars of a crypto symbol or of a market, before its hold-out."""
    if symbol in markets.RESEARCH:
        h1, h4, d1 = markets.bars(markets.scan([symbol]))
        return h1.with_columns(usable=pl.lit(True)), h4, d1
    h1, h4, d1 = (scan(f"bars/{tf}", [symbol]).collect().sort("time") for tf in ("1h", "4h", "1d"))
    months = pl.read_parquet(UNIVERSE).filter(pl.col("symbol") == symbol)["month"].implode()
    opened = pl.col("open_time")
    return (
        h1.with_columns(
            day=opened.dt.date(),
            week=opened.dt.date().dt.truncate("1w"),
            hour=opened.dt.hour(),
            usable=pl.col("tradable") & pl.col("time").dt.truncate("1mo").is_in(months),
        ),
        h4,
        d1,
    )


def run(symbol: str) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Touches and controls of one symbol, with what was known of each before it."""
    h1, h4, d1 = load(symbol)
    x, d = arrays(h1, h4, d1)
    found, levels = detect(x, d)
    drawn = controls(x, found, levels)
    # for the balance: price's own path before the bar of the touch, never after it
    past = h1.sort("time").select(
        pl.col("time").dt.cast_time_unit("ms"),
        atr_pct=pl.Series(x["atr"]).shift(1) / pl.col("close").shift(1),
        move=pl.Series(x["move"]),
    )
    found = found.with_row_index("event").with_columns(pl.col("event").cast(pl.Int64))
    counts = drawn.group_by("event").agg(pl.col("pool").first())
    found = found.join(counts, on="event", how="left").with_columns(pl.col("pool").fill_null(0))
    out = [
        pl.concat([df, past[df["bar"]]], how="horizontal")
        .select(pl.lit(symbol).alias("symbol"), pl.exclude("bar", "shape"))
        .with_columns(sample=pl.lit("markets" if symbol in markets.RESEARCH else "crypto"))
        for df in (found.sort("event"), drawn)
    ]
    return out[0], out[1]


def balance(found: pl.DataFrame, drawn: pl.DataFrame) -> pl.DataFrame:
    """Touches against the mean of their controls in what was known before each touch.

    `move` is the move of the last 480 hours over the distance that the ATR(1h) gives a random walk,
    signed by the side of the level: negative when price had been heading for it.
    """
    mean = drawn.group_by("symbol", "event").agg(pl.col("atr_pct", "move").mean())
    both = found.join(mean, on=["symbol", "event"], suffix="_control")
    move, control = (pl.col(c) * pl.col("side") for c in ("move", "move_control"))
    return both.group_by("sample", "type").agg(
        atr=(pl.col("atr_pct") / pl.col("atr_pct_control")).log().mean().exp(),
        move=move.mean(),
        move_control=control.mean(),
        gap_sd=(move - control).mean() / move.std(),
    )


def main() -> None:
    symbols = pl.read_parquet(UNIVERSE)["symbol"].unique().sort().to_list() + markets.RESEARCH
    with ProcessPoolExecutor(4, mp_context=get_context("spawn")) as workers:
        parts = list(workers.map(run, symbols))
    found, drawn = (pl.concat([p[i] for p in parts]) for i in (0, 1))
    found.write_parquet(TOUCHES)
    drawn.write_parquet(CONTROLS)
    order = pl.col("type").replace_strict({t: i for i, t in enumerate(TYPES)})
    with pl.Config(tbl_rows=-1, tbl_cols=-1, tbl_width_chars=160):
        print(
            found.group_by("sample", "type")
            .agg(
                pl.len(),
                support=(pl.col("side") == 1).mean(),
                first=(pl.col("touch") == 1).mean(),
                distance=pl.col("distance").abs().median(),
                pool=pl.col("pool").median(),
                full=(pl.col("pool") >= DRAWS).mean(),
                none=(pl.col("pool") == 0).mean(),
            )
            .sort("sample", order)
        )
        print(balance(found, drawn).sort("sample", order))
        print(
            found.with_columns(
                pl.when(pl.col("sample") == "crypto").then(pl.lit("crypto")).otherwise("symbol")
                .alias("market")
            ).pivot("type", index="market", values="level", aggregate_function="len")
            .select("market", *TYPES).sort("market")
        )  # fmt: skip


if __name__ == "__main__":
    main()
