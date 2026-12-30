"""Costs and power of the confirmed break in crypto (PROTOCOL §44). It never gives its gain.

    uv run python -m src.breaks build    # signals since 2023, when each trade closes, and its costs
    uv run python -m src.breaks costs    # those costs next to random moments of the same coins
    uv run python -m src.breaks power    # chance of meeting every criterion with an assumed effect

The exits of the real signals are needed for their length and their costs. Their prices, gains and
reasons are dropped inside `signals` and `charged`, and nothing else in this module sees them.
"""

import math
import sys
from datetime import UTC, datetime
from multiprocessing import get_context

import numpy as np
import polars as pl

from src import costs
from src.backtest import simulate, size
from src.data import HOLDOUT_START, scan
from src.events import OUT
from src.reversal import BARS
from src.stats import bootstrap_t, expected_max, max_drawdown, psr_z, variance_ratio
from src.taught import Market
from src.taught_map import MIN_ROUND_TRIPS, alone, trade
from src.taught_rules import RULES
from src.universe import UNIVERSE

START, MEASURED = datetime(2023, 1, 1, tzinfo=UTC), datetime(2023, 5, 20, tzinfo=UTC)
RULE = RULES["confirmed_break"]
PATH, POOL = OUT / "breaks.parquet", OUT / "breaks_pool.parquet"
RISK, MAX_LEVERAGE = 0.005, 3.0  # as in H14
TRIAL = 10  # the number that the strategy would have
WHOLE = 0.070  # what H39 measured over chance, in R
DECIDES, BAR = WHOLE * 2 / 3, 0.5
RANDOM, OFFSETS, HISTORIES, SEED = 5, 50, 2000, 440
HOUR, DAY = 3_600_000, 86_400_000
FORBIDDEN = ["entry", "exit", "reason", "gross", "net"]


def market(symbol: str) -> Market:
    """Every minute of a coin before the reserved months, so that its indicators have history."""
    m1 = (
        scan("klines/1m", [symbol])
        .filter(pl.col("volume") > 0)
        .with_columns(time=pl.col("open_time").dt.offset_by("1m"))
        .select("symbol", "open_time", "time", *BARS, "volume")
        .sort("open_time")
        .collect()
    )
    return Market(symbol, m1)


def moment(ms: np.ndarray) -> pl.Series:
    return pl.Series(ms).cast(pl.Datetime("ms")).dt.replace_time_zone("UTC")


def signals(m: Market, seed: int = 0) -> pl.DataFrame | None:
    """The trades of the rule (`k` = 0) and, for each, RANDOM moments of its coin and month under
    the same rule. When they are decided, their side and their stop: no result."""
    out, rng = [], np.random.default_rng([SEED, seed])
    for side in RULE.sides:
        with np.errstate(invalid="ignore", divide="ignore"):
            x, sig = RULE.fn(m, side)
            stop, goal = sig.stop / np.abs(x.c), sig.goal / np.abs(x.c)
            ok = m.allowed(x, RULE.limit) & (x.time >= START.timestamp() * 1000)
            ok &= (stop >= MIN_ROUND_TRIPS * m.cost) & (np.arange(x.n) + 2 < x.n)
        b = np.flatnonzero(sig.at & ok)
        if not b.size:
            continue
        _, _, busy = trade(x, m.bars("1m", side), RULE, b, stop[b], goal[b], None)
        b = b[alone(b, busy)]
        month = moment(x.time).dt.truncate("1mo").dt.epoch("ms").to_numpy()
        free = {v: np.flatnonzero(ok & (month == v)) for v in np.unique(month[b])}
        drawn = np.array([rng.choice(free[v], RANDOM) for v in month[b]])
        at = np.c_[b, drawn].ravel()
        out.append(pl.DataFrame({
            "id": np.repeat(b, RANDOM + 1), "k": np.tile(np.arange(RANDOM + 1), len(b)),
            "time": moment(x.time[at]), "direction": side, "stop": stop[at], "target": goal[at],
        }))  # fmt: skip
    if not out:
        return None
    return pl.concat(out).with_columns(symbol=pl.lit(m.symbol), hold=pl.lit(RULE.limit * 60))


def find(job: tuple[int, str]) -> pl.DataFrame | None:
    return signals(market(job[1]), job[0])


