"""The map of the rules a public commentator teaches (PROTOCOL §38).

    uv run python -m src.taught_map power    # signals, noise and power of each cell, no gains
    uv run python -m src.taught_map random   # H39 validation on 200 random maps, logged, first
    uv run python -m src.taught_map H39      # H39, the map, logged, once

Two families. `entry`: each signal against 200 random entries in the same market and direction, with
the same stop in ATRs, objective, limit and management. `exit`: the same signals under the rule's
exit against holding them, without stop or objective, for as long as the rule holds on average.
"""

import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime, timedelta
from multiprocessing import get_context

import numpy as np
import polars as pl

from src import cells, price_map, registry
from src.events import OUT
from src.level_map import MAP_END
from src.stats import fdr, student_p
from src.taught import Bars, Market, group, simulate
from src.taught_rules import BASE, MANAGED, RULES, Rule, common_entry
from src.universe import UNIVERSE

MAPS, SEED, Q = 200, 380, 0.05
MIN_CONTROLS, MIN_SIGNALS = 20, 20
MAX_CELL, MAX_ALL = 0.12, 0.075  # PROTOCOL §16
LEVEL = 0.05 / 300  # strictest level, for the power: more cells than there can be
MIN_ROUND_TRIPS = 2  # closest stop, in round trips
WEEK = timedelta(weeks=1)
SPAN = price_map.SPAN | {
    "metals": (datetime(2010, 1, 4, tzinfo=UTC), WEEK, MAP_END),
    "stocks": (datetime(1926, 7, 5, tzinfo=UTC), WEEK, datetime(1975, 1, 1, tzinfo=UTC)),
}
YEAR_MS = 365.25 * 86_400_000
FIRST_MONTH = 1926 * 12
FAMILIES = ("entry", "exit")
REPLICAS = ("bitcoin_band", "bnb_trend", "pound_inflation")  # described even without power


def offsets(name: str, days: bool = False) -> tuple[int, int, np.ndarray]:
    """Start and length of the period in ms, and the MAPS shifts, the same for every market."""
    start, step, end = SPAN[name]
    n, size = (end - start) // step, int(step.total_seconds() * 1000)
    rng = np.random.default_rng(SEED)
    moves = rng.choice(np.arange(1, n), MAPS, replace=n - 1 < MAPS) * size
    if days:
        moves += rng.integers(1, 5, MAPS) * 86_400_000
    return int(start.timestamp() * 1000), n * size, moves


def trade(x: Bars, m1: Bars | None, rule: Rule, b, stop, goal, flag, managed: dict | None = None):
    """Result in risks and bars held of a rule, by parts, with what `managed` changes."""
    even = managed["even"] if managed else rule.even
    parts = managed["parts"] if managed else rule.parts
    total, longest = np.zeros(len(b)), np.zeros(len(b), int)
    held = np.zeros(len(b))
    for weight, share, limit in parts:
        end = np.minimum(b + 1 + (limit or rule.limit), x.n - 1)
        if flag is not None and limit is None:
            end = np.minimum(end, np.minimum(flag[b + 1] + 1, x.n - 1))
        r, n, moved = simulate(x, b, stop, goal * share, end, rule.live, even, m1)
        if managed and managed["add"]:  # half a position more at the first risk gained
            r = r + np.where(moved, 0.5 * (r - 1), 0)
        total += weight * r
        held += weight * n
        longest = np.maximum(longest, n)
    return total, held, longest


def alone(b: np.ndarray, busy: np.ndarray) -> np.ndarray:
    """Positions of the signals that come once the trade before is closed."""
    out, free = [], -1
    for j, (at, n) in enumerate(zip(b, busy, strict=True)):
        if at >= free:
            out.append(j)
            free = at + max(n, 1)
    return np.array(out, int)


def turns(x: Bars, b: np.ndarray) -> np.ndarray:
    """fib_time: whether a swing of 2 ATR has its extreme within two bars of each one."""
    p = np.r_[-99, np.sort(x.pivots[0]), x.n + 99]
    k = np.searchsorted(p, b)
    return ((np.minimum(np.abs(p[k] - b), np.abs(p[k - 1] - b))) <= 2).astype(float)


