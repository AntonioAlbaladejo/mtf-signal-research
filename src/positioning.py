"""H18: do forced liquidations, resting depth and crowded accounts anticipate price?

    uv run python -m src.positioning shifted   # validation on displaced signals, logged, first
    uv run python -m src.positioning H18       # the map, logged

Signals are read at the close of each 1h bar. Forward returns come from the candidates of
src/events.py, in ATR, from the first open after that close. A signal is compared with hours of the
same symbol and R0 cell, and of the same previous price move, in which the signal is off: what is
left is what the new data add to the price. Nothing at or after CUT is read.
"""

import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from multiprocessing import get_context

import numpy as np
import polars as pl

from src import costs, registry
from src.data import files, scan
from src.events import OUT, breakdown, same_sign
from src.level_map import holds
from src.liquidity import attach, load
from src.stats import N, bootstrap_test, fdr

CUT = datetime(2025, 4, 1, tzinfo=UTC)  # the year after it is left for the strategies
MONTH = 720  # 1h bars that a signal is compared with
FILLED = 600  # of them with data, at least
MOVE, DROP = 2.0, -0.01  # hourly move in deviations, and change of open interest, of a liquidation
EXTREME = 2.0  # deviations from its own month that make a ratio extreme
SIGNALS = ["flush_long", "flush_short", "depth", "crowd"]
HORIZONS = (4, 24)  # 1h bars
# At 24 bars no signal could show an effect of twice its costs, so 24 is described, not tested
CELLS = [(s, 4) for s in SIGNALS]
# Bins of the previous move, in deviations: the last hour and the last day
HOUR_BINS = [-4, -3, -2.5, -2, -1, 0, 1, 2, 2.5, 3, 4]
DAY_BINS = [-1.5, -0.5, 0.5, 1.5]
MIN_CONTROLS, MIN_EVENTS = 20, 20  # hours per bin; events for an asset to count
YEARS = {"flush_long": [2022, 2023, 2024], "flush_short": [2022, 2023, 2024],
         "depth": [2023, 2024], "crowd": [2022, 2023, 2024]}  # fmt: skip
Q, REPS, SEED = 0.05, 10_000, 180
ROTATIONS, SHIFTS = 1000, 200  # displaced copies of a signal; those of them that are tested
MAX_REJECTED, MAX_CELL = 0.06, 0.12


def zscore(x: pl.Expr) -> pl.Expr:
    return (x - x.rolling_mean(MONTH, min_samples=FILLED)) / x.rolling_std(
        MONTH, min_samples=FILLED
    )


def signals(bars: pl.DataFrame) -> pl.DataFrame:
    """The 1h bars of one symbol, with the open interest, accounts ratio and depth at each close.

    Each signal is the direction it predicts while it is on, 0 in the hours that can serve as its
    controls, and null in the rest. A liquidation is compared only with moves of the same side.
    """
    close, bid, ask = pl.col("close"), pl.col("bid_5_bookDepth"), pl.col("ask_5_bookDepth")
    change = close / close.shift(1) - 1
    sd = change.rolling_std(MONTH, min_samples=FILLED)
    oi = pl.col("open_interest_metrics")
    x = bars.sort("time").with_columns(
        hour=change / sd,
        day=(close / close.shift(24) - 1) / (sd * 24**0.5),
        forced=oi / oi.shift(1) - 1 <= DROP,
        depth=zscore(bid / (bid + ask)),
        crowd=-zscore(pl.col("accounts_ratio_metrics").log()),
    )

    def first(z: str) -> pl.Expr:
        """The sign of z in the first hour beyond EXTREME; the later ones are left out."""
        side = pl.when(pl.col(z).abs() >= EXTREME).then(pl.col(z).sign()).otherwise(0)
        side = pl.when(pl.col(z).is_not_null()).then(side)
        return pl.when((side == 0) | (side != side.shift(1))).then(side).cast(pl.Int8).alias(z)

    forced = pl.col("forced").cast(pl.Int8)
    return x.with_columns(
        first("depth"),
        first("crowd"),
        flush_long=pl.when(pl.col("hour") <= -MOVE).then(forced),
        flush_short=pl.when(pl.col("hour") >= MOVE).then(-forced),
    ).drop("forced")


