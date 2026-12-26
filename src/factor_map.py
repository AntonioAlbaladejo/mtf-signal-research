"""H27: is anything left of seven published effects in stocks? (PROTOCOL §21, DATA §23).

    uv run python -m src.factor_map random    # 4,000 maps of random groups, logged, first, 1 min
    uv run python -m src.factor_map H27       # the map, logged, once

`random` replaces the good group of each signal with one drawn at random, after taking away the
mean of every group, so it holds no effect and tells nothing about the real ones.
No yearly or monthly gain is printed or logged: the licence forbids publishing series.
"""

import sys
from datetime import date

import numpy as np
import polars as pl

from src import factors, registry
from src.cells import chance
from src.factors import BOOK, LEVEL, SEALED, SIGNALS, combine, quarter, wide

MAPS, REPS, MAP_REPS = 2000, 10_000, 2000
LIMITS = {"quarter": 0.058, "year": 0.12}  # share at p < 0.05, by how long a group is held
ASSUMED, ERROR = 15.1e-4, 4.35e-4  # DATA §23
OLD_COST = 11.6e-4  # a month, what trading cost in 1963-2013 (DATA §23)
MONTHLY = ("momentum", "volatility")  # rebuilt every month by the library, the rest every June
SPLIT = date(2009, 1, 1)


def panel() -> tuple[list[date], list[np.ndarray]]:
    """Months of the book and, for each signal, the gain of each of its groups less the mean of
    that group. Missing before the signal counts."""
    raws, out = factors._raws(), []
    market = factors.parse(factors.MARKETS["us"], raws[factors.MARKETS["us"]])
    for x in SIGNALS.values():
        portfolios = factors.parse(x.file, raws[x.file])
        rows = []
        for g in range((portfolios.width - 1) // 5):
            d = factors.difference(portfolios, market, g)
            d = d.filter(pl.col("date").is_between(BOOK, SEALED, closed="left"))
            counts = pl.col("date") >= date(x.counts_from, 1, 1)
            v = d.select(pl.when(counts).then("groups"))["groups"].to_numpy()
            rows.append(v - np.nanmean(v))
        out.append(np.array(rows))
    return d["date"].to_list(), out


def held(dates: list[date], kind: str) -> np.ndarray:
    """Number of the period in which a group is kept: a quarter, or a year from July, when the
    library rebuilds its groups."""
    label = [quarter(d) if kind == "quarter" else d.year - (d.month < 7) for d in dates]
    return np.unique(label, return_inverse=True)[1]


def random_book(groups: list[np.ndarray], w: np.ndarray, period: np.ndarray, rng) -> np.ndarray:
    months = np.arange(len(period))
    drawn = [g[rng.integers(0, len(g), period[-1] + 1)[period], months] for g in groups]
    return combine(np.column_stack(drawn), w)


def validate(dates: list[date], groups: list[np.ndarray], w: np.ndarray) -> dict:
    out = {"passed": True}
    for kind, limit in LIMITS.items():
        rng, period = np.random.default_rng(0), held(dates, kind)
        books = [random_book(groups, w, period, rng) for _ in range(MAPS)]
        tests = pl.DataFrame([factors.test(b, dates, MAP_REPS, k) for k, b in enumerate(books)])
        sd = tests["effect"].std()
        se = (tests["ci_high"] - tests["ci_low"]).mean() / 3.92
        rejected = (tests["p"] < 0.05).mean()
        out[kind] = {
            "rejected": rejected, "limit": limit, "at_level": (tests["p"] < LEVEL).mean(),
            "mean": tests["effect"].mean(), "sd": sd, "se": se,
            "power": chance(ASSUMED, ERROR * max(sd / se, 1), LEVEL),
        }  # fmt: skip
        out["passed"] &= rejected <= limit
    return out


def matrices(sizes: tuple[int, ...] = factors.SIZES) -> tuple[list[date], np.ndarray, np.ndarray]:
    """Months of the book and the gains over the groups and over the market, missing before each
    signal counts."""
    first = {s: date(x.counts_from, 1, 1) for s, x in SIGNALS.items()}
    counts = pl.col("signal").replace_strict(first, return_dtype=pl.Date)
    d = factors.load(sizes=sizes).filter(pl.col("date") >= counts, pl.col("date") >= BOOK)
    dates, x = wide(d, "groups")
    return dates, x, wide(d, "market")[1]


def evaluate(dates, x, m, largest, w, cost) -> dict:
    """The answers of the map and what is described next to them, deciding nothing. `largest` are
    the gains with the largest fifth of size alone."""
    book, names = combine(x, w), list(SIGNALS)
    price = float(combine(np.where(np.isnan(x), np.nan, cost), w).mean())
    when, years = np.array(dates), np.array([d.year for d in dates])
    got = factors.answers(x, m, w, cost, dates, reps=REPS)
    keep = np.sort(np.argsort(book)[:-3])

    def test(values, rows=slice(None)) -> dict:
        return factors.test(values[rows], when[rows].tolist(), REPS)

    def only(kept) -> np.ndarray:
        k = [names.index(s) for s in kept]
        return combine(x[:, k], w[k])

    views = {
        "without the 3 best months": test(book, keep),
        **{f"without {s}": test(only([n for n in names if n != s])) for s in names},
        "before 2009": test(book, when < SPLIT),
        "from 2009": test(book, when >= SPLIT),
        "largest companies alone": test(combine(largest, w)),
        "rebuilt once a year": test(only([s for s in names if s not in MONTHLY])),
        "over the market": test(combine(m, w)),
        **{f"{s} alone": test(x[:, i], ~np.isnan(x[:, i])) for i, s in enumerate(names)},
    }
    return test(book) | {
        "answers": {k: bool(v) for k, v in got.items()}, "all": bool(all(got.values())),
        "cost": price, "pays_old_cost": bool(book.mean() > OLD_COST),
        "positive_years": int(sum(book[years == y].mean() > 0 for y in np.unique(years))),
        "years": len(np.unique(years)), "described": views,
    }  # fmt: skip


def show(out: dict) -> None:
    for k, v in out.items():
        if k == "described":
            for name, t in v.items():
                bp = [f"{1e4 * t[c]:7.1f}" for c in ("effect", "ci_low", "ci_high")]
                print(f"  {name:28}", *bp, f"p {t['p']:.4f}")
        else:
            print(k, v)


def main() -> None:
    w = np.array(list(factors.weights().values()))
    if sys.argv[1:] == ["random"]:
        config = {"maps": MAPS, "reps": MAP_REPS, "limits": LIMITS, "level": LEVEL, "seed": 0}
        out = validate(*panel(), w)
        registry.log("validation", "H27.random", config, out)
        show(out)
        return
    if sys.argv[1:] != ["H27"]:
        sys.exit(__doc__)
    records = registry.records()
    last = [r["results"] for r in records if r["hypothesis"] == "H27.random"]
    if not last or not last[-1]["passed"]:
        raise SystemExit("the validation on random groups did not pass")
    if any(r["hypothesis"] == "H27" for r in records):
        raise SystemExit("H27 has already run")
    cost = np.array(list(factors.costs().values()))
    out = evaluate(*matrices(), matrices((5,))[1], w, cost)
    config = {"cell": "together", "level": LEVEL, "reps": REPS, "seed": 0, "sizes": factors.SIZES,
              "from": BOOK, "until": SEALED, "copy": factors.FROZEN}  # fmt: skip
    registry.log("map", "H27", config, out)
    show(out)


if __name__ == "__main__":
    main()