COMPACT = {
    "cell": pl.Enum([f"{k}, {g}" for k in [*RULES, *(f"management: {k}" for k in MANAGED)]
                     for g in ("crypto", "currencies", "indices", "metals", "stocks")]),
    "family": pl.Enum(FAMILIES), "map": pl.Int16, "month": pl.Int16, "n": pl.Int32,
}  # fmt: skip


class Sums:
    """Sum and number of differences by map, month and side of the filter."""

    def __init__(self):
        self.rows = []

    def add(self, name, d, month, keep, k):
        good = np.isfinite(d)
        cols = {"map": k, "month": month, "keep": keep, "s": d}
        f = pl.DataFrame({c: np.broadcast_to(v, d.shape)[good] for c, v in cols.items()})
        by = [pl.lit(name).alias("family"), "map", "month", "keep"]
        self.rows.append(f.group_by(by).agg(pl.col("s").sum(), n=pl.len()))


def one_side(m: Market, rule: Rule, side: int, real: bool, sums: Sums, managed=None):
    x, sig = common_entry(m, side) if managed else rule.fn(m, side)
    price = np.abs(x.c)
    with np.errstate(invalid="ignore", divide="ignore"):
        stop = sig.stop / price
        goal = np.full(x.n, np.inf) if sig.goal is None else sig.goal / price
        ok = m.allowed(x, rule.limit)
        room = np.arange(x.n) + 2 < x.n
        at = sig.at & ok & room & np.isfinite(x.atr()) & (goal > 0)
        at &= stop >= MIN_ROUND_TRIPS * m.cost
    b = np.flatnonzero(at)
    if not b.size:
        return None
    flag = x.next_true(sig.out) if sig.out is not None else None
    m1 = m.bars("1m", side) if m.group != "stocks" else None
    m1 = None if m1 is None or m1.n == x.n else m1
    r, held, longest = trade(x, m1, rule, b, stop[b], goal[b], flag, managed and BASE)
    j = alone(b, longest)
    b, r, held = b[j], r[j], held[j]
    if managed:  # the common exit is what the other is compared with
        plain = r
        ema_flag = None
        if managed["average"]:
            e = x.ema(managed["average"])
            ema_flag = x.next_true((x.c < e) & (np.r_[np.nan, x.c[:-1]] >= np.r_[np.nan, e[:-1]]))
        wide = np.full(len(b), np.inf) if managed["average"] else goal[b]
        r, held, _ = trade(x, m1, rule, b, stop[b], wide, ema_flag, managed)
    # Random moments
    first, length, moves = offsets(m.group, rule.days)
    want = first + (x.time[b][:, None] - first + moves) % length
    late = max(2 * bar_ms(x), 3_600_000) if bar_ms(x) < 86_400_000 else 3 * 86_400_000
    q = np.searchsorted(x.time, want)
    q[q >= x.n - 3] = 0
    atr = x.atr() / price
    good = (
        (q > 0) & (x.time[q] - want <= late) & ok[q] & (atr[q] > 0) & (x.time[b] >= first)[:, None]
    )
    scale = np.where(good, atr[q] / atr[b][:, None], np.nan)
    row, col = np.nonzero(good)
    z = q[row, col]
    s, g = stop[b][row] * scale[row, col], goal[b][row] * scale[row, col]
    rr = np.full(q.shape, np.nan)
    hh = np.full(q.shape, np.nan)
    if managed:
        base_r, _, _ = trade(x, m1, rule, z, s, g, None, BASE)
        far = np.full(len(z), np.inf) if managed["average"] else g
        v, _, _ = trade(x, m1, rule, z, s, far, ema_flag, managed)
        hh[row, col] = base_r
    else:
        v, _, _ = trade(x, m1, rule, z, s, g, flag)
        mean = max(round(held.mean()), 1)
        until = np.minimum(b + 1 + mean, x.n - 1)
        plain = (x.o[until] - x.o[b + 1]) / (stop[b] * np.abs(x.o[b + 1]))
        until = np.minimum(z + 1 + mean, x.n - 1)
        hh[row, col] = (x.o[until] - x.o[z + 1]) / (s * np.abs(x.o[z + 1]))
    rr[row, col] = v
    if rule.fn.__name__ == "fib_time":
        r, plain = turns(x, b), np.zeros(len(b))
        rr[row, col], hh[row, col] = turns(x, z), 0.0
    n = good.sum(1)
    use = n >= MIN_CONTROLS
    if not use.any():
        return None
    b, r, held, plain, n = b[use], r[use], held[use], plain[use], n[use]
    rr, hh, good = rr[use], hh[use], good[use]
    keep = np.ones(len(b), bool) if sig.keep is None else sig.keep[b]
    month = pl.Series(x.time[b]).cast(pl.Datetime("ms")).dt
    month = (month.year().cast(pl.Int32) * 12 + month.month() - 1).to_numpy() - FIRST_MONTH
    base, mg = np.nanmean(rr, 1), np.nanmean(rr - hh, 1)
    up = (n / (n - 1))[:, None]
    k = np.arange(MAPS)
    if not managed:
        sums.add("entry", (rr - base[:, None]) * up, month[:, None], keep[:, None], k)
    sums.add("exit", (rr - hh - mg[:, None]) * up, month[:, None], True, k)
    info = {
        "month": month, "side": np.full(len(b), side), "keep": keep, "held": held,
        "cost": (m.cost + m.carry(side) * held * bar_ms(x) / YEAR_MS) / stop[b],
        "time": x.time[b], "stop": stop[b],
    }  # fmt: skip
    if real:
        info |= {"r": r, "base": base, "plain": plain, "random_exit": mg}
    return pl.DataFrame(info)


