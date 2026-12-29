"""1-minute trade simulator (PROTOCOL §4, §6).

A trade enters at the first traded 1m open at or after its decision time, and exits at the first
of its stop, its target or its time limit. Zero-volume bars are untradable, so a stop crossed
during an outage fills at the next traded open. If the stop and the target fall in the same
minute, the stop wins. Costs: taker fees on both sides, Hyperliquid slippage and funding.

The stop may move, only in the trade's favour and only on bars already closed: behind the best
price since the entry (`trail_atr`), behind the last confirmed swing (`trail_swing`), or to the
entry price (`breakeven`). Partial exits are legs of one trade (`scale_out`), each with its own
target and costs; the stop never depends on what has been closed, so the legs share its path.

`book` simulates instead a portfolio traded to target weights at daily opens and marked at daily
closes (H6).

    uv run python -m src.backtest random     # random entries must lose about their costs
    uv run python -m src.backtest exits      # so must they under every exit policy
"""

import argparse
import heapq

import numpy as np
import polars as pl

from src import costs, registry
from src.data import scan
from src.indicators import atr
from src.signals import zigzag
from src.stats import bootstrap_test, fdr
from src.universe import UNIVERSE

RESULT = ["entry_time", "entry", "exit_time", "exit", "reason"]


def trail_bars(bars: pl.DataFrame, k: float) -> pl.DataFrame:
    """What the trailing stops read from each closed bar: its range, ATR(14), and the price of the
    k-ATR swing it confirmed, if any (never the bar of the extreme itself, PROTOCOL §4)."""
    low = pl.col("kind") == -1
    swings = zigzag(bars, k).select(
        "symbol",
        time="confirmed_at",
        swing_low=pl.when(low).then("price"),
        swing_high=pl.when(~low).then("price"),
    )
    return (
        bars.sort("symbol", "time")
        .with_columns(atr=atr(14).over("symbol"))
        .select("symbol", "open_time", "time", "high", "low", "atr")
        .join(swings, on=["symbol", "time"], how="left", maintain_order="left")
    )


def trailed(r: dict, bars: dict[str, np.ndarray], t: np.ndarray) -> np.ndarray:
    """Trailing level in force at each minute `t` from the entry on, in prices times direction.

    A bar counts from its close, and only if it closed after the entry. The best price since the
    entry ignores the bar in progress at the entry, whose range may precede it.
    """
    d, closed = r["direction"], bars["time"]
    j = slice(np.searchsorted(closed, t[0], "right"), np.searchsorted(closed, t[-1], "right"))
    level = np.full(j.stop - j.start, -np.inf)
    if r.get("trail_atr") is not None:
        extreme = d * bars["high" if d > 0 else "low"][j]
        best = np.maximum.accumulate(np.where(bars["open_time"][j] >= t[0], extreme, -np.inf))
        level = np.fmax(level, best - r["trail_atr"] * bars["atr"][j])
    if r.get("trail_swing"):
        level = np.fmax(level, d * bars["swing_low" if d > 0 else "swing_high"][j])
    level = np.r_[-np.inf, np.maximum.accumulate(level)]
    return level[np.searchsorted(closed[j], t, "right")]


