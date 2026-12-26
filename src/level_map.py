"""H17: does price react at each type of level differently from its control levels?

    uv run python -m src.level_map random    # validation on random levels, logged
    uv run python -m src.level_map H17       # the map, logged
    uv run python -m src.level_map displaced # the same on displaced levels, logged, after the map

The reaction is the return from the open after the bar of the touch, in ATR(1h), signed so that a
bounce is positive and a break negative, minus the mean of the touch's controls. `random` never
reads what follows a real level: it puts one of the controls of each touch in its place.

Leaving out the controls within a day of a touch removes its own price run from them and not from
others, so random levels show a small negative reaction. Its mean in `random` is subtracted.
"""

import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, date, datetime
from multiprocessing import get_context

import numpy as np
import polars as pl

from src import closes, costs, levels, markets, registry
from src.events import OUT, same_sign
from src.levels import DAY, TYPES
from src.stats import block_bootstrap, bootstrap_test, fdr
from src.universe import UNIVERSE

HORIZONS = (4, 24)  # 1h bars
# Later bars of the new markets are left for the strategies that come out of the map
MAP_END = datetime(2015, 1, 1, tzinfo=UTC)
# The cells that would see an effect of twice their round-trip cost at least 80 % of the time
KEPT = {
    ("crypto", 4): ["day", "round", "swing", "range20", "channel"],
    ("currencies", 4): TYPES,
    ("currencies", 24): ["day", "week", "round", "swing", "range20", "channel"],
}
CELLS = [(group, kind, h) for (group, h), kinds in KEPT.items() for kind in kinds]
# The cells of the map of prices (src.price_map), which are no part of H17
LATER = [(group, kind, 4) for group in ("indices", "metals") for kind in ("swing", "channel")]
Q = 0.05  # false discovery rate over all the cells
REPS, DRAWN = 10_000, 200  # bootstrap resamples; random maps
SEED = 170  # of the registered validation
# At most this share of the random maps may give a false positive at 5 %: pooled, and in any cell
MAX_REJECTED, MAX_CELL = 0.06, 0.12
NEAR = 0.25  # greatest gap in the previous 20-day move for a touch and its controls to be balanced
MIN_TOUCHES = 20  # for an asset to count in the rule on assets
SHARE = 2 / 3
MOVES, SHIFT = 6, (1.0, 5.0)  # displaced maps; how far each level is moved, in ATR(1h)
EFFECTS = (0.0, 0.05, 0.1, 0.15, 0.2, 0.3, 0.4, 0.6, 0.8)  # planted, in ATR(1h)


def sample(symbol: str) -> str:
    if symbol not in markets.RESEARCH:
        return "crypto"
    if symbol in markets.CURRENCIES:
        return "currencies"
    return "indices" if symbol in closes.MARKETS else "metals"


def crypto_costs() -> dict[str, float]:
    """Two taker fees and two median slippages per symbol, as a fraction. A market order in the
    minute after a touch may pay more than the median, so this is a lower bound."""
    mapping = pl.read_parquet(costs.MAPPING)
    known = dict(mapping.select("symbol", "median_impact_bps").iter_rows())
    other = mapping["median_impact_bps"].quantile(0.75, interpolation="linear")
    symbols = pl.read_parquet(UNIVERSE)["symbol"].unique()
    return {s: 2 * (costs.TAKER + known.get(s, other) / 1e4) for s in symbols}


def forward(x: dict, opens: np.ndarray, h: int) -> np.ndarray:
    """Return from the open after each bar to the open h bars later, over the ATR(1h) known before
    the bar. Null when either open is not a trade, or lies beyond the data."""
    n = len(opens)
    out = np.full(n, np.nan)
    unit = x["atr"][: n - h - 2] / x["close"][: n - h - 2]
    out[1 : n - h - 1] = (opens[h + 2 :] / opens[2 : n - h] - 1) / unit
    return out


