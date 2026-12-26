"""H25: the map of prices (PROTOCOL §16 and §17): levels, opening gaps and classical figures.

    uv run python -m src.price_map random    # 200 maps without any effect, logged, first
    uv run python -m src.price_map H25       # the map, logged, once

Every event is compared with a control that needs no choice. A figure, with entries at the same hour
of other weeks (days in crypto) in the same market and direction, with its stop, objective and limit
as fractions of the price. A gap, with the other sessions of its market and year on the same side. A
level, with its control levels (src.level_map).

`random` never reads what follows a real event with its own side: all the figures, and all the gaps,
move together in time, which keeps how they cluster and overlap. Levels move as in H17.
"""

import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime, timedelta
from multiprocessing import get_context

import numpy as np
import polars as pl

from src import cells, figures, level_map, registry
from src.events import OUT
from src.level_map import MAP_END, NEAR
from src.reversal import member, minutes
from src.stats import block_bootstrap, bootstrap_test, fdr
from src.universe import UNIVERSE

TF = "1h"
FIGURES = {"currencies": ["double", "head_shoulders", "triangle", "wedge", "flag"],
           "crypto": ["double"]}  # fmt: skip
CELLS = [f"level {kind}, {group}" for group, kind, _ in level_map.LATER] + ["opening_gap, indices"]
CELLS += [f"{figure}, {group}" for group, names in FIGURES.items() for figure in names]
MAPS = 200  # random maps, and random entries of each figure
MIN_CONTROLS = 20  # random entries that a figure needs
HOLE = timedelta(days=4)  # longest wait for the first bar after a random moment
# Start, step and end of the times at which random entries of each group may fall
SPAN = {
    "currencies": (datetime(2003, 1, 5, tzinfo=UTC), timedelta(weeks=1), MAP_END),
    "indices": (datetime(2011, 1, 3, tzinfo=UTC), timedelta(weeks=1), MAP_END),
    "crypto": (datetime(2020, 2, 1, tzinfo=UTC), timedelta(days=1), cells.CRYPTO_END),
}
Q, REPS = 0.05, 10_000
SEED = 250  # of the registered validation
MAX_REJECTED, MAX_CELL = 0.075, 0.12  # PROTOCOL §16
MIN_EVENTS, SHARE, MIN_YEARS = 20, 2 / 3, 6
DETAIL = {  # described only: what the number of each figure splits it by
    "head_shoulders": ("neckline slopes with the trade", pl.col("detail") > 0),
    "double": ("three lows or highs", pl.col("detail") == 3),
    "triangle": ("breaks after two thirds", pl.col("detail") > 2 / 3),
}


def displaced(time: pl.Series, group: str) -> tuple[np.ndarray, np.ndarray]:
    """Each moment moved by MAPS whole weeks or days, the same in every market, around the span.

    One row per moment, in epoch milliseconds, and the steps of each map."""
    start, step, end = SPAN[group]
    n = (end - start) // step
    steps = np.random.default_rng(SEED).choice(np.arange(1, n), MAPS, replace=False)
    first, size = int(start.timestamp() * 1000), int(step.total_seconds() * 1000)
    at = time.dt.epoch("ms").to_numpy()[:, None] - first
    return first + (at + steps * size) % (n * size), steps


def entries(found: pl.DataFrame, h1: pl.DataFrame, group: str) -> pl.DataFrame:
    """The random entries of each `signal`, one per `map`, with its limits in fractions of price.

    None falls on a bar with a signal of the same figure and side."""
    times = h1["time"].dt.epoch("ms").to_numpy()
    at = displaced(found["time"], group)[0].ravel()
    b = np.searchsorted(times, at)
    real = found.height
    good = b + figures.LIMIT < len(times)
    good[good] = times[b[good]] - at[good] <= HOLE.total_seconds() * 1000
    b = np.where(good, b, 0)
    out = found.select("signal", "figure", "symbol", "direction", "stop", "objective", "cost")
    out = out[np.repeat(np.arange(real), MAPS)].with_columns(
        map=pl.Series(np.tile(np.arange(MAPS), real)),
        time=h1["time"].gather(b).dt.cast_time_unit("ms"),
        until=h1["time"].gather(b + figures.LIMIT * good),
        price=h1["close"].gather(b).cast(pl.Float64),
        good=pl.Series(good),
    )
    side = pl.col("direction") * pl.col("price")
    return (
        out.filter("good")
        .drop("good")
        .join(found, on=["figure", "direction", "time"], how="anti")
        .with_columns(
            stop_at=pl.col("price") - side * pl.col("stop"),
            objective_at=pl.col("price") + side * pl.col("objective"),
        )
    )