def walk(trades: pl.DataFrame, m1: pl.DataFrame, trail: pl.DataFrame | None = None) -> pl.DataFrame:
    """Entry and exit of each trade on one symbol's 1m bars.

    `trades`: time (decision), direction (±1), stop and target (fractions of the entry price;
    target may be null), hold (minutes). Trades that run past the data are dropped. Optional, null
    when unused: trail_atr (distance in ATRs) and trail_swing (bool), both read from `trail`
    (trail_bars), and breakeven (fraction of the entry price: once a minute has reached it, the
    stop is at the entry price from the next minute on). `reason` is "trail" for a moved stop.
    """
    m = m1.filter(pl.col("volume") > 0).sort("open_time")
    t = m["open_time"].dt.epoch("ms").to_numpy()
    o, h, lo = (m[c].to_numpy() for c in ("open", "high", "low"))
    if trail is not None:
        ms = pl.col("open_time", "time").dt.epoch("ms")
        floats = pl.col("high", "low", "atr", "swing_low", "swing_high").cast(pl.Float64)
        columns = trail.sort("time").select(ms, floats.fill_null(np.nan))
        bars = {c.name: c.to_numpy() for c in columns}
    rows = []
    for r in trades.iter_rows(named=True):
        decided = int(r["time"].timestamp() * 1000)
        i = np.searchsorted(t, decided)
        end = np.searchsorted(t, decided + r["hold"] * 60_000)
        if end >= len(t):
            rows.append((None,) * len(RESULT))
            continue
        if i == end:  # no minute traded within the holding period
            rows.append((t[i], o[i], t[i], o[i], "time"))
            continue
        # prices times direction: in every comparison below, a short reads like a long
        d, entry, seg = r["direction"], o[i], slice(i, end)
        best, worst = (h[seg], lo[seg]) if d > 0 else (-lo[seg], -h[seg])
        initial = d * entry * (1 - d * r["stop"])
        stop = np.full(end - i, initial)
        if r.get("trail_atr") is not None or r.get("trail_swing"):
            stop = np.maximum(stop, trailed(r, bars, t[seg]))
        if r.get("breakeven") is not None:
            reached = np.flatnonzero(best >= d * entry * (1 + d * r["breakeven"]))
            if reached.size:
                after = slice(reached[0] + 1, None)
                stop[after] = np.maximum(stop[after], d * entry)
        target = d * entry * (1 + d * r["target"]) if r["target"] is not None else np.inf
        hit_stop = worst <= stop
        hits = hit_stop | (best >= target)
        if hits.any():
            k = int(np.argmax(hits))
            if hit_stop[k]:  # beyond the stop at the open (a gap): filled at the open
                reason = "trail" if stop[k] > initial else "stop"
                rows.append((t[i], entry, t[i + k], d * min(d * o[i + k], stop[k]), reason))
            else:
                rows.append((t[i], entry, t[i + k], d * target, "target"))
        else:
            rows.append((t[i], entry, t[end], o[end], "time"))
    out = pl.DataFrame(rows, schema=RESULT, orient="row").with_columns(
        pl.col("entry_time", "exit_time").cast(pl.Datetime("ms")).dt.replace_time_zone("UTC")
    )
    return pl.concat([trades, out], how="horizontal")


def scale_out(trades: pl.DataFrame, legs: list[tuple[float, float | None]]) -> pl.DataFrame:
    """Split each trade into legs (share of the position, target in units of the stop distance).

    Every leg is a row with the trade's id in `trade` and its share in `weight`. Costs are
    proportional to notional, so a leg pays its share of the entry and all of its own exit.
    """
    if abs(sum(w for w, _ in legs) - 1) > 1e-9:
        raise ValueError(f"the legs must add up to the whole position: {legs}")
    split = pl.DataFrame(legs, schema={"weight": pl.Float64, "r": pl.Float64}, orient="row")
    return (
        trades.with_row_index("trade")
        .join(split, how="cross")
        .with_columns(target=pl.col("r") * pl.col("stop"))
        .drop("r")
    )


def whole(legs: pl.DataFrame, by: list[str]) -> pl.DataFrame:
    """One row per trade from its simulated legs: returns and costs on the full position."""
    return legs.group_by(by, maintain_order=True).agg(
        pl.col("entry_time").first(),
        pl.col("exit_time").max(),
        (pl.col("gross", "fees", "slippage", "funding", "net") * pl.col("weight")).sum(),
    )


def simulate(trades: pl.DataFrame, trail: pl.DataFrame | None = None) -> pl.DataFrame:
    """Walk every trade on its symbol's guarded 1m data and attach costs and net returns.

    `trail`: trail_bars of every symbol, needed only by trailing stops.
    """
    columns = ["open_time", "open", "high", "low", "volume"]
    walked = [
        walk(
            group,
            scan("klines/1m", [symbol]).select(columns).collect(),
            None if trail is None else trail.filter(pl.col("symbol") == symbol),
        )
        for (symbol,), group in trades.group_by("symbol")
    ]
    w = pl.concat(walked).drop_nulls("exit_time")
    hl, mapping = costs.hourly(), pl.read_parquet(costs.MAPPING)
    binance = scan("fundingRate").select("symbol", "time", "funding_rate").collect()
    entries, exits = w.select("symbol", time="entry_time"), w.select("symbol", time="exit_time")
    minute = costs.at_minute(pl.concat([entries, exits]), mapping)
    return w.with_columns(
        gross=pl.col("direction") * (pl.col("exit") / pl.col("entry") - 1),
        fees=pl.lit(2 * costs.TAKER),
        slippage=costs.slippage(entries, hl, mapping, minute)
        + costs.slippage(exits, hl, mapping, minute),
        funding=costs.funding(w, hl, mapping, binance),
    ).with_columns(net=pl.col("gross") - pl.col("fees") - pl.col("slippage") - pl.col("funding"))