def crosses(days: np.ndarray, steps: set[date], h: int) -> np.ndarray:
    """Whether an expiry of the contract, whose step in the price is false, lies between the day
    before the entry that follows each bar and the day after its exit h bars later."""
    at = np.array(sorted(steps), dtype="datetime64[D]")
    last = len(days) - 1
    begin = days[np.minimum(np.arange(len(days)) + 1, last)] - np.timedelta64(1, "D")
    end = days[np.minimum(np.arange(len(days)) + h + 1, last)] + np.timedelta64(1, "D")
    return np.searchsorted(at, begin) < np.searchsorted(at, end, "right")


def first_exit(x: dict, t: int, level: float, side: int) -> float:
    """1 if the first hourly close at least 1 ATR(1h) away from the level is on the side price came
    from, 0 if it is beyond the level, nan if there is none from the touch to DAY bars later."""
    away = side * (x["close"][t : t + DAY + 1] - level) / x["atr"][t - 1]
    out = np.flatnonzero(np.abs(away) >= 1)
    return float(away[out[0]] > 0) if out.size else np.nan


def displace(x: dict, found: list[tuple], seed: int) -> list[tuple]:
    """Every level at an arbitrary distance from its place, with the same shape and life."""
    rng = np.random.default_rng(seed)
    shift = rng.uniform(*SHIFT, len(found)) * rng.choice([-1, 1], len(found))
    return [
        (name, kind, born, path + s * x["atr"][max(born - 1, 0)])
        for (name, kind, born, path), s in zip(found, shift, strict=True)
    ]


def prepare(symbol: str, seed: int | None = None) -> tuple:
    """What the maps read of a symbol. With a seed, its levels are displaced, and the touches next
    to a real level of the same type are left out."""
    h1, h4, d1 = levels.load(symbol)
    if symbol in markets.RESEARCH:
        h1, h4, d1 = (b.filter(pl.col("time") < MAP_END) for b in (h1, h4, d1))
    h1 = h1.sort("time")
    x, d = levels.arrays(h1, h4, d1)
    found, real = levels.detect(x, d)
    if seed is not None:
        true = real
        found, real = levels.detect(x, d, displace(x, levels.lines(x, d), seed))
        found = found.filter(pl.Series([
            not (np.abs(true[r["type"]][:, r["bar"]] - r["level"])
                 < levels.APART * x["atr"][r["bar"] - 1]).any()
            for r in found.iter_rows(named=True)
        ], dtype=pl.Boolean))  # fmt: skip
    traded = h1["tradable"].to_numpy() if "tradable" in h1.columns else np.full(len(h1), True)
    opens = np.where(traded, h1["open"].cast(pl.Float64).to_numpy(), np.nan)
    months = h1["time"].dt.truncate("1mo").dt.date()
    returns = [forward(x, opens, h) for h in HORIZONS]
    if sample(symbol) == "indices":
        steps = closes.expiries(symbol, h1["day"].unique().sort().to_list())
        days = h1["time"].dt.date().to_numpy()
        returns = [np.where(crosses(days, steps, h), np.nan, y)
                   for h, y in zip(HORIZONS, returns, strict=True)]  # fmt: skip
    return x, found, real, returns, months


def wanted(symbol: str, found: pl.DataFrame) -> pl.DataFrame:
    """Only the types measured in this sample. Bases are always kept: they are also described."""
    types = {t for s, t, _ in CELLS + LATER if s == sample(symbol)} | {"base"}
    return found.filter(pl.col("type").is_in(sorted(types)))


