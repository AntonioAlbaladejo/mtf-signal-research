"""Is the volatility paid in advance in options above the one that follows? (PROTOCOL §23, DATA §26)

    uv run python -m src.insurance download   # a dated copy of nine volatility indices of Cboe
    uv run python -m src.insurance build      # closes of the nine shares and funds, 1 min
    uv run python -m src.insurance quality    # coverage, dates and splits, no gains
    uv run python -m src.insurance bias       # both corrections on series with a fair price, 3 min
    uv run python -m src.insurance costs      # cost of a sale, money needed and the worst month
    uv run python -m src.insurance power      # noise, assumed effect and power of each cell

No command prints a mean gain or its sign. Prices after each cut are never opened, and no series
of Cboe may be redistributed.
Output: data/insurance/<YYYY-MM-DD>/, the files as published, and data/insurance/prices.parquet.
"""

import hashlib
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, date, datetime
from multiprocessing import get_context
from pathlib import Path
from typing import NamedTuple

import numpy as np
import polars as pl

from src import factors, indices, spacs, stocks
from src.binance import get
from src.cells import chance
from src.data import DATA
from src.stats import N

ROOT = DATA / "insurance"
FROZEN = ("2026-12-26", "9395e4e78ef0cba07902665ab5f069abd33f755df1548a01e893381d8f0d7029")
SOURCE = "https://cdn.cboe.com/api/global/us_indices/daily_prices/{}_History.csv"
FUNDS_END, STOCKS_END = date(2021, 1, 1), date(2017, 1, 1)  # the first day that is not read

INDEX = {"GLD": "GVZ", "SLV": "VXSLV", "USO": "OVX", "TLT": "VXTLT", "AAPL": "VXAPL",
         "AMZN": "VXAZN", "GOOG": "VXGOG", "GS": "VXGS", "IBM": "VXIBM"}  # fmt: skip
CLASSES = {
    "commodities": ("GLD", "SLV", "USO"),
    "bond": ("TLT",),
    "stocks": ("AAPL", "AMZN", "GOOG", "GS", "IBM"),
}
MARKETS = tuple(INDEX)
# first session at the new price in the files, and new shares for each old one. Those of AAPL still
# hold the old price for the first two sessions after 9 June 2014
SPLITS = {
    "USO": (date(2020, 4, 29), 1 / 8),
    "AAPL": (date(2014, 6, 11), 7.0),
    "GOOG": (date(2014, 4, 3), 2.0),
}

H, YEAR = 21, 252
BLOCKS = (63, 252)
LEVEL, MIN_POWER = 0.05 / 4, 0.8
NORMAL = N.inv_cdf(1 - LEVEL / 2)
MAPS = 2000

# 1 - sqrt(mean realised variance / mean insured variance) in each study (PROTOCOL §23)
PUBLISHED = {"commodities": (0.107, 0.122, 0.051), "bond": (0.161,), "stocks": (0.015,)}
# dollars a share: half the spread of an option, its commission, and half the spread of the share
EFFECTIVE, QUOTED, FEE, HALF_STOCK = 0.0275, 0.0405, 0.0065, 0.005


def end(market: str) -> date:
    return STOCKS_END if market in CLASSES["stocks"] else FUNDS_END


def parse(name: str, raw: bytes) -> pl.DataFrame:
    """date and iv, the close of the index as a fraction."""
    d = pl.read_csv(raw, infer_schema=False)
    return (
        d.select(
            date=pl.col("DATE").str.to_date("%m/%d/%Y"),
            iv=pl.col(d.columns[-1]).cast(pl.Float64, strict=False) / 100,
        )
        .filter(pl.col("iv") > 0)
        .unique("date")
        .sort("date")
    )


def download() -> None:
    out = ROOT / datetime.now(UTC).date().isoformat()
    if out.exists():
        raise FileExistsError(f"{out} exists, and snapshots are never overwritten")
    sources = {i: SOURCE.format(i) for i in INDEX.values()}
    indices.store(out, sources, {i: get(url) for i, url in sources.items()}, parse)
    print(out, hashlib.sha256((out / "manifest.json").read_bytes()).hexdigest())


def implied() -> dict[str, pl.DataFrame]:
    raws = indices.verified(ROOT / FROZEN[0], FROZEN[1])
    return {m: parse(i, raws[i]).filter(pl.col("date") < end(m)) for m, i in INDEX.items()}