def size(results: pl.DataFrame, max_leverage: float, risk: float = 0.005) -> pl.DataFrame:
    """Add `size`, each row's notional as a fraction of a fixed equity: a stop-out loses `risk`.

    `max_leverage` caps the total notional open at once. Trades entering in the same minute share
    what is left of it pro rata, down to zero. A position that exits within that minute still
    counts, since the order inside a minute is unknown. Legs count by their `weight`.
    """
    weight = pl.col("weight") if "weight" in results.columns else pl.lit(1.0)
    r = results.sort("entry_time", maintain_order=True)
    wanted = r.select(weight * risk / pl.col("stop")).to_series().to_numpy()
    entry, exit_ = (r[c].dt.epoch("ms").to_numpy() for c in ("entry_time", "exit_time"))
    sizes, held, used = np.zeros(r.height), [], 0.0
    starts = np.flatnonzero(np.r_[True, entry[1:] != entry[:-1]])
    for a, b in zip(starts, np.r_[starts[1:], r.height], strict=True):
        while held and held[0][0] < entry[a]:
            used -= heapq.heappop(held)[1]
        sizes[a:b] = wanted[a:b] * min(1.0, max(max_leverage - used, 0.0) / wanted[a:b].sum())
        used += sizes[a:b].sum()
        for x in zip(exit_[a:b], sizes[a:b], strict=True):
            heapq.heappush(held, x)
    return r.with_columns(size=sizes)


def daily(sized: pl.DataFrame) -> np.ndarray:
    """Daily returns of the trades at their `size`.

    Each trade's return is booked on its exit day; marking open trades to market would smooth
    multi-day holds and is worth adding once strategies hold for days.
    """
    pnl = sized.group_by(day=pl.col("exit_time").dt.date()).agg(
        r=(pl.col("size") * pl.col("net")).sum()
    )
    days = pl.date_range(pnl["day"].min(), pnl["day"].max(), "1d", eager=True).alias("day")
    return pl.DataFrame(days).join(pnl, on="day", how="left")["r"].fill_null(0.0).to_numpy()


def book(panel: pl.DataFrame, targets: pl.DataFrame) -> pl.DataFrame:
    """Per symbol and day, a book traded to target weights on a fixed capital of 1 (H6).

    `panel`: symbol, open_time, open, close, tradable, funding (the rate a long pays over the day),
    slip_open (on rebalance days) and slip_exit (only on the last traded bar of a symbol that stops
    trading). `targets`: symbol, open_time, weight. On every rebalance day, each position on a
    tradable bar is traded at the open to its target, 0 if it has none; one on an untradable bar is
    kept. A rebalance day is one with a target, so a rebalance into cash needs a target of 0, or
    the positions are kept. A symbol that stops trading is closed at its last close. Funding is
    charged on the day's opening notional, which ignores its drift within the day.
    """
    trade = pl.col("open_time").is_in(targets["open_time"].unique().implode()) & pl.col("tradable")
    units = pl.when(trade).then(pl.col("weight").fill_null(0.0) / pl.col("open"))
    p = (
        panel.join(targets, on=["symbol", "open_time"], how="left")
        .sort("symbol", "open_time")
        .with_columns(units=units.forward_fill().over("symbol").fill_null(0.0))
        .with_columns(
            prev=pl.col("units").shift(1, fill_value=0.0).over("symbol"),
            gap=(pl.col("open") - pl.col("close").shift(1)).over("symbol").fill_null(0.0),
            day=pl.col("close") - pl.col("open"),
        )
    )
    at_open = (pl.col("units") - pl.col("prev")).abs() * pl.col("open")
    at_exit = pl.col("units").abs() * pl.col("close") * pl.col("slip_exit").is_not_null()
    out = p.with_columns(
        gross=pl.col("prev") * pl.col("gap") + pl.col("units") * pl.col("day"),
        long=pl.col("prev").clip(0) * pl.col("gap") + pl.col("units").clip(0) * pl.col("day"),
        traded=at_open + at_exit,
        fees=costs.TAKER * (at_open + at_exit),
        slippage=at_open * pl.col("slip_open").fill_null(0.0)
        + at_exit * pl.col("slip_exit").fill_null(0.0),
        funding=pl.col("units") * pl.col("open") * pl.col("funding"),
    )
    return out.with_columns(
        net=pl.col("gross") - pl.col("fees") - pl.col("slippage") - pl.col("funding")
    )