def figure_rows(symbol: str, real: bool) -> pl.DataFrame:
    """Every signal, or every random entry in its place, less the mean of its random entries."""
    group = figures.GROUP.get(symbol, "crypto")
    m1 = minutes(symbol)
    f = figures.frames(m1)
    found = figures.usable(figures.detect(f, symbol, TF), f, symbol)
    found = found.filter(pl.col("figure").is_in(FIGURES[group])).with_row_index("signal")
    if found.is_empty():
        return pl.DataFrame()
    drawn = figures.outcome(m1, member(entries(found, f[TF], group))).drop_nulls("r")
    mean = drawn.group_by("signal").agg(base=pl.col("r").mean(), controls=pl.len())
    mean = mean.filter(pl.col("controls") >= MIN_CONTROLS)
    n = pl.col("controls")
    if real:
        out = figures.outcome(m1, found).drop_nulls("r").join(mean, on="signal")
        out = out.with_columns(diff=pl.col("r") - pl.col("base"), map=pl.lit(-1))
        extra = ["direction", "detail", "time", "stop", "objective", "controls"]
    else:  # each entry against the others of its signal
        out = drawn.join(mean, on="signal")
        out = out.with_columns(diff=(pl.col("r") - pl.col("base")) * n / (n - 1))
        extra = []
    return out.select(
        pl.format("{}, {}", "figure", pl.lit(group)).alias("cell"), "symbol", *common(), *extra
    )


def common() -> list[pl.Expr]:
    day = pl.col("time").dt.date()
    return [day.dt.truncate("1mo").alias("month"), pl.col("map").cast(pl.Int32),
            pl.col("diff").cast(pl.Float64), pl.col("r").alias("raw"), "cost"]  # fmt: skip


def contrast(panel: pl.DataFrame, events: pl.DataFrame) -> pl.DataFrame:
    """Each event (`symbol`, `day`, `side`) less the mean of the other sessions of its year."""
    year = pl.col("day").dt.year().alias("year")
    rest = panel.join(events, on=["symbol", "day"], how="anti")
    usual = rest.group_by("symbol", year).agg(usual=pl.col("r").mean())
    return (
        events.join(panel.drop("side"), on=["symbol", "day"])
        .with_columns(year)
        .join(usual, on=["symbol", "year"])
        .with_columns(
            diff=pl.col("side") * (pl.col("r") - pl.col("usual")), r=pl.col("side") * pl.col("r")
        )
    )


def gap_rows(real: bool) -> pl.DataFrame:
    names = cells.GROUPS["indices"]
    panel = pl.concat([cells.openings(m, cells.sessions(m, "indices")) for m in names])
    events = panel.filter(pl.col("side") != 0).select("symbol", "day", "side")
    if real:
        out = [contrast(panel, events).with_columns(map=pl.lit(-1))]
    else:
        at, _ = displaced(events["day"].cast(pl.Datetime("ms", "UTC")), "indices")
        out = [
            contrast(panel, events.with_columns(
                day=pl.Series(at[:, k]).cast(pl.Datetime("ms")).dt.date()
            )).with_columns(map=pl.lit(k))
            for k in range(MAPS)
        ]  # fmt: skip
    out = pl.concat(out).with_columns(time="day", cell=pl.lit("opening_gap, indices"))
    return out.sort("map", "symbol", "day").select(
        "cell", "symbol", *common(), *([pl.col("side").alias("direction")] if real else [])
    )


def level_rows(symbol: str, real: bool) -> pl.DataFrame:
    rows = level_map.real_map(symbol) if real else level_map.random_map(symbol, SEED)
    rows = rows.filter(pl.col("type").is_in(["swing", "channel"]), pl.col("d4").is_finite())
    if real:
        rows = rows.with_columns(map=pl.lit(-1))
    raw = pl.col("r4") if real else pl.lit(None, pl.Float64)
    extra = [pl.col("side").alias("direction"), "gap", "bounce", "bounce_control"] if real else []
    return rows.with_columns(time="month", diff="d4", r=raw).select(
        pl.format("level {}, {}", "type", "sample").alias("cell"), "symbol", *common(), *extra
    )