def _closes(path: Path) -> pl.DataFrame:
    last = pl.col("symbol").replace_strict({m: end(m) for m in MARKETS}, return_dtype=pl.Date)
    rows = stocks.closes(path).filter(pl.col("symbol").is_in(MARKETS))
    return rows.filter(pl.col("day") < last).select("day", "symbol", "price")


def build() -> None:
    """day of the file, symbol and price. The files of 2021 on are not opened."""
    files = [p for p in sorted((spacs.ROOT / "fails").glob("*.zip"))
             if p.stem < f"{FUNDS_END:%Y%m}"]  # fmt: skip
    with ProcessPoolExecutor(4, mp_context=get_context("spawn")) as pool:
        rows = pl.concat(pool.map(_closes, files))
    rows.unique(["day", "symbol"]).sort("day", "symbol").write_parquet(ROOT / "prices.parquet")


def on_sessions(iv: dict[str, pl.DataFrame], prices: pl.DataFrame, shift: int = 1):
    """Sessions, and by session and market the insured volatility and the log price undone of
    splits. The price in the file of a day is the close of the session before (`shift`)."""
    days = sorted(set().union(*(d["date"] for d in iv.values())))
    at = {d: i for i, d in enumerate(days)}
    v, p = (np.full((len(days), len(MARKETS)), np.nan) for _ in range(2))
    for j, m in enumerate(MARKETS):
        for d, x in iv[m].iter_rows():
            v[at[d], j] = x
        day, new = SPLITS.get(m, (date.max, 1.0))
        rows = prices.filter(pl.col("symbol") == m).select("day", "price")
        for d, x in rows.iter_rows():
            if d in at and 0 <= at[d] - shift < len(days):
                i = at[d] - shift
                p[i, j] = np.log(x * (new if days[i] >= day else 1.0))
    return days, v, p


def ratios(v: np.ndarray, p: np.ndarray) -> np.ndarray:
    """Realised over insured variance, by session of the sale and market.

    The insured one is the close of the index that day, and the realised one that of the H sessions
    after it. The squared change over sessions without a price is spread evenly over them. A sale
    needs a price in the last 5 sessions up to it and in the 5 up to its end, and in half of its
    sessions."""
    out = np.full_like(v, np.nan)
    for j in range(v.shape[1]):
        k = np.flatnonzero(~np.isnan(p[:, j]))
        square = np.zeros(len(p) + 1)
        for a, b in zip(k, k[1:], strict=False):
            square[a + 2 : b + 2] = (p[b, j] - p[a, j]) ** 2 / (b - a)
        total = np.cumsum(square)
        have = np.r_[0, np.cumsum(~np.isnan(p[:, j]))]
        t = np.arange(max(k[0], 4), min(k[-1], len(p) - 1) - H + 1)
        near = (have[t + 1] > have[t - 4]) & (have[t + H + 1] > have[t + H - 4])
        t = t[near & (2 * (have[t + H + 1] - have[t + 1]) >= H)]
        out[t, j] = (total[t + H + 1] - total[t + 1]) * YEAR / H / v[t, j] ** 2
    return out


def load() -> tuple[list[date], np.ndarray]:
    """Sessions and `ratios` of the nine markets, nothing after the cut of each."""
    days, v, p = on_sessions(implied(), pl.read_parquet(ROOT / "prices.parquet"))
    return days, ratios(v, p)


def parts(y: np.ndarray) -> np.ndarray:
    """What both corrections need to add up, along a new last axis: count, root, log, its square
    and the ratio itself."""
    with np.errstate(divide="ignore", invalid="ignore"):
        log = np.log(y)
    return np.nan_to_num(np.stack([~np.isnan(y), np.sqrt(y), log, log**2, y], axis=-1))


def advantages(total: np.ndarray) -> dict[str, np.ndarray]:
    """Insured less realised volatility, over the insured one, by market, from sums of `parts`.

    The plain mean of 1 - sqrt(ratio) is positive with a fair price, because a root is concave.
    `lognormal` undoes it as if the ratio were lognormal; `exact` takes the root after the mean."""
    n = np.moveaxis(total / total[..., :1], -1, 0)
    return {
        "plain": 1 - n[1],
        "lognormal": 1 - n[1] * np.exp((n[3] - n[2] ** 2) / 8),
        "exact": 1 - np.sqrt(n[4]),
    }