def charged(entries: pl.DataFrame) -> pl.DataFrame:
    """When each trade closes and what it costs, as fractions of the price. `slip_in` and `slip_out`
    are those read in the minute of each order, null if the archive lacks it."""
    done = simulate(entries).drop(FORBIDDEN)
    mapping = pl.read_parquet(costs.MAPPING)
    fills = [done.select("symbol", time=c) for c in ("entry_time", "exit_time")]
    minute = costs.at_minute(pl.concat(fills), mapping).unique(["coin", "time"])
    done = done.join(mapping.select("symbol", "coin", "median_impact_bps"), on="symbol", how="left")
    for name, c in (("slip_in", "entry_time"), ("slip_out", "exit_time")):
        read = minute.select(
            "coin", pl.col("time").alias(c), (pl.col("impact_bps") / 1e4).alias(name)
        )
        done = done.join(read, on=["coin", c], how="left")
    return done.with_columns(
        measured=pl.col("slip_in").is_not_null() & pl.col("slip_out").is_not_null(),
        hours=(pl.col("exit_time") - pl.col("entry_time")).dt.total_minutes() / 60,
    )


def spawn(work, jobs: list) -> list:
    # Three workers, renewed after each job: the minutes of the oldest coins take over a gigabyte.
    # ProcessPoolExecutor stalled here when it had to renew them.
    with get_context("spawn").Pool(3, maxtasksperchild=1) as pool:
        return [v for v in pool.map(work, jobs, chunksize=1) if v is not None]


def moved(real: pl.DataFrame, universe: pl.DataFrame) -> pl.DataFrame:
    """The calendar of all the signals moved together by OFFSETS whole days, around the period.
    Each goes to the coin with the same rank by volume in the new month."""
    rank = universe.select("month", "symbol", "rank")
    first, length = int(START.timestamp() * 1000), (HOLDOUT_START - START).days
    days = np.round(np.linspace(0, length, OFFSETS + 2)[1:-1]).astype(int)
    base = real.with_columns(month=pl.col("time").dt.truncate("1mo")).join(
        rank, on=["month", "symbol"]
    )
    out = []
    for j, d in enumerate(days):
        new = first + (base["time"].dt.epoch("ms") - first + int(d) * DAY) % (length * DAY)
        out.append(base.select("signal", "rank", "direction", "cost_r", offset=pl.lit(j),
                               time=moment(new.to_numpy())))  # fmt: skip
    return (
        pl.concat(out).with_columns(month=pl.col("time").dt.truncate("1mo"))
        .join(rank, on=["month", "rank"])
    )  # fmt: skip


def outcome(moves: pl.DataFrame) -> pl.DataFrame | None:
    """Gross result, in R, of the moved signals of one coin. These are random moments."""
    m, out = market(moves["symbol"][0]), []
    for side in RULE.sides:
        g, x = moves.filter(pl.col("direction") == side), m.bars("1h", side)
        want = g["time"].dt.epoch("ms").to_numpy()
        b = np.minimum(np.searchsorted(x.time, want), x.n - 1)
        with np.errstate(invalid="ignore", divide="ignore"):
            stop = 2 * x.atr()[b] / np.abs(x.c[b])
        good = (x.time[b] == want) & (stop > 0) & (b + 1 + RULE.limit < x.n)
        g, b, stop = g.filter(pl.Series(good)), b[good], stop[good]
        if not b.size:
            continue
        r, held, _ = trade(x, m.bars("1m", side), RULE, b, stop, 1.5 * stop, None)
        out.append(g.with_columns(
            r=pl.Series(r), stop=pl.Series(stop), entry_time=moment(x.start[b + 1]),
            exit_time=moment(x.start[b + 1] + held * HOUR),
        ))  # fmt: skip
    return pl.concat(out) if out else None


def in_risks(d: pl.DataFrame) -> pl.DataFrame:
    """Total cost in R: what was read in the minute, or PROTOCOL §6 raised by how much what was read
    exceeds the median of the coin."""
    read = d.filter("measured")
    ratio = (read["slip_in"] + read["slip_out"]).sum() / (2e-4 * read["median_impact_bps"]).sum()
    slip = pl.when("measured").then(pl.col("slippage")).otherwise(pl.col("slippage") * ratio)
    return d.with_columns(cost_r=(pl.col("fees") + slip + pl.col("funding")) / pl.col("stop"),
                          ratio=pl.lit(ratio))  # fmt: skip


def build() -> None:
    universe = pl.read_parquet(UNIVERSE).filter(
        pl.col("month") >= START, pl.col("month") < HOLDOUT_START
    )
    symbols = universe["symbol"].unique().sort().to_list()
    found = spawn(find, list(enumerate(symbols)))
    done = pl.concat(spawn(charged, [pl.concat(found[i::6]) for i in range(6)]))
    done.write_parquet(PATH)
    real = in_risks(done.filter(pl.col("k") == 0)).with_row_index("signal")
    moves = moved(real, universe)
    pool = pl.concat(spawn(outcome, moves.partition_by("symbol")))
    pool.write_parquet(POOL)
    print({"signals": real.height, "moved": moves.height, "lost": 1 - pool.height / moves.height})


