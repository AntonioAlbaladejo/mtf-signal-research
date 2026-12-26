"""H26: the map of shares bought by their own insiders (PROTOCOL §16 and §20, DATA §22).

    uv run python -m src.insider_map random    # 200 maps of random shares, logged, first
    uv run python -m src.insider_map H26       # the map, logged, once

`random` replaces each purchase with a share that no insider bought, on the same session and from
the same groups of both controls. It never computes a gain of the purchases.
"""

import sys
from datetime import date

import numpy as np
import polars as pl

from src import registry
from src.cells import chance
from src.insiders import (
    KEPT,
    MATCH,
    PLACES,
    PUBLISHED,
    SEEN,
    TERMS,
    cell,
    compared,
    entries,
    events,
    panel,
)
from src.price_map import MAX_CELL, MAX_REJECTED, SHARE, periods
from src.stats import block_bootstrap, bootstrap_test, fdr
from src.stocks import load

CELLS, TERM = ("any", "together"), "3m"
BIAS = 0.00058  # what both controls leave in shares that nobody bought (DATA §22)
COST = {"any": 0.0069, "together": 0.0075}  # mean round trip of the purchases (DATA §22)
NOISE = {"any": 0.00200, "together": 0.00233}  # error of the purchases (DATA §22), for the power
ASSUMED = KEPT * PUBLISHED * TERMS[TERM] / 30.4
MAPS, REPS, Q = 200, 10_000, 0.05
SHIFTS = (-364, 182, 364)  # days that the purchases are moved, to see if the moment matters


def stand_ins(rows: pl.DataFrame, opened: pl.DataFrame) -> pl.DataFrame:
    """The gains `pool` of the shares that could replace each purchase: same session and groups. If
    no share is left, the last groups are dropped one at a time, never the first control."""
    keys = [*MATCH, "cover_bin", "since_bin"]
    found = pl.concat([cell(rows, opened, name, TERM) for name in CELLS])
    found = found.select("cik", "month", *keys).unique(maintain_order=True)
    free = rows.filter(~pl.col("bought")).drop_nulls(f"{TERM}_d")
    for n in range(len(keys), len(MATCH) - 1, -1):
        pool = free.group_by(keys[:n]).agg(pl.col(f"{TERM}_d").sort_by("cik").alias(f"pool{n}"))
        found = found.join(pool, on=keys[:n], how="left")
    pools = [f"pool{n}" for n in range(len(keys), len(MATCH) - 1, -1)]
    return found.with_columns(pool=pl.coalesce(pools)).drop(pools).sort("session", "cik")


def random_maps(rows: pl.DataFrame, opened: pl.DataFrame) -> dict[str, tuple[pl.Series, list]]:
    """For each cell, the quarter of its events and their gains in every map. A purchase in both
    cells has the same stand-in in both."""
    pools = stand_ins(rows, opened)
    size = pools["pool"].list.len().to_numpy().astype(int)
    print("shares that can replace a purchase, quartiles:", np.quantile(size, [0.25, 0.5, 0.75]))
    start, flat = np.r_[0, np.cumsum(size)[:-1]], pools["pool"].explode().to_numpy()
    rng, out = np.random.default_rng(0), {}
    draws = [flat[start + rng.integers(0, size)] for _ in range(MAPS)]
    pools = pools.with_row_index("i").select("i", "cik", "session")
    for name in CELLS:
        d = (
            cell(rows, opened, name, TERM)
            .select("cik", "session")
            .join(pools, on=["cik", "session"])
        )
        d = d.sort("i")
        out[name] = (d["session"].dt.truncate("1q"), [x[d["i"].to_numpy()] for x in draws])
    return out


def validate(maps: dict) -> dict:
    """False alarms, and whether the error by quarters is the one seen from map to map. `power`
    corrects the error of the purchases by that ratio; `planted` adds the effect to the maps."""
    cells, ps = [], []
    for name, (quarters, draws) in maps.items():
        est, se, p, found = [], [], [], []
        for k, x in enumerate(draws):
            mean = x.mean()
            boot = np.abs(block_bootstrap(x, quarters, REPS, seed=k) - mean)
            tail = [((boot >= abs(mean - BIAS + e)).sum() + 1) / (REPS + 1) for e in (0, ASSUMED)]
            est.append(mean)
            se.append(np.sqrt((boot**2).mean()))
            p.append(tail[0])
            found.append(tail[1] <= Q / PLACES)
        ratio = float(np.std(est) / np.mean(se))
        ps.append(p)
        error = NOISE[name] * max(ratio, 1)
        cells.append({"cell": name, "n": len(quarters), "mean": float(np.mean(est)),
                      "sd": float(np.std(est)), "se": float(np.mean(se)),
                      "rejected": float(np.mean(np.array(p) < 0.05)),
                      "planted": float(np.mean(found)),
                      "power": chance(ASSUMED, error, Q / PLACES)})  # fmt: skip
    ps = np.array(ps)
    out = {"rejected": float((ps < 0.05).mean()), "worst": max(c["rejected"] for c in cells),
           "maps": float(np.mean([any(fdr(list(column), Q)) for column in ps.T]))}  # fmt: skip
    passed = max(out["rejected"], out["maps"]) <= MAX_REJECTED and out["worst"] <= MAX_CELL
    return out | {"passed": passed, "cells": cells}