def everywhere(real: bool) -> pl.DataFrame:
    months = pl.read_parquet(UNIVERSE).filter(pl.col("month") < cells.CRYPTO_END)
    coins = months["symbol"].unique().sort()
    with ProcessPoolExecutor(4, mp_context=get_context("spawn")) as pool:
        jobs = [pool.submit(figure_rows, s, real) for s in [*cells.GROUPS["currencies"], *coins]]
        others = [m for g in ("indices", "metals") for m in cells.GROUPS[g]]
        jobs += [pool.submit(level_rows, s, real) for s in others] + [pool.submit(gap_rows, real)]
        parts = [p for j in jobs if (p := j.result()).width]
    return pl.concat(parts, how="diagonal_relaxed").filter(pl.col("cell").is_in(CELLS))


def periods(d: pl.DataFrame) -> pl.DataFrame:
    """Adds `period`: the complete year of each event, or its half-year if fewer than six years are
    complete. Null in an incomplete one."""
    month = pl.col("month")
    half = month.dt.year() * 2 + (month.dt.month() > 6)
    for size, period in ((12, month.dt.year()), (6, half)):
        found = d.select(month.unique()).group_by(p=period).len().filter(pl.col("len") == size)
        if size == 6 or found.height >= MIN_YEARS:
            break
    return d.with_columns(period=pl.when(period.is_in(found["p"].implode())).then(period))


def stable(d: pl.DataFrame, effect: float) -> dict:
    """Share of periods and of markets with enough events that have the sign of the effect."""
    out = {}
    few = pl.len().over("symbol") >= MIN_EVENTS
    for name, g, by in (("periods", periods(d).drop_nulls("period"), "period"),
                        ("markets", d.filter(few), "symbol")):  # fmt: skip
        means = g.group_by(by).agg(pl.col("diff").mean())["diff"]
        out[name] = float((means.sign() == np.sign(effect)).mean()) if len(means) else 0.0
    return out | {"stable": min(out.values()) >= SHARE - 1e-9}


def assumed(name: str, cost: float) -> float:
    """The realistic effect of PROTOCOL §16."""
    return 2 * cost if name.startswith(("level", "opening")) else cells.R