def table(d: pl.DataFrame) -> dict:
    slip, bp = pl.col("slip_in") + pl.col("slip_out"), 1e4
    total = pl.col("fees") + slip + pl.col("funding")
    return d.select(
        trades=pl.len(), hours=pl.col("hours").mean(), median_hours=pl.col("hours").median(),
        stop_pct=100 * pl.col("stop").median(), fee_bp=bp * pl.col("fees").mean(),
        slip_in_bp=bp * pl.col("slip_in").mean(), slip_out_bp=bp * pl.col("slip_out").mean(),
        slip_median_bp=bp * slip.median(), slip_p90_bp=bp * slip.quantile(0.9),
        funding_bp=bp * pl.col("funding").mean(), total_bp=bp * total.mean(),
        fee_r=(pl.col("fees") / pl.col("stop")).mean(), slip_r=(slip / pl.col("stop")).mean(),
        funding_r=(pl.col("funding") / pl.col("stop")).mean(),
        total_r=(total / pl.col("stop")).mean(),
    ).row(0, named=True)  # fmt: skip


def print_costs() -> None:
    d = pl.read_parquet(PATH)
    real, key = d.filter(pl.col("k") == 0), ["symbol", "direction", "id"]
    print(in_risks(real).group_by(year=pl.col("time").dt.year()).agg(
        signals=pl.len(), longs=(pl.col("direction") == 1).sum(), measured=pl.col("measured").sum(),
        coins=pl.col("symbol").n_unique(), cost_r=pl.col("cost_r").mean(),
        ratio=pl.col("ratio").first()).sort("year"))  # fmt: skip
    read = real.filter("measured", pl.col("time") >= MEASURED)
    other = d.filter("measured", pl.col("k") > 0).join(read, on=key, how="semi")
    group = pl.when(pl.col("symbol").is_in(["BTCUSDT", "ETHUSDT"])).then("symbol")
    rows = []
    for name, by in (
        ("all", pl.lit("all")), ("coin", group.otherwise(pl.lit("rest"))),
        ("year", pl.col("time").dt.year().cast(pl.String)),
        ("side", pl.col("direction").cast(pl.String)),
    ):  # fmt: skip
        for what, part in (("break", read), ("random", other)):
            for (value,), g in part.group_by(by.alias("by"), maintain_order=True):
                rows.append({"cut": name, "value": value, "what": what} | table(g))
    print(pl.DataFrame(rows).sort("cut", "value", "what"))
    slip = pl.col("slip_in") + pl.col("slip_out")
    for name, e in {
        "slippage, bp": 1e4 * slip, "slippage at the entry, bp": 1e4 * pl.col("slip_in"),
        "slippage, R": slip / pl.col("stop"), "funding, R": pl.col("funding") / pl.col("stop"),
        "total, R": (pl.col("fees") + slip + pl.col("funding")) / pl.col("stop"),
    }.items():  # fmt: skip
        both = read.select(*key, "time", v=e).join(
            other.group_by(key).agg(w=e.mean()), on=key
        ).sort("time", "symbol", "direction")  # fmt: skip
        t = bootstrap_t(both["v"] - both["w"], both["time"].dt.strftime("%Y-%m"))
        print(name, {k: round(v, 4) for k, v in t.items()})


def arrays(pool: pl.DataFrame) -> dict:
    """The pool cut by month and offset, with its mean taken out: `noise` by the size of each
    position, `excess` by coin and side. `weight` is the capital at risk after the cap."""
    sized = pl.concat(
        [size(g, MAX_LEVERAGE, RISK) for g in pool.sort("offset", "signal").partition_by("offset")]
    ).with_columns(weight=pl.col("size") * pl.col("stop"))
    r, w = pl.col("r"), pl.col("weight")
    sized = sized.with_columns(
        noise=r - (r * w).sum() / w.sum(), excess=r - r.mean().over("symbol", "direction")
    )
    starts = pl.datetime_range(START, HOLDOUT_START, "1mo", closed="left", eager=True)
    starts = starts.dt.epoch("d").to_numpy()
    m = np.searchsorted(starts, sized["time"].dt.epoch("d").to_numpy(), "right") - 1
    k = sized["offset"].to_numpy()
    a = {c: sized[c].to_numpy() for c in ("weight", "noise", "excess", "cost_r")}
    order = np.lexsort((k, m))
    edges = np.searchsorted((m * OFFSETS + k)[order], np.arange(len(starts) * OFFSETS + 1))
    return a | {
        "late": sized["exit_time"].dt.epoch("d").to_numpy() - starts[m], "starts": starts,
        "coin": sized["symbol"].cast(pl.Categorical).to_physical().to_numpy(),
        "cells": [order[i:j] for i, j in zip(edges[:-1], edges[1:], strict=True)],
        "kept": sized["weight"].sum() / (RISK * sized.height),  # what the cap lets through
    }  # fmt: skip