def random_map(symbol: str, seed: int) -> pl.DataFrame:
    """DRAWN maps of random levels: rows (sample, symbol, type, month, map, d4, d24).

    Each touch becomes one of its own controls, and the remaining ones act as its controls. Every
    control is equally likely: taking the closest to some date would favour the first or the last of
    a run of them, and what follows those is not what follows the average one. All the touches of a
    calendar month, of every symbol, move by the same share of their controls, sorted by date, so
    that they stay clustered in time and across assets.
    """
    x, found, real, returns, months = prepare(symbol)
    found = wanted(symbol, found)
    # one row for each month since 2000, shared by every symbol
    shift = np.random.default_rng(seed).random((12 * 40, DRAWN))
    index = ((months.dt.year() - 2000) * 12 + months.dt.month() - 1).to_numpy()
    rows = []
    for r, bars, _ in levels.pools(x, found, real):
        if len(bars) < 2:
            continue
        t, picks, seen = r["bar"], [], {}
        rank = np.searchsorted(bars, t) / len(bars)
        for p in ((rank + shift[index[t]]) % 1 * len(bars)).astype(int):
            if p not in seen:
                rest = bars[np.abs(bars - bars[p]) >= DAY]
                near = rest[levels.closest(x, rest, bars[p])]
                seen[p] = [r["side"] * mean_gap(y, bars[p], near) for y in returns]
            picks.append((bars[p], *seen[p]))
        rows.append((r["type"], *map(list, zip(*picks, strict=True))))
    names = ["type", "bar", *(f"d{h}" for h in HORIZONS)]
    kinds = [pl.String, pl.List(pl.Int64), *[pl.List(pl.Float64)] * len(HORIZONS)]
    out = pl.DataFrame(rows, schema=dict(zip(names, kinds, strict=True)), orient="row")
    out = out.with_columns(map=pl.lit(list(range(DRAWN)))).explode(pl.exclude("type"))
    cost = CRYPTO_COST.get(symbol) or markets.round_trip(symbol)
    bar = out["bar"].to_numpy()
    return out.select(
        pl.lit(sample(symbol)).alias("sample"), pl.lit(symbol).alias("symbol"), "type",
        pl.Series("month", months)[bar].alias("month"), pl.col("map").cast(pl.Int32),
        *(pl.col(f"d{h}").cast(pl.Float32) for h in HORIZONS),
        cost=pl.Series(cost * x["close"][bar - 1] / x["atr"][bar - 1], dtype=pl.Float32),
    )  # fmt: skip


def mean_gap(y: np.ndarray, t: int, near: np.ndarray) -> float:
    """The return at bar t minus the mean of those at `near`, ignoring the undefined ones."""
    base = y[near][~np.isnan(y[near])]
    return y[t] - base.mean() if base.size else np.nan


def real_map(symbol: str, seed: int | None = None) -> pl.DataFrame:
    """One row per touch with a control: the reaction at each horizon (`d`), its raw return (`r`),
    the bounce within a day and that of its controls, and the cost, all but the bounces in ATR.
    `gap` is what is left of the difference in the previous 20-day move, signed by the side.
    `depth` is how far beyond the level the bar of the touch closes. A seed displaces the levels.
    """
    x, found, real, returns, months = prepare(symbol, seed)
    found = wanted(symbol, found)
    cost = CRYPTO_COST.get(symbol) or markets.round_trip(symbol)
    rows = []
    for r, bars, values in levels.pools(x, found, real):
        if not len(bars):
            continue
        t, side = r["bar"], r["side"]
        keep = levels.closest(x, bars, t)
        near = bars[keep]
        exits = [first_exit(x, b, v, side) for b, v in zip(near, values[keep], strict=True)]
        exits = [e for e in exits if e == e]
        beyond = side * (values[keep] - x["close"][near]) / x["atr"][near - 1]
        by_horizon = list(zip(HORIZONS, returns, strict=True))
        rows.append({
            "sample": sample(symbol), "symbol": symbol, "month": months[t],
            **{c: r[c] for c in ("type", "kind", "side", "touch", "retrace", "pace")},
            "gap": side * (x["move"][t] - x["move"][near].mean()),
            **{f"d{h}": side * mean_gap(y, t, near) for h, y in by_horizon},
            **{f"r{h}": side * y[t] for h, y in by_horizon},
            "depth": side * (r["level"] - x["close"][t]) / x["atr"][t - 1],
            "depth_control": beyond.mean(),
            "bounce": first_exit(x, t, r["level"], side),
            "bounce_control": float(np.mean(exits)) if exits else np.nan,
            "cost": cost * x["close"][t - 1] / x["atr"][t - 1],
        })  # fmt: skip
    return pl.DataFrame(rows, infer_schema_length=None)