def bar_ms(x: Bars) -> int:
    return int(np.median(np.diff(x.time[:200])))


def work(symbol: str, real: bool) -> tuple[pl.DataFrame, pl.DataFrame] | None:
    """Every rule in one symbol: sums over the random maps, and one row per signal."""
    m, name = Market(symbol), group(symbol)
    maps, events = [], []
    jobs = [(k, r, None) for k, r in RULES.items() if symbol in r.where or name in r.where]
    if name != "stocks":
        jobs += [(f"management: {k}", Rule(common_entry), BASE | v) for k, v in MANAGED.items()]
    for key, rule, managed in jobs:
        sums = Sums()
        for side in rule.sides:
            with np.errstate(invalid="ignore", divide="ignore"):
                e = one_side(m, rule, side, real, sums, managed)
            if e is not None:
                events.append(e.with_columns(cell=pl.lit(f"{key}, {name}"), symbol=pl.lit(symbol)))
        m.bars.cache_clear()  # the indicators of one rule on 1m take gigabytes
        if sums.rows:
            by = ["family", "map", "month", "keep"]
            total = pl.concat(sums.rows).group_by(by).agg(pl.col("s", "n").sum())
            maps.append(total.with_columns(cell=pl.lit(f"{key}, {name}")).cast(COMPACT))
    if not maps:  # a coin that was in the universe for too few months to have random entries
        return None
    return pl.concat(maps), pl.concat(events)


def every_symbol() -> list[str]:
    months = pl.read_parquet(UNIVERSE).filter(pl.col("month") < cells.CRYPTO_END)
    others = [s for g in ("currencies", "indices", "metals") for s in cells.GROUPS[g]]
    return [*others, "US", *months["symbol"].unique().sort()]


def everywhere(real: bool, symbols: list[str]) -> tuple[pl.DataFrame, pl.DataFrame]:
    by = ["cell", "family", "map", "month", "keep"]
    # Three workers, since the minutes of a currency take up to 4 GB
    total, events = {}, []  # added up as they come: each symbol has millions of sums
    with ProcessPoolExecutor(3, mp_context=get_context("spawn"), max_tasks_per_child=1) as pool:
        done = pool.map(work, symbols, [real] * len(symbols))
        for symbol, parts in zip(symbols, done, strict=True):
            if parts is None:
                continue
            maps, e = parts
            old = total.get(group(symbol))
            both = maps if old is None else pl.concat([old, maps], how="diagonal")
            total[group(symbol)] = both.group_by(by).agg(pl.col("s", "n").sum())
            events.append(e)
    return pl.concat(total.values(), how="diagonal").sort(by), pl.concat(
        events, how="diagonal_relaxed"
    )