def judge(net: np.ndarray, labels: np.ndarray, excess, months, coin, seed: int = 0) -> dict:
    """The criteria of PROTOCOL §44 on daily net returns and on the advantage of each trade."""
    z = psr_z(net) / math.sqrt(max(1.0, variance_ratio(net)))
    year = np.array([v[:4] for v in labels])
    n, total = np.bincount(coin), np.bincount(coin, excess)
    p = [bootstrap_t(v, b, "greater", seed=seed, interval=False)["p"]
         for v, b in ((net, labels), (excess, months))]  # fmt: skip
    return {
        "1 deflated sharpe": z > 1.645 + expected_max(TRIAL),
        "2 net": p[0] < 0.05,
        "3 excess": p[1] < 0.05,
        "4 trades, drawdown": len(excess) >= 100
        and max_drawdown(net) <= 2 * net.std(ddof=1) * math.sqrt(365),
        "5 years": sum(net[year == y].mean() > 0 for y in ("2023", "2024", "2025")) >= 2,
        "5 coins": bool((n >= 20).any()) and float((total[n >= 20] > 0).mean()) >= 2 / 3,
    }  # fmt: skip


def chance(job: tuple[float, float], histories: int = HISTORIES, a: dict | None = None) -> dict:
    """Share of made-up histories that meet each criterion, for an effect in R and a factor on the
    costs. The same seeds in every case, so that cases differ only in what they assume."""
    effect, factor = job
    a = a or arrays(pl.read_parquet(POOL))
    starts, rng = a["starts"], np.random.default_rng(SEED)
    days = pl.datetime_range(START, HOLDOUT_START, "1d", closed="left", eager=True)
    labels = days.dt.strftime("%Y-%m").to_numpy()
    net = a["weight"] * (a["noise"] + effect - factor * a["cost_r"])
    met, sharpe = [], []
    for i in range(histories):
        drawn = rng.integers(0, len(a["cells"]), len(starts))  # a month and an offset for each
        parts = [a["cells"][c] for c in drawn]
        j, at = np.concatenate(parts), np.repeat(np.arange(len(starts)), [len(p) for p in parts])
        day = starts[at] - starts[0] + a["late"][j]
        daily = np.bincount(day, net[j], len(days) + 40)[: len(days)]
        met.append(judge(daily, labels, a["excess"][j] + effect, at, a["coin"][j], seed=i))
        sharpe.append(daily.mean() / daily.std(ddof=1) * math.sqrt(365))
    f = pl.DataFrame(met)
    return {
        "effect": round(effect, 4), "costs": factor, "sharpe": float(np.mean(sharpe)),
        "all": f.select(pl.all_horizontal(pl.all()).mean()).item(),
    } | {c: f[c].mean() for c in f.columns}  # fmt: skip


def power() -> None:
    cases = [(0.0, 0.0), (0.0, 1.0), (WHOLE / 2, 1.0), (DECIDES, 1.0), (WHOLE, 1.0)]
    cases += [(e / 100, 1.0) for e in range(8, 21)]
    pool = pl.read_parquet(POOL)
    a = arrays(pool)
    print({"kept_by_cap": a["kept"], "cost_r": float(a["cost_r"].mean()),
           "cost_r_by_size": float(np.average(a["cost_r"], weights=a["weight"]))})  # fmt: skip
    with get_context("spawn").Pool(4) as workers:
        rows = pl.DataFrame(workers.map(chance, cases, chunksize=1))
    print(rows)
    decides = rows.row(3, named=True)["all"]
    print({"decides": decides, "enough": decides >= BAR})


def main() -> None:
    pl.Config.set_tbl_rows(-1).set_tbl_cols(-1).set_tbl_width_chars(250).set_float_precision(3)
    {"build": build, "costs": print_costs, "power": power}[sys.argv[1]]()


if __name__ == "__main__":
    main()