def cells(by_market: np.ndarray) -> dict[str, np.ndarray]:
    """Mean over the markets of each class, and `all`, the mean of the three classes."""
    out = {c: by_market[..., [MARKETS.index(m) for m in ms]].mean(axis=-1)
           for c, ms in CLASSES.items()}  # fmt: skip
    return out | {"all": sum(out.values()) / len(out)}


def resampled(y: np.ndarray, block: int, reps: int, rng) -> np.ndarray:
    """Sums of `parts` in samples made of blocks of sessions, the same ones for every market."""
    n = len(y)
    x = parts(y)
    total = np.cumsum(np.concatenate([np.zeros_like(x[:1]), x, x[:block]]), axis=0)
    start = rng.integers(0, n, (reps, round(n / block)))
    out = np.zeros((reps, *x.shape[1:]))
    for s in start.T:
        out += total[s + block] - total[s]
    return out


def errors(y: np.ndarray, reps: int = 4000, seed: int = 0) -> dict[str, dict[str, float]]:
    """Error of each cell under each correction, the larger one of two lengths of block."""
    rng = np.random.default_rng(seed)
    out: dict[str, dict[str, float]] = {}
    for block in BLOCKS:
        with np.errstate(divide="ignore", invalid="ignore"):
            found = advantages(resampled(y, block, reps, rng))
        for kind, by_market in found.items():
            for c, z in cells(by_market).items():
                kept = out.setdefault(kind, {})
                kept[c] = max(kept.get(c, 0.0), float(np.nanstd(z)))
    return out


class World(NamedTuple):
    """Daily variance is exp(h) (1 + k). h returns to its mean, half of it shared by all markets."""

    half_life: float
    spread: float  # standard deviation of h
    jumps: float = 0.0  # a year, in each market
    size: float = 0.0  # standard deviation of a jump, in days of the usual volatility
    shocks: float = 0.0  # a year, in all the markets at once
    shock_size: float = 0.0
    kick: float = 0.0  # what a shock adds to k, which halves every 20 sessions


WORLDS = {
    "steady": World(60, 0.8),
    "slow": World(250, 0.8),
    "wild": World(20, 1.2),
    "jumps": World(60, 0.8, jumps=4, size=4),
    "shocks": World(60, 0.8, shocks=0.2, shock_size=8, kick=10),
}


def fair(world: World, sessions: int, markets: int, rng) -> np.ndarray:
    """`ratios` of made-up markets whose insured variance is exactly the expected one."""
    w, n = world, sessions + H
    f, g = 0.5 ** (1 / w.half_life), 0.5 ** (1 / 20)
    z = rng.normal(size=(n, markets)) + rng.normal(size=(n, 1))
    z *= w.spread / 2**0.5
    h, k = np.empty_like(z), np.zeros((n, 1))
    h[0] = z[0]
    hit = rng.poisson(w.shocks / YEAR, (n, 1))
    for t in range(1, n):
        h[t] = f * h[t - 1] + (1 - f * f) ** 0.5 * z[t]
        k[t] = g * k[t - 1] + w.kick * hit[t]
    count = rng.poisson(w.jumps / YEAR, (n, markets))
    r = np.exp(h / 2) * np.sqrt(1 + k) * rng.normal(size=(n, markets))
    r += w.size * np.sqrt(count) * rng.normal(size=(n, markets))
    r += w.shock_size * np.sqrt(hit) * rng.normal(size=(n, markets))
    extra = (w.jumps * w.size**2 + w.shocks * w.shock_size**2) / YEAR
    expected = np.zeros_like(h)
    for i in range(1, H + 1):
        base = np.exp(f**i * h + w.spread**2 * (1 - f ** (2 * i)) / 2)
        later = g**i * k + w.kick * w.shocks / YEAR * (1 - g**i) / (1 - g)
        expected += base * (1 + later) + extra
    total = np.cumsum(np.concatenate([np.zeros((1, markets)), r**2]), axis=0)
    t = np.arange(sessions)
    return (total[t + H + 1] - total[t + 1]) / expected[t]


def _histories(job: tuple) -> dict:
    """Estimates and their errors in `maps` histories of a world with the coverage `live`."""
    name, live, maps, seed = job
    rng = np.random.default_rng(seed)
    found, spread = {}, []
    for i in range(maps):
        y = np.where(live, fair(WORLDS[name], *live.shape, rng), np.nan)
        spread.append(np.nanstd(np.log(y), axis=0).mean())
        e = errors(y, 300, i)
        for kind, by_market in advantages(parts(y).sum(axis=0)).items():
            for c, z in cells(by_market).items():
                found.setdefault((kind, c), []).append((float(z), e[kind][c]))
    return {"world": name, "spread": float(np.mean(spread)),
            "found": {k: np.array(v) for k, v in found.items()}}  # fmt: skip