def estimate(g: pl.DataFrame) -> tuple[float, float, int]:
    """Mean difference, or that of what passes the filter less the rest, its error by whole months,
    and the number of months. `g` has `month`, `keep`, `s` and `n`."""
    parts = []
    for keep, sign in ((True, 1), (False, -1)):
        h = g.filter(pl.col("keep") == keep)
        if h.is_empty():
            continue
        total = h["n"].sum()
        mean = h["s"].sum() / total
        parts.append(
            (sign * mean, h.select("month", e=sign * (pl.col("s") - pl.col("n") * mean) / total))
        )
    errors = pl.concat([p[1] for p in parts]).group_by("month").agg(pl.col("e").sum())["e"]
    return sum(p[0] for p in parts), float(np.sqrt((errors**2).sum())), len(errors)


def p_value(est: float, error: float, months: int) -> float:
    return student_p(abs(est) / error, max(months - 1, 1)) if error > 0 else 1.0


def noise(maps: pl.DataFrame) -> dict[tuple[str, str], dict]:
    """For each cell: the random maps, their spread, and the error of each half from the other."""
    by = ["cell", "family", "map"]
    sign = pl.when("keep").then(1).otherwise(-1)
    one = maps.with_columns(
        total=pl.col("n").sum().over(*by, "keep"), sum=pl.col("s").sum().over(*by, "keep")
    )
    one = one.group_by(*by, "month").agg(
        est=(sign * pl.col("s") / pl.col("total")).sum(),
        e=(sign * (pl.col("s") - pl.col("n") * pl.col("sum") / pl.col("total")) / pl.col("total"))
        .sum(),
    )  # fmt: skip
    one = one.group_by(by).agg(
        pl.col("est").sum(), err=pl.col("e").pow(2).sum().sqrt(), months=pl.len()
    ).sort(by)  # fmt: skip
    out = {}
    for (cell, family), d in one.group_by("cell", "family", maintain_order=True):
        est, err, months = (d[c].to_numpy().astype(float) for c in ("est", "err", "months"))
        half = np.arange(len(est)) % 2 == 1
        spread = np.where(half, est[~half].std(), est[half].std())
        p = [
            p_value(a, max(b, s), int(c))
            for a, b, s, c in zip(est, err, spread, months, strict=True)
        ]
        out[cell, family] = {"p": np.array(p), "sd": est.std(), "se": float(np.median(err)),
                             "rejected": float((np.array(p) < 0.05).mean())}  # fmt: skip
    return out


def table(maps: pl.DataFrame, events: pl.DataFrame) -> tuple[pl.DataFrame, dict]:
    found = noise(maps)
    counts = events.group_by("cell").agg(
        signals=pl.len(), passing=pl.col("keep").sum(), months=pl.col("month").n_unique(),
        markets=pl.col("symbol").n_unique(), held=pl.col("held").mean(), cost=pl.col("cost").mean(),
    )  # fmt: skip
    rows = []
    for (cell, family), v in found.items():
        assumed = cells.R
        error = max(v["sd"], v["se"])
        if error < 1e-3:  # the rule only has a time limit: there is no exit to measure
            continue
        power = cells.chance(assumed, error, LEVEL)
        rows.append({"cell": cell, "family": family, "error": error, "power": power,
                     "rejected": v["rejected"]})  # fmt: skip
    rows = pl.DataFrame(rows).join(counts, on="cell").sort("cell", "family")
    rows = rows.with_columns(
        enters=(pl.col("power") >= cells.MIN_POWER) & (pl.col("signals") >= MIN_SIGNALS)
        & (pl.col("rejected") <= MAX_CELL)
    )  # fmt: skip
    return rows, found


def validate(rows: pl.DataFrame, found: dict) -> dict:
    out = {}
    for family in FAMILIES:
        names = rows.filter("enters", pl.col("family") == family)["cell"].to_list()
        ps = np.array([found[c, family]["p"] for c in names])
        out[family] = {"cells": len(names), "rejected": float((ps < 0.05).mean()),
                       "maps": float(np.mean([any(fdr(list(c), Q)) for c in ps.T]))}  # fmt: skip
    passed = all(max(v["rejected"], v["maps"]) <= MAX_ALL for v in out.values())
    return out | {"passed": passed}