def one(symbol: str) -> pl.DataFrame:
    bars = scan("bars/1h", [symbol]).select("symbol", "time", "close").collect().sort("time")
    for kind, columns in (
        ("metrics", ["open_interest", "accounts_ratio"]),
        ("bookDepth", ["bid_5", "ask_5"]),
    ):
        if files(kind, [symbol]):
            bars = attach(bars, load(kind, symbol), kind)
        else:
            bars = bars.with_columns(pl.lit(None, pl.Float64).alias(f"{c}_{kind}") for c in columns)
    last = pl.col("time") <= pl.lit(CUT).dt.offset_by("-24h")  # its 24 h return ends by CUT
    cands = pl.scan_parquet(OUT / "candidates_1h.parquet")
    cands = cands.filter(pl.col("symbol") == symbol, last).drop("r12").collect()
    return cands.join(
        signals(bars).select("symbol", "time", "hour", "day", *SIGNALS), on=["symbol", "time"]
    ).with_columns(pl.col("r4", "r24").cast(pl.Float64))


def panel() -> pl.DataFrame:
    """Every tradable hour of the universe before CUT with at least one signal defined."""
    names = sorted({p.parent.name for p in files("metrics")})
    with ProcessPoolExecutor(4, mp_context=get_context("spawn")) as pool:
        out = pl.concat(pool.map(one, names))
    return out.drop_nulls(["hour", "day"]).sort("time", "symbol")


def population(rows: pl.DataFrame, signal: str, h: int) -> pl.DataFrame:
    """The hours in which a signal could be on, with `excess`, the return over the mean of its
    symbol and R0 cell, and `bin`, the previous move."""
    r = pl.col(f"r{h}")
    d = rows.filter(r.is_finite())
    if signal in ("depth", "crowd"):
        d = d.filter(pl.col(signal).is_not_null())
    d = d.with_columns(excess=r - r.mean().over("symbol", "cell"), x=pl.col(signal))
    bins = np.digitize(d["hour"], HOUR_BINS) * 10 + np.digitize(d["day"], DAY_BINS)
    return d.with_columns(bin=pl.Series(bins)).drop_nulls("x")