def histories(live: np.ndarray, maps: int = MAPS) -> list[dict]:
    """Every world, in five parts each that differ in their seed."""
    jobs = [(w, live, maps // 5, 100 * i + j) for i, w in enumerate(WORLDS) for j in range(5)]
    with ProcessPoolExecutor(5) as pool:
        out = list(pool.map(_histories, jobs))
    return [{"world": w, "spread": np.mean([p["spread"] for p in same]),
             "found": {k: np.concatenate([p["found"][k] for p in same]) for k in same[0]["found"]}}
            for i, w in enumerate(WORLDS) for same in [out[5 * i : 5 * i + 5]]]  # fmt: skip


def threshold(found: dict, c: str) -> float:
    """What the advantage over its error exceeds in a share LEVEL of the histories, on either
    side, and never below the normal one."""
    z, e = found["exact", c].T
    return max(float(np.quantile(np.abs(z / e), 1 - LEVEL)), NORMAL)


def concavity(y: np.ndarray) -> np.ndarray:
    """What the plain mean of each market adds with a fair price. It does not show the advantage:
    multiplying every ratio by the same number leaves it as it is."""
    total = parts(y).sum(axis=0)
    n = total / total[..., :1]
    return 1 - n[..., 1] / np.sqrt(n[..., 4])


def assumed(bias_of_bond: float) -> dict[str, float]:
    out = {c: 2 / 3 * float(np.mean(v)) for c, v in PUBLISHED.items()}
    out["bond"] -= bias_of_bond
    return out | {"all": sum(out.values()) / len(out)}


def bias() -> None:
    _, y = load()
    rows = []
    for w in histories(~np.isnan(y)):
        for c in (*CLASSES, "all"):
            row = {"world": w["world"], "log_spread": w["spread"], "cell": c}
            for kind in ("plain", "lognormal", "exact"):
                z, e = w["found"][kind, c].T
                row |= {f"{kind}_left_%": 100 * z.mean(), f"{kind}_false": (z / e > 1.96).mean()}
            rows.append(row | {"threshold": threshold(w["found"], c)})
    factors.show(rows)
    spread = np.nanstd(np.log(y), axis=0)
    print("in the data, spread of the log ratio and bias of the plain mean, %:")
    print(*(f"{m} {s:.2f} {100 * b:.1f}" for m, s, b in zip(MARKETS, spread, concavity(y),
                                                             strict=True)), sep=" | ")  # fmt: skip


def power() -> None:
    """Without the advantage of any cell, its sign or anything that gives them away."""
    _, y = load()
    live = ~np.isnan(y)
    by_kind, worlds = errors(y), histories(live)
    e = by_kind["exact"]
    effect = assumed(float(concavity(y)[MARKETS.index("TLT")]))
    rows = []
    for c in (*CLASSES, "all"):
        own = [MARKETS.index(m) for m in CLASSES.get(c, MARKETS)]
        years = live[:, own].any(axis=1).sum() / YEAR
        by_world = {w["world"]: threshold(w["found"], c) for w in worlds}
        worst = max(by_world.values())
        seen, least = ((t + N.inv_cdf(MIN_POWER)) * e[c] for t in (worst, NORMAL))
        rows.append({
            "cell": c, "sales": int(live[:, own].sum()), "years": years,
            "assumed_%": 100 * effect[c], "error_%": 100 * e[c],
            "error_plain_%": 100 * by_kind["plain"][c], "threshold": worst,
            "power": N.cdf(effect[c] / e[c] - worst), "seen_at_80_%": 100 * seen,
            "power_normal": chance(effect[c], e[c], LEVEL), "seen_normal_%": 100 * least,
            # at least: the threshold of the worst world would also fall with more years
            "years_normal": years * (least / effect[c]) ** 2,
        })  # fmt: skip
        print(c, "threshold by world", {k: round(v, 2) for k, v in by_world.items()})
    factors.show(rows)


def cost(price: float, vol: float, half_spread: float) -> float:
    """Cost of selling a call and a put at the money for a month and hedging them every day, over
    their price. `price` is that of the share."""
    both = 2 * (2 * N.cdf(vol / 12**0.5 / 2) - 1) * price
    # shares traded each day: 2 pdf(0) times the size of a move in units of what is left of it
    left = np.arange(H, 0, -1)
    hedge = 2 * N.pdf(0) * (2 / np.pi) ** 0.5 * (1 / left**0.5).sum() + 1
    return (2 * (half_spread + FEE) + hedge * HALF_STOCK) / both


def costs() -> None:
    """Cost of a sale by market, money needed for one contract of each side at the last prices
    that the map reads, and the largest ratio of realised to insured volatility."""
    days, v, p = on_sessions(implied(), pl.read_parquet(ROOT / "prices.parquet"))
    y = ratios(v, p)
    rows = []
    for j, m in enumerate(MARKETS):
        new = SPLITS.get(m, (None, 1.0))[1]
        after = np.array([m in SPLITS and d >= SPLITS[m][0] for d in days])
        close = np.exp(p[:, j]) / np.where(after, new, 1.0)
        k = np.flatnonzero(~np.isnan(y[:, j]) & ~np.isnan(close))
        effective, quoted = (np.mean([cost(close[i], v[i, j], h) for i in k])
                             for h in (EFFECTIVE, QUOTED))  # fmt: skip
        last = k[-1]
        both = 2 * (2 * N.cdf(v[last, j] / 12**0.5 / 2) - 1) * close[last]
        worst = int(np.nanargmax(y[:, j]))
        rows.append({
            "market": m, "cost_%": 100 * effective, "cost_quoted_%": 100 * quoted,
            "price": close[last], "received": 100 * both,
            "money_asked": 100 * (0.2 * close[last] + both),
            "worst_month": days[worst], "realised_over_insured": y[worst, j] ** 0.5,
        })  # fmt: skip
    factors.show(rows)
    by = {r["market"]: r for r in rows}
    for k in ("cost_%", "cost_quoted_%"):
        one = {c: np.mean([by[m][k] for m in ms]) for c, ms in CLASSES.items()}
        print(k, {c: round(float(x), 1) for c, x in one.items()}, "all",
              round(float(np.mean(list(one.values()))), 1))  # fmt: skip


def quality() -> None:
    """Coverage by market, the date of the prices, and what is left after undoing the splits."""
    iv, prices = implied(), pl.read_parquet(ROOT / "prices.parquet")
    days, v, p = on_sessions(iv, prices)
    y = ratios(v, p)
    rows = []
    for j, m in enumerate(MARKETS):
        k = np.flatnonzero(~np.isnan(p[:, j]))
        big = [f"{days[b]}" for a, b in zip(k, k[1:], strict=False)
               if abs(p[b, j] - p[a, j]) > 0.2]  # fmt: skip
        sales = np.flatnonzero(~np.isnan(y[:, j]))
        rows.append({
            "market": m, "index": INDEX[m], "index_days": iv[m].height,
            "index_from": iv[m]["date"][0], "price_days": len(k), "price_from": days[k[0]],
            "longest_gap": int(np.diff(k).max()), "sales": len(sales),
            "first_sale": days[sales[0]], "last_sale": days[sales[-1]],
            "years": len(sales) / YEAR, "over_20%": " ".join(big),
        })  # fmt: skip
    factors.show(rows)
    print("without undoing them, the price of the split appears in the file of:")
    for m, (day, new) in SPLITS.items():
        d = prices.filter(pl.col("symbol") == m).with_columns(
            ratio=pl.col("price").shift() / pl.col("price")
        )
        d = d.filter((pl.col("ratio") / new).log().abs() < 0.15)
        print(" ", m, "first session at the new price", day, "| file of", *d["day"])
    print("correlation of the size of the change with that of the index, by shift of the date:")
    for shift in (0, 1, 2):
        _, v, p = on_sessions(iv, prices, shift)
        a, b = np.abs(np.diff(p, axis=0)), np.abs(np.diff(np.log(v), axis=0))
        both = [np.isfinite(a[:, j] + b[:, j]) for j in range(len(MARKETS))]
        print(" ", shift, *(f"{np.corrcoef(a[k, j], b[k, j])[0, 1]:.2f}"
                            for j, k in enumerate(both)))  # fmt: skip


COMMANDS = {"download": download, "build": build, "quality": quality, "bias": bias,
            "costs": costs, "power": power}  # fmt: skip

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in COMMANDS:
        sys.exit(__doc__)
    COMMANDS[sys.argv[1]]()