def check(name: str, d: pl.DataFrame) -> tuple[dict, np.ndarray]:
    """One cell over the random maps and its p-value in each. The bias of one half of the maps comes
    from the other half. `power` plants the assumed effect: the share of maps in which it would be a
    discovery even at the strictest threshold of the correction."""
    d = d.sort("map", "symbol", "month", "diff")
    bias = dict(d.group_by(pl.col("map") >= MAPS // 2).agg(pl.col("diff").mean()).iter_rows())
    effect, maps = assumed(name, d["cost"].mean()), []
    for (k,), g in d.group_by("map", maintain_order=True):
        est = g["diff"].mean()
        boot = np.abs(block_bootstrap(g["diff"], g["month"], REPS, seed=k) - est)
        est -= bias[k < MAPS // 2]
        p, planted = (((boot >= abs(est + e)).sum() + 1) / (REPS + 1) for e in (0, effect))
        maps.append((est, np.sqrt((boot**2).mean()), p, planted <= Q / len(CELLS)))
    est, se, p, found = np.array(maps).T
    return {"cell": name, "n": d.height / MAPS, "bias": d["diff"].mean(), "sd": est.std(),
            "se": se.mean(), "rejected": (p < 0.05).mean(), "assumed": effect,
            "power": found.mean()}, p  # fmt: skip


def validate(rows: pl.DataFrame) -> dict:
    parts = [rows.filter(pl.col("cell") == c) for c in CELLS]
    with ProcessPoolExecutor(4, mp_context=get_context("spawn")) as pool:
        done = list(pool.map(check, CELLS, parts))
    ps = np.array([p for _, p in done])
    out = {"rejected": float((ps < 0.05).mean()),
           "worst": float(max(c["rejected"] for c, _ in done)),
           "maps": float(np.mean([any(fdr(list(column), Q)) for column in ps.T]))}  # fmt: skip
    passed = max(out["rejected"], out["maps"]) <= MAX_REJECTED and out["worst"] <= MAX_CELL
    return out | {"passed": passed, "cells": [c for c, _ in done]}


def evaluate(rows: pl.DataFrame, bias: dict[str, float]) -> list[dict]:
    """The three answers of every cell, and what is described next to them."""
    out = []
    for name in CELLS:
        d = rows.filter(pl.col("cell") == name).with_columns(pl.col("diff") - bias[name])
        d = d.sort("month", "symbol", "diff")
        t = bootstrap_test(d["diff"], d["month"], "two-sided", REPS)
        raw, cost = bootstrap_test(d["raw"], d["month"], "two-sided", REPS), d["cost"].mean()
        side = 1 if t["effect"] > 0 else -1
        out.append({"cell": name} | t | stable(d, t["effect"]) | {
            "raw": raw["effect"], "raw_low": raw["ci_low"], "raw_high": raw["ci_high"],
            "cost": cost, "pays": min(side * t["effect"], side * raw["effect"]) > cost,
            "described": described(name, d, side),
        })  # fmt: skip
    for row, found in zip(out, fdr([r["p"] for r in out], Q), strict=True):
        row["differs"] = found
        row["all_three"] = found and row["stable"] and row["pays"]
    return out


def described(name: str, d: pl.DataFrame, side: int) -> dict:
    def mean(keep: pl.Expr) -> dict:
        g = d.filter(keep)
        if g.height < MIN_EVENTS:
            return {"n": g.height}
        t = bootstrap_test(g["diff"], g["month"], "two-sided")
        return {k: t[k] for k in ("n", "effect", "ci_low", "ci_high")}

    month = d.group_by("month").agg(s=side * pl.col("diff").sum()).sort("s", "month")["month"]
    out = {"long": mean(pl.col("direction") == 1), "short": mean(pl.col("direction") == -1),
           "without_best_months": mean(~pl.col("month").is_in(month[-3:].implode()))}  # fmt: skip
    if name.startswith("level"):
        out["balanced"] = mean(pl.col("gap").abs() <= NEAR)
    if split := DETAIL.get(name.split(",")[0]):
        out |= {split[0]: mean(split[1]), f"not: {split[0]}": mean(~split[1])}
    by_year = d.group_by(y=pl.col("month").dt.year().cast(pl.String))
    out["years"] = dict(by_year.agg(pl.col("diff").mean()).sort("y").iter_rows())
    by_market = d.group_by("symbol").agg(pl.col("diff").mean(), pl.len())
    out["markets"] = {s: [v, n] for s, v, n in by_market.sort("symbol").iter_rows()}
    return out


def config() -> dict:
    return {"cells": CELLS, "timeframe": TF, "maps": MAPS, "seed": SEED, "q": Q, "reps": REPS,
            "min_controls": MIN_CONTROLS, "share": SHARE, "min_events": MIN_EVENTS,
            "ends": [MAP_END, cells.CRYPTO_END]}  # fmt: skip


def show(rows: list[dict]) -> None:
    with pl.Config(tbl_rows=-1, tbl_cols=-1, tbl_width_chars=220, fmt_str_lengths=40):
        print(pl.DataFrame([{k: v for k, v in r.items() if k != "described"} for r in rows]))


def main() -> None:
    if sys.argv[1:] == ["random"]:
        rows = everywhere(real=False)
        rows.write_parquet(OUT / "price_map_random.parquet")
        out = validate(rows)
        registry.log("validation", "H25.random", config(), out)
        show(out.pop("cells"))
        print(out)
        return
    if sys.argv[1:] != ["H25"]:
        sys.exit(__doc__)
    records = registry.records()
    last = [r["results"] for r in records if r["hypothesis"] == "H25.random"]
    if not last or not last[-1]["passed"]:
        raise SystemExit("the validation on random maps did not pass")
    if any(r["hypothesis"] == "H25" for r in records):
        raise SystemExit("H25 has already run")
    rows = everywhere(real=True)
    rows.write_parquet(OUT / "price_map.parquet")
    out = evaluate(rows, {c["cell"]: c["bias"] for c in last[-1]["cells"]})
    registry.log("map", "H25", config(), {"cells": out})
    show(out)


if __name__ == "__main__":
    main()