def sums_of(e: pl.DataFrame, d: pl.Expr, keep: pl.Expr) -> tuple[float, float, int]:
    return estimate(e.group_by("month", keep=keep).agg(s=d.sum(), n=pl.len()))


def evaluate(events: pl.DataFrame, rows: pl.DataFrame) -> list[dict]:
    """Every cell that entered, both families, and the description of all of them."""
    out = []
    net = pl.col("r") - pl.col("cost")
    for x in rows.iter_rows(named=True):
        replica = x["cell"].split(",")[0] in REPLICAS
        if not x["enters"] and not replica:
            continue
        e = events.filter(pl.col("cell") == x["cell"])
        exits = x["family"] == "exit"
        if exits and x["cell"].startswith("fib_time"):  # it is not a trade, so it has no exit
            continue
        d = pl.col("r") - pl.col("plain" if exits else "base")
        every = pl.lit(True)
        est, error, months = sums_of(e, d, every if exits else pl.col("keep"))
        error = max(error, x["error"])
        t = 1.96 if months > 200 else student_t(months - 1)
        kept = e.filter(pl.col("keep"))
        sign = np.sign(est)
        year = kept.with_columns(d=d, period=(pl.col("month") // 12))
        full = year.group_by("period").agg(pl.col("month").n_unique()).filter(pl.col("month") == 12)
        if full.height < 6:
            year = year.with_columns(period=pl.col("month") // 6)
        periods = (
            year.group_by("period").agg(pl.col("d").mean(), pl.len()).filter(pl.col("len") >= 5)
        )
        markets = year.group_by("symbol").agg(pl.col("d").mean(), pl.len())
        markets = markets.filter(pl.col("len") >= MIN_SIGNALS)
        shares = [
            float((v["d"].sign() == sign).mean()) if len(v) else 0.0 for v in (periods, markets)
        ]
        after, after_error, _ = sums_of(kept, net, every)
        best = year.group_by("month").agg(s=(sign * pl.col("d")).sum()).sort("s")["month"][-3:]
        mean_r = kept["r"].mean()
        size = kept.select((sign * pl.col("r")).mean()).item()
        out.append({
            "cell": x["cell"], "family": x["family"], "enters": x["enters"], "n": len(e),
            "kept": len(kept), "effect": est, "error": error, "low": est - t * error,
            "high": est + t * error, "p": p_value(est, error, months),
            "periods": shares[0], "markets": shares[1], "stable": min(shares) >= 2 / 3 - 1e-9,
            "gross": mean_r, "cost": kept["cost"].mean(), "net": after, "net_error": after_error,
            "pays": bool(min(sign * est, size) > kept["cost"].mean()),
            "wins": kept.select((net > 0).mean()).item(), "base": kept["base"].mean(),
            "plain": kept["plain"].mean(), "random_exit": kept["random_exit"].mean(),
            "held": kept["held"].mean(), "without_best": year.filter(
                ~pl.col("month").is_in(best.implode()))["d"].mean(),
            "by_market": {s: [v, n] for s, v, n in markets.sort("symbol").iter_rows()},
            "by_year": dict(kept.group_by(y=(pl.col("month") // 12 + 1926).cast(pl.String))
                            .agg(d.mean().alias("d")).sort("y").iter_rows()),
        })  # fmt: skip
    for family in FAMILIES:
        mine = [r for r in out if r["family"] == family and r["enters"]]
        for r, yes in zip(mine, fdr([r["p"] for r in mine], Q), strict=True):
            r["differs"] = yes
            r["all_three"] = yes and r["stable"] and r["pays"]
    return out


def holding(symbol: str) -> pl.DataFrame:
    """Return of each month of a long position in one market, over its risk when the month begins
    (one daily ATR), less the charge of holding it. In crypto, only months in the universe."""
    m = Market(symbol)
    x = m.bars("1d")
    month = pl.Series(x.time - 1).cast(pl.Datetime("ms")).dt
    month = (month.year().cast(pl.Int32) * 12 + month.month() - 1).to_numpy() - FIRST_MONTH
    last = np.flatnonzero(np.r_[month[1:] != month[:-1], True])
    a, z = last[:-1], last[1:]
    gain = x.c[z] / x.c[a] - 1 - m.carry(1) * (x.time[z] - x.time[a]) / YEAR_MS
    good = m.allowed(x, 1)[z] if m.group == "crypto" else np.ones(len(z), bool)
    risk = np.where(good, x.atr()[a] / x.c[a], np.nan)
    out = pl.DataFrame({"month": month[z], "symbol": symbol, "h": gain / risk})
    return out.with_columns(pl.col("month").cast(pl.Int32)).filter(pl.col("h").is_finite())


def against_holding(events: pl.DataFrame) -> dict[str, list[float]]:
    """Yearly Sharpe ratio of each rule that only buys, net, by the month in which its trades begin,
    and that of holding its markets at equal risk in the same months."""
    out, kept = {}, {}
    for (cell,), e in events.group_by("cell", maintain_order=True):
        rule = RULES.get(cell.split(",")[0])
        if rule is None or rule.sides != (1,) or cell.startswith("fib_time"):
            continue
        for s in e["symbol"].unique():
            kept[s] = kept[s] if s in kept else holding(s)
        market = pl.concat([kept[s] for s in e["symbol"].unique().sort()])
        both = market.group_by("month").agg(pl.col("h").mean()).join(
            e.group_by("month").agg(s=(pl.col("r") - pl.col("cost")).sum()), on="month", how="left"
        ).with_columns(pl.col("s").fill_null(0.0))  # fmt: skip
        ratio = both.select((pl.col("s", "h").mean() / pl.col("s", "h").std()) * 12**0.5)
        out[cell] = [float(v) for v in ratio.row(0)]
    return out


def student_t(df: int) -> float:
    """Two-sided 5 % point, by bisection on `student_p`."""
    low, high = 1.0, 100.0
    for _ in range(60):
        mid = (low + high) / 2
        low, high = (mid, high) if student_p(mid, max(df, 1)) > 0.05 else (low, mid)
    return high


def config() -> dict:
    rules = {k: [r.where, r.limit, r.sides, r.live, r.even, r.parts] for k, r in RULES.items()}
    return {"rules": rules, "managed": MANAGED, "maps": MAPS, "seed": SEED, "q": Q, "level": LEVEL,
            "span": {k: [str(a), str(z)] for k, (a, _, z) in SPAN.items()}}  # fmt: skip


def show(rows) -> None:
    drop = ("by_market", "by_year")
    if not isinstance(rows, pl.DataFrame):
        rows = pl.DataFrame([{k: v for k, v in r.items() if k not in drop} for r in rows])
    with pl.Config(
        tbl_rows=-1, tbl_cols=-1, tbl_width_chars=250, fmt_str_lengths=44, float_precision=3
    ):
        print(rows)


def main() -> None:
    what = sys.argv[1:]
    if what in (["power"], ["random"]):
        maps, events = everywhere(False, every_symbol())
        rows, found = table(maps, events)
        out = validate(rows, found)
        rows.write_parquet(OUT / f"taught_{what[0]}.parquet")
        if what == ["random"]:
            registry.log("validation", "H39.random", config(), out | {"cells": rows.to_dicts()})
        show(rows)
        print(out)
        return
    if what != ["H39"]:
        sys.exit(__doc__)
    records = registry.records()
    last = [r["results"] for r in records if r["hypothesis"] == "H39.random"]
    if not last or not last[-1]["passed"]:
        raise SystemExit("the validation on random maps did not pass")
    if any(r["hypothesis"] == "H39" for r in records):
        raise SystemExit("H39 has already run")
    _, events = everywhere(True, every_symbol())
    events.write_parquet(OUT / "taught_map.parquet")
    out = evaluate(events, pl.DataFrame(last[-1]["cells"]))
    held = against_holding(events.filter(pl.col("cell").is_in([r["cell"] for r in out])))
    registry.log("map", "H39", config(), {"cells": out, "sharpe_rule_and_holding": held})
    show(out)
    print(held)


if __name__ == "__main__":
    main()