def test(d: pl.DataFrame) -> dict:
    d = d.sort("session", "cik")
    return bootstrap_test(d["d"] - BIAS, d["session"].dt.truncate("1q"), "two-sided", REPS)


def ruined(rows: pl.DataFrame, prices: pl.DataFrame) -> pl.DataFrame:
    """The same shares, with a loss of everything if they have no price at the end of the term and
    the last one before it was under a dollar."""
    last = prices.select("cik", then="session", final="price").sort("then")
    rows = rows.with_columns(k=pl.col("session") + pl.duration(days=TERMS[TERM])).sort("k")
    rows = rows.join_asof(last, left_on="k", right_on="then", by="cik", check_sortedness=False)
    gone = (pl.col(f"{TERM}_end") != "priced") & (pl.col("final") < 1)
    gain = pl.when(gone).then(-1.0).otherwise(pl.col(TERM))
    return compared(rows.with_columns(gain.alias(TERM)).drop("k", "then", "final"))


def moved(rows: pl.DataFrame, bought: pl.DataFrame, prices: pl.DataFrame, days: int):
    """The entries of the same signals had their forms arrived `days` later."""
    late = events(bought).with_columns(pl.col("filed") + pl.duration(days=days))
    return entries(late.filter(pl.col("filed") >= date(2009, 10, 1)), prices)


def evaluate(bought: pl.DataFrame, opened: pl.DataFrame, rows: pl.DataFrame) -> list[dict]:
    """The three answers of each cell, and what is described next to them."""
    prices, out = load(), []
    lost = ruined(rows, prices)
    shifted = {days: moved(rows, bought, prices, days) for days in SHIFTS}
    for name in CELLS:
        d = cell(rows, opened, name, TERM)
        t = test(d)
        side = 1 if t["effect"] > 0 else -1
        years = periods(d).drop_nulls("period").group_by("period").agg(pl.col("d").mean() - BIAS)
        same = float((years["d"].sign() == side).mean())
        raw = d[TERM].mean()
        best = d.group_by("month").agg(s=side * (pl.col("d") - BIAS).sum()).sort("s", "month")
        best = best["month"][-3:].implode()
        year = pl.col("session").dt.year()
        views = {
            "without the 3 best months": d.filter(~pl.col("month").is_in(best)),
            "without 2009 and 2010": d.filter(year > 2010),
            "over 5 dollars": d.filter(pl.col("price") > 5),
            "with a price at the end": d.filter(pl.col(f"{TERM}_end") == "priced"),
            "all lost under a dollar": cell(lost, opened, name, TERM),
            "size unknown": d.filter(pl.col("cap").is_null()),
            "under 500 million": d.filter(pl.col("cap") < 5e8),
            "500 million or more": d.filter(pl.col("cap") >= 5e8),
            **{f"moved {k} days": cell(rows, x, name, TERM) for k, x in shifted.items()},
        }  # fmt: skip
        by_year = d.group_by(y=year.cast(pl.String)).agg(pl.col("d").mean() - BIAS, n=pl.len())
        out.append({"cell": name} | t | {
            "years_same": same, "stable": same >= SHARE - 1e-9, "raw": raw, "cost": COST[name],
            "pays": min(side * t["effect"], side * raw) > COST[name],
            "described": {k: test(v) for k, v in views.items()},
            "years": {y: [v, n] for y, v, n in by_year.sort("y").iter_rows()},
        })  # fmt: skip
    for row, found in zip(out, fdr([r["p"] for r in out], Q), strict=True):
        row["differs"] = found
        row["all_three"] = found and row["stable"] and row["pays"]
    return out


def config() -> dict:
    return {"cells": CELLS, "term": TERM, "bias": BIAS, "cost": COST, "assumed": ASSUMED,
            "maps": MAPS, "reps": REPS, "q": Q, "shifts": SHIFTS, "controls": [MATCH, SEEN],
            "seed": 0}  # fmt: skip


def show(rows: list[dict]) -> None:
    with pl.Config(tbl_rows=-1, tbl_cols=-1, tbl_width_chars=220, float_precision=5,
                   fmt_str_lengths=40):  # fmt: skip
        print(pl.DataFrame([{k: v for k, v in r.items() if not isinstance(v, dict)} for r in rows]))
        for r in rows:
            for k, v in r.get("described", {}).items():
                print(r["cell"], k, {x: round(y, 5) for x, y in v.items()})
            print(r.get("years", ""))


def main() -> None:
    if sys.argv[1:] == ["random"]:
        _, opened, rows = panel()
        out = validate(random_maps(rows, opened))
        registry.log("validation", "H26.random", config(), out)
        show(out.pop("cells"))
        print(out)
        return
    if sys.argv[1:] != ["H26"]:
        sys.exit(__doc__)
    records = registry.records()
    last = [r["results"] for r in records if r["hypothesis"] == "H26.random"]
    if not last or not last[-1]["passed"]:
        raise SystemExit("the validation on random shares did not pass")
    if any(r["hypothesis"] == "H26" for r in records):
        raise SystemExit("H26 has already run")
    out = evaluate(*panel())
    registry.log("map", "H26", config(), {"cells": out})
    show(out)


if __name__ == "__main__":
    main()