def contrast(d: pl.DataFrame, x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Per row, direction × (excess − mean excess of the controls in the same bin), null outside the
    events and where the bin has too few controls; and the influence of the row on its mean.

    The bin means are estimates too. Taking them as exact would understate the error.
    """
    excess, bins = d["excess"].to_numpy(), d["bin"].to_numpy()
    off, size = x == 0, bins.max() + 1
    n_off = np.bincount(bins[off], minlength=size)
    base = np.bincount(bins[off], excess[off], size) / np.maximum(n_off, 1)
    on = ~off & (n_off[bins] >= MIN_CONTROLS)
    diff = np.where(on, x * (excess - base[bins]), np.nan)
    weight = np.bincount(bins[on], x[on], size) / np.maximum(n_off, 1)
    influence = np.where(on, diff - np.nanmean(diff), 0.0)
    influence[off] = -(weight[bins] * (excess - base[bins]))[off]
    return diff, influence / on.sum()


def bootstrap(d: pl.DataFrame, x: np.ndarray, reps: int = REPS, seed: int = 0) -> tuple:
    """The mean effect and its interval and p-value, resampling the months of events and controls
    together; and the effect of each event."""
    diff, influence = contrast(d, x)
    effect = np.nanmean(diff)
    sums = np.bincount(d["month"].dt.epoch("d").rank("dense").to_numpy() - 1, influence)
    draws = np.random.default_rng(seed).integers(len(sums), size=(reps, len(sums)))
    boot = sums[draws].sum(axis=1)
    low, high = effect + np.quantile(boot, [0.025, 0.975])
    test = {"n": int(np.isfinite(diff).sum()), "controls": int((x == 0).sum()),
            "blocks": len(sums), "effect": float(effect), "ci_low": float(low),
            "ci_high": float(high), "p_months": share_beyond(boot, effect)}  # fmt: skip
    return test, diff


def share_beyond(null: np.ndarray, effect: float) -> float:
    return float(((np.abs(null) >= abs(effect)).sum() + 1) / (len(null) + 1))


def rotations(d: pl.DataFrame, x: np.ndarray, seed: int) -> tuple[np.ndarray, np.ndarray]:
    """The signal displaced in time: its labels are rotated together by random amounts, so that they
    keep their clustering but fall on hours they say nothing about. Those of a liquidation move
    among moves of the same side. Returns the amounts and the effect at each."""
    n = len(x)
    moves = np.random.default_rng(seed).integers(n // 20, n - n // 20, ROTATIONS)
    return moves, np.array([np.nanmean(contrast(d, np.roll(x, k))[0]) for k in moves])


def trade_costs(events: pl.DataFrame, h: int) -> pl.DataFrame:
    """Fees and slippage at the minutes of both fills, and the funding of the predicted direction,
    as fractions of the position."""
    t = events.select("symbol", "direction", entry_time="time",
                      exit_time=pl.col("time").dt.offset_by(f"{h}h"))  # fmt: skip
    hl, mapping = costs.hourly(), pl.read_parquet(costs.MAPPING)
    binance = scan("fundingRate").select("symbol", "time", "funding_rate").collect()
    fills = [t.select("symbol", time=c) for c in ("entry_time", "exit_time")]
    minute = costs.at_minute(pl.concat(fills), mapping)
    slip = [costs.slippage(f, hl, mapping, minute) for f in fills]
    return events.with_columns(
        cost=2 * costs.TAKER + slip[0] + slip[1],
        funding=costs.funding(t, hl, mapping, binance),
    )


def check(rows: pl.DataFrame, cell: tuple, seed: int) -> tuple[dict, np.ndarray]:
    """A cell on displaced signals only: counts, costs, spread, and the p-value of SHIFTS."""
    signal, h = cell
    d = population(rows, signal, h)
    x = d["x"].to_numpy()
    moves, effects = rotations(d, x, seed)
    tests = [bootstrap(d, np.roll(x, k), 2000, i)[0] for i, k in enumerate(moves[:SHIFTS])]
    months = np.array([t["p_months"] for t in tests])
    p = np.maximum(months, [share_beyond(effects, e) for e in effects[:SHIFTS]])
    on = trade_costs(d.filter(pl.col("x") != 0).with_columns(direction="x"), h)
    return {
        "signal": signal, "h": h, "events": on.height, "days": on["time"].dt.date().n_unique(),
        "assets": on["symbol"].n_unique(), "controls": int((x == 0).sum()),
        "atr_bps": on["atr_pct"].median() * 1e4,
        "cost": on.select((pl.col("cost") / pl.col("atr_pct")).mean()).item(),
        "sd": effects.std(), "se": np.mean([t["ci_high"] - t["ci_low"] for t in tests]) / 3.92,
        "reject_months": float((months < 0.05).mean()), "reject": float((p < 0.05).mean()),
    }, p  # fmt: skip


def shifted(rows: pl.DataFrame, seed: int) -> dict:
    """The test on displaced signals, which must not find anything, and what it could detect."""
    grid = [(s, h) for h in HORIZONS for s in SIGNALS]
    with ProcessPoolExecutor(4, mp_context=get_context("spawn")) as pool:
        parts = list(pool.map(check, [rows] * len(grid), grid, [seed] * len(grid)))
    ps = np.array([p for (_, p), c in zip(parts, grid, strict=True) if c in CELLS])
    cells = [row for row, _ in parts]
    z = N.inv_cdf(1 - Q / len(CELLS) / 2) + N.inv_cdf(0.8)
    for c in cells:  # at the strictest threshold of the correction, 80 % of the time
        c["detectable"] = z * max(c["sd"], c["se"])
    found = float(np.mean([any(fdr(list(c), Q)) for c in ps.T]))
    rejected, worst = float((ps < 0.05).mean()), float((ps < 0.05).mean(axis=1).max())
    passed = max(rejected, found) <= MAX_REJECTED and worst <= MAX_CELL
    return {"rejected": rejected, "worst_cell": worst, "shifts_with_a_discovery": found,
            "passed": passed, "cells": cells}  # fmt: skip


def evaluate(rows: pl.DataFrame) -> list[dict]:
    """The three answers of each cell (PROTOCOL §10), and what is reported next to them. The p-value
    is the larger of two: resampling months, and against the signal displaced in time."""
    out = []
    for signal, h in [(s, h) for h in HORIZONS for s in SIGNALS]:
        d = population(rows, signal, h)
        x = d["x"].to_numpy()
        test, diff = bootstrap(d, x)
        test["p_shifted"] = share_beyond(rotations(d, x, 0)[1], test["effect"])
        test["p"] = max(test["p_months"], test["p_shifted"])
        e = d.with_columns(diff=pl.Series(diff), direction=pl.col("x")).filter(
            pl.col("diff").is_not_nan()
        )
        e = trade_costs(e, h)
        side = 1 if test["effect"] > 0 else -1
        raw, unit = pl.col("direction") * pl.col(f"r{h}"), pl.col("atr_pct")
        # what trading the direction of the effect would earn, net of everything
        net = side * raw - (pl.col("cost") + side * pl.col("funding")) / unit
        by_year = pl.col("month").dt.year()
        enough = e.group_by("symbol").len().filter(pl.col("len") >= MIN_EVENTS)["symbol"]
        counted = e.filter(pl.col("symbol").is_in(enough.implode()))
        share = same_sign(counted, test["effect"], pl.Series(YEARS[signal]))
        values = e.select(
            raw=raw.mean(),
            regime_only=(pl.col("direction") * pl.col("excess")).mean(),
            cost=(pl.col("cost") / unit).mean(),
            net=net.mean(),
            atr_bps=unit.median() * 1e4,
        ).row(0, named=True)
        sides = dict(e.group_by("direction").agg(pl.col("diff").mean()).sort("direction").rows())
        out.append({
            "signal": signal, "h": h, **test, **values, **share, "assets_counted": len(enough),
            "stable": holds(share),
            "pays": abs(test["effect"]) > values["cost"] and values["net"] > 0,
            "by_side": sides,
            "by_year": dict(e.group_by(by_year).agg(pl.col("diff").mean()).sort("month").rows()),
            "by_asset": dict(e.group_by("symbol").agg(pl.col("diff").mean()).sort("symbol").rows()),
            **breakdown(e, lambda g: bootstrap_test(g["diff"], g["month"], "two-sided")),
        })  # fmt: skip
    tested = [r for r in out if (r["signal"], r["h"]) in CELLS]
    for row, found in zip(tested, fdr([r["p"] for r in tested], Q), strict=True):
        row["differs"] = found
        row["all_three"] = found and row["stable"] and row["pays"]
    return out


def config() -> dict:
    return {"cells": CELLS, "cut": CUT, "month": MONTH, "filled": FILLED, "move": MOVE,
            "drop": DROP, "extreme": EXTREME, "hour_bins": HOUR_BINS, "day_bins": DAY_BINS,
            "min_controls": MIN_CONTROLS, "min_events": MIN_EVENTS, "years": YEARS, "q": Q,
            "reps": REPS, "rotations": ROTATIONS}  # fmt: skip


def main() -> None:
    if sys.argv[1] == "shifted":
        seed = int(sys.argv[2]) if len(sys.argv) > 2 else SEED
        results = shifted(panel(), seed)
        if seed == SEED:  # other seeds are rehearsals
            registry.log("validation", "H18.shifted",
                         config() | {"shifts": SHIFTS, "seed": seed}, results)  # fmt: skip
        with pl.Config(tbl_rows=-1, tbl_cols=-1, tbl_width_chars=250):
            print(pl.DataFrame(results.pop("cells")))
        print(results)
        return
    last = [r for r in registry.records() if r["hypothesis"] == "H18.shifted"][-1]["results"]
    if not last["passed"]:
        raise SystemExit("the validation on displaced signals did not pass")
    cells = evaluate(panel())
    registry.log("map", "H18", config(), {"cells": cells})
    with pl.Config(tbl_rows=-1, tbl_cols=-1, tbl_width_chars=250):
        flat = [{k: v for k, v in c.items() if not isinstance(v, dict)} for c in cells]
        print(pl.DataFrame(flat).transpose(include_header=True))


if __name__ == "__main__":
    main()