CRYPTO_COST = crypto_costs() if costs.MAPPING.exists() else {}


def everywhere(work, *args) -> pl.DataFrame:
    names = {c[0] for c in CELLS}
    symbols = [s for s in [*sorted(CRYPTO_COST), *markets.CURRENCIES] if sample(s) in names]
    with ProcessPoolExecutor(4, mp_context=get_context("spawn")) as pool:
        parts = pool.map(work, symbols, *([a] * len(symbols) for a in args))
        return pl.concat([p for p in parts if p.height], how="vertical_relaxed")


def cell(rows: pl.DataFrame, name: tuple) -> pl.DataFrame:
    """The touches of one cell, with `diff`; undefined reactions drop out."""
    group, kind, h = name
    d = rows.filter(pl.col("sample") == group, pl.col("type") == kind)
    return d.with_columns(diff=pl.col(f"d{h}").cast(pl.Float64)).filter(pl.col("diff").is_finite())


def signs(d: pl.DataFrame, effect: float) -> dict:
    """Share of complete years, and of assets with enough touches, with the sign of the effect."""
    months = d.select(pl.col("month").unique()).group_by(pl.col("month").dt.year()).len()
    enough = d.group_by("symbol").len().filter(pl.col("len") >= MIN_TOUCHES)["symbol"]
    return same_sign(d.filter(pl.col("symbol").is_in(enough.implode())), effect,
                     months.filter(pl.col("len") == 12)["month"])  # fmt: skip


def holds(share: dict) -> bool:
    return all(v is not None and v >= SHARE - 1e-9 for v in share.values())