def random_entries(n: int, seed: int) -> pl.DataFrame:
    """Random universe members at random 1h closes, random direction, ±2 ATR(1h), 24h limit."""
    universe = pl.read_parquet(UNIVERSE).select("symbol", "month")
    bars = (
        scan("bars/1h", universe["symbol"].unique().to_list())
        .select("symbol", "time", "high", "low", "close", "tradable")
        .collect()
        .sort("symbol", "time")
        .with_columns(atr_pct=atr(14).over("symbol") / pl.col("close"))
        .with_columns(month=pl.col("time").dt.truncate("1mo"))
        .join(universe, on=["symbol", "month"])
        .filter(pl.col("tradable"), pl.col("atr_pct").is_not_null())
    )
    rng = np.random.default_rng(seed)
    picked = bars[rng.choice(bars.height, size=n, replace=False)]
    return picked.select(
        "symbol",
        "time",
        direction=pl.Series(rng.choice([-1, 1], size=n)),
        stop=2 * pl.col("atr_pct"),
        target=2 * pl.col("atr_pct"),
        hold=pl.lit(24 * 60),
    )


def exit_policies(entries: pl.DataFrame) -> pl.DataFrame:
    """The same entries under each exit policy (FOUNDATIONS §6), as legs. R is the 2-ATR stop."""
    e = entries.with_columns(hold=pl.lit(72 * 60))
    runner = e.with_columns(target=pl.lit(None, pl.Float64))
    breakeven = pl.col("stop").alias("breakeven")  # once 1 R ahead
    policies = {
        "X5 fixed": scale_out(e, [(1.0, 1.0)]),
        "X2 atr trail": scale_out(runner.with_columns(trail_atr=pl.lit(3.0)), [(1.0, None)]),
        "X6 swing trail": scale_out(runner.with_columns(trail_swing=True), [(1.0, None)]),
        "X7 breakeven": scale_out(e.with_columns(breakeven), [(1.0, 2.0)]),
        "X8 partial": scale_out(e, [(0.5, 1.0), (0.5, 2.0)]),
        "X2+X7+X8": scale_out(
            runner.with_columns(breakeven, trail_atr=pl.lit(3.0)), [(0.5, 1.0), (0.5, None)]
        ),
    }
    return pl.concat(
        [p.with_columns(policy=pl.lit(name)) for name, p in policies.items()], how="diagonal"
    )


def validate_exits(n: int, seed: int) -> None:
    """Random entries under every policy: gross must be about zero, net about minus the costs."""
    entries = random_entries(n, seed)
    bars = scan("bars/1h", entries["symbol"].unique().to_list()).collect()
    legs = simulate(exit_policies(entries), trail_bars(bars, 2))
    trades = whole(legs, ["policy", "trade"])
    results = {}
    for (policy,), r in trades.group_by("policy", maintain_order=True):
        months = r["entry_time"].dt.strftime("%Y-%m")
        mine = legs.filter(pl.col("policy") == policy)
        sized = size(mine, max_leverage=3.0)
        results[policy] = {
            "trades": r.height,
            "gross": bootstrap_test(r["gross"], months, alternative="two-sided"),
            **{c: float(r[c].mean()) for c in ("fees", "slippage", "funding", "net")},
            "hours": float((r["exit_time"] - r["entry_time"]).dt.total_minutes().mean() / 60),
            "exits": dict(sorted(mine["reason"].value_counts().iter_rows())),
            "size_kept": float(
                sized["size"].sum() / (sized["weight"] * 0.005 / sized["stop"]).sum()
            ),
        }
    rejected = fdr([r["gross"]["p"] for r in results.values()])
    summary = {
        "policies": results,
        "gross_differs_from_zero": dict(zip(results, rejected, strict=True)),
    }
    config = {"n": n, "seed": seed, "stop_atr": 2, "trail_atr": 3, "swing_k": 2, "hold_h": 72}
    registry.log("validation", "engine.exit_policies", config | {"max_leverage": 3}, summary)
    for policy, r in results.items():
        print(policy, r)
    print(summary["gross_differs_from_zero"])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("command", choices=["random", "exits"])
    ap.add_argument("--n", type=int, default=20_000)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    if a.command == "exits":
        return validate_exits(a.n, a.seed)
    r = simulate(random_entries(a.n, a.seed))
    months = r["entry_time"].dt.strftime("%Y-%m")
    summary = {
        "trades": r.height,
        "gross": bootstrap_test(r["gross"], months, alternative="two-sided"),
        "costs": float((r["fees"] + r["slippage"] + r["funding"]).mean()),
        "net": float(r["net"].mean()),
        "exits": dict(r["reason"].value_counts().iter_rows()),
    }
    registry.log("validation", "engine.random_entries", {"n": a.n, "seed": a.seed}, summary)
    print(summary)
    cost = pl.col("fees") + pl.col("slippage") + pl.col("funding")
    by_year = r.group_by(year=pl.col("entry_time").dt.year()).agg(
        trades=pl.len(), gross=pl.col("gross").mean(), costs=cost.mean(), net=pl.col("net").mean()
    )
    print(by_year.sort("year"))


if __name__ == "__main__":
    main()