def check(name: tuple, d: pl.DataFrame) -> tuple[dict, np.ndarray]:
    """One cell over the random maps, and its p-value in each.

    The first half of the maps gives the bias that the second half is corrected by, and the other
    way round. `p<effect>` plants a constant effect in this cell and nothing in the rest: the share
    of maps in which it is a discovery even at the strictest threshold of the correction, q over the
    number of cells. `a<effect>` also asks for the sign to hold by year and by asset. `sd` is the
    spread of the mean across maps and `se` the bootstrap's own.
    """
    d = d.sort("map", "symbol", "month")
    half = d.group_by(second=pl.col("map") >= DRAWN // 2).agg(pl.col("diff").mean())
    bias = dict(half.iter_rows())
    maps, hits, full = [], [], []
    for (k,), g in d.group_by("map", maintain_order=True):
        g = g.with_columns(pl.col("diff") - bias[k < DRAWN // 2])
        est = g["diff"].mean()
        boot = np.abs(block_bootstrap(g["diff"], g["month"], REPS, seed=k) - est)
        p = [((boot >= abs(est + e)).sum() + 1) / (REPS + 1) for e in EFFECTS]
        maps.append((est, np.sqrt((boot**2).mean()), p[0]))
        hits.append([v <= Q / len(CELLS) for v in p])
        full.append([
            hit and holds(signs(g.with_columns(pl.col("diff") + e), est + e))
            for hit, e in zip(hits[-1], EFFECTS, strict=True)
        ])  # fmt: skip
    est, se, p = np.array(maps).T
    row = {
        "sample": name[0], "type": name[1], "h": name[2], "n": d.height // DRAWN,
        "months": d["month"].n_unique(), "bias": d["diff"].mean(), "sd": est.std(),
        "se": se.mean(), "reject": (p < 0.05).mean(), "cost": d["cost"].mean(),
        **{f"p{e}": v for e, v in zip(EFFECTS, np.mean(hits, axis=0), strict=True)},
        **{f"a{e}": v for e, v in zip(EFFECTS, np.mean(full, axis=0), strict=True)},
    }  # fmt: skip
    return row, p


def validate(seed: int) -> dict:
    rows = everywhere(random_map, seed)
    keep = ["symbol", "month", "map", "cost", "diff"]
    with ProcessPoolExecutor(4, mp_context=get_context("spawn")) as pool:
        parts = list(pool.map(check, CELLS, (cell(rows, c).select(keep) for c in CELLS)))
    ps = np.array([p for _, p in parts])
    cells = [row for row, _ in parts]
    rejected = float((ps < 0.05).mean())
    found = float(np.mean([any(fdr(list(column), Q)) for column in ps.T]))
    worst = float(max(c["reject"] for c in cells))
    passed = rejected <= MAX_REJECTED and found <= MAX_REJECTED and worst <= MAX_CELL
    return {"rejected": rejected, "worst_cell": worst, "maps_with_a_discovery": found,
            "passed": passed, "cells": cells}  # fmt: skip


def evaluate(rows: pl.DataFrame, bias: dict) -> list[dict]:
    """The three answers of each cell (PROTOCOL §10), and what is reported next to them."""
    out = []
    for name in CELLS:
        d = cell(rows, name).with_columns(pl.col("diff") - bias[name])
        raw, h = pl.col(f"r{name[2]}"), name[2]
        test = bootstrap_test(d["diff"], d["month"], "two-sided", REPS)
        effect, cost = test["effect"], d["cost"].mean()
        side = 1 if effect > 0 else -1
        near = d.filter(pl.col("gap").abs() <= NEAR)["diff"].mean()
        share = signs(d, effect)
        settled = d.filter(pl.col("bounce").is_finite(), pl.col("bounce_control").is_finite())
        out.append({
            "sample": name[0], "type": name[1], "h": h, **test, **share, "balanced": near,
            "raw": d.select(raw.mean()).item(), "cost": cost,
            "stable": holds(share) and near is not None and side * near >= abs(effect) / 2,
            "pays": abs(effect) > cost and side * d.select(raw.mean()).item() > cost,
            "bounces": settled["bounce"].mean(),
            "bounces_control": settled["bounce_control"].mean(),
            "support": d.filter(pl.col("side") == 1)["diff"].mean(),
            "resistance": d.filter(pl.col("side") == -1)["diff"].mean(),
            "first_touch": d.filter(pl.col("touch") == 1)["diff"].mean(),
            "by_year": dict(d.group_by(pl.col("month").dt.year()).agg(pl.col("diff").mean())
                            .sort("month").iter_rows()),
            "by_asset": dict(d.group_by("symbol").agg(pl.col("diff").mean())
                             .sort("symbol").iter_rows()),
        })  # fmt: skip
    for row, found in zip(out, fdr([r["p"] for r in out], Q), strict=True):
        row["differs"] = found
        row["all_three"] = found and row["stable"] and row["pays"]
    return out


def bases(rows: pl.DataFrame) -> list[dict]:
    """Touches of a base, narrowed step by step to its first retest: a description, no p-value."""
    steps = {
        "all": pl.lit(True),
        "first touch": pl.col("touch") == 1,
        "and back at the broken edge": pl.col("kind") == pl.col("side"),
        "and a retracement of 1/3 to 2/3": pl.col("retrace").is_between(1 / 3, 2 / 3),
        "and slower than the impulse": pl.col("pace") < 1,
    }
    out = []
    for group in ("crypto", "currencies"):
        for h in HORIZONS:
            d = cell(rows, (group, "base", h))
            for step, keep in steps.items():
                d = d.filter(keep)
                if d.height:
                    t = bootstrap_test(d["diff"], d["month"], "two-sided")
                    t = {k: t[k] for k in ("n", "effect", "ci_low", "ci_high")}
                    out.append({"sample": group, "h": h, "step": step} | t)
    return out


def compare(rows: pl.DataFrame, moved: pl.DataFrame) -> list[dict]:
    """Each cell on the real levels against the displaced ones, resampling their months together."""
    out = []
    for name in CELLS:
        a, b = cell(rows, name), cell(moved, name)
        sums = [
            d.group_by("month").agg(pl.col("diff").sum().alias(f"s{i}"), pl.len().alias(f"n{i}"))
            for i, d in enumerate((a, b))
        ]
        s = sums[0].join(sums[1], on="month", how="full", coalesce=True).fill_null(0)
        s = s.sort("month").select("s0", "n0", "s1", "n1").to_numpy()
        draw = np.random.default_rng(0).integers(len(s), size=(REPS, len(s)))
        s0, n0, s1, n1 = s[draw].sum(axis=1).T
        low, high = np.quantile(s0 / n0 - s1 / n1, [0.025, 0.975])
        by_map = b.group_by("map").agg(pl.col("diff").mean())["diff"]
        side = 1 if a["diff"].mean() > 0 else -1
        out.append({
            "sample": name[0], "type": name[1], "h": name[2], "n": b.height,
            "real": a["diff"].mean(), "displaced": b["diff"].mean(),
            "lowest_map": by_map.min(), "highest_map": by_map.max(),
            "excess": a["diff"].mean() - b["diff"].mean(), "ci_low": low, "ci_high": high,
            "differs": bool(low > 0 or high < 0), "cost": a["cost"].mean(),
            "raw_displaced": side * b[f"r{name[2]}"].mean(),
            **{f"{c}{k}": d[c].drop_nans().mean() for k, d in (("", a), ("_displaced", b))
               for c in ("bounce", "bounce_control", "depth", "depth_control")},
        })  # fmt: skip
    return out


def config() -> dict:
    return {"cells": CELLS, "horizons": HORIZONS, "map_end": MAP_END, "reps": REPS, "q": Q,
            "min_touches": MIN_TOUCHES, "share": SHARE, "near": NEAR}  # fmt: skip


def main() -> None:
    if sys.argv[1] == "random":
        seed = int(sys.argv[2]) if len(sys.argv) > 2 else SEED
        results = validate(seed)
        if seed == SEED:  # other seeds are rehearsals
            registry.log("validation", "H17.random_levels",
                         config() | {"maps": DRAWN, "seed": seed}, results)  # fmt: skip
        pl.DataFrame(results.pop("cells")).write_parquet(OUT / "level_map_random.parquet")
        print(results)
        return
    if sys.argv[1] == "displaced":
        parts = [everywhere(real_map, k).with_columns(map=pl.lit(k)) for k in range(MOVES)]
        moved = pl.concat(parts, how="vertical_relaxed")
        moved.write_parquet(OUT / "level_map_displaced.parquet")
        cells = compare(everywhere(real_map), moved)
        settings = config() | {"maps": MOVES, "shift": SHIFT}
        registry.log("diagnostic", "H17.displaced", settings, {"cells": cells})
        with pl.Config(tbl_rows=-1, tbl_cols=-1, tbl_width_chars=300):
            print(pl.DataFrame(cells))
        return
    last = [r for r in registry.records() if r["hypothesis"] == "H17.random_levels"][-1]["results"]
    if not last["passed"]:
        raise SystemExit("the validation on random levels did not pass")
    bias = {(c["sample"], c["type"], c["h"]): c["bias"] for c in last["cells"]}
    rows = everywhere(real_map)
    rows.write_parquet(OUT / "level_map.parquet")
    results = {"cells": evaluate(rows, bias), "bases": bases(rows)}
    registry.log("map", "H17", config(), results)
    with pl.Config(tbl_rows=-1, tbl_cols=-1, tbl_width_chars=250):
        nested = ("by_year", "by_asset")
        print(pl.DataFrame([{k: v for k, v in c.items() if k not in nested}
                            for c in results["cells"]]))  # fmt: skip
        print(pl.DataFrame(results["bases"]))


if __name__ == "__main__":
    main()
