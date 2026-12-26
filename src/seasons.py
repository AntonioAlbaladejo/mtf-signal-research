"""H28: do groups of stocks rise in the same month every year? (PROTOCOL §22, DATA §25).

    uv run python -m src.seasons download    # a dated copy of the five files
    uv run python -m src.seasons quality     # coverage and companies, no returns
    uv run python -m src.seasons power       # costs, assumed effect and power of each cell, 1 min
    uv run python -m src.seasons random      # validation on shuffled calendars, logged, first
    uv run python -m src.seasons H28         # the map, logged, once, 1 min

Every gain is a difference between portfolios: the level of the market is never printed. `power` and
`random` read the gains of the clean years only with their calendars shuffled. Neither the files nor
any series from them may be redistributed.
Output: data/seasons/<YYYY-MM-DD>/, the files as published plus manifest.json.
"""

import hashlib
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, date, datetime
from typing import NamedTuple

import numpy as np
import polars as pl

from src import factors, indices, registry
from src.binance import get
from src.cells import chance
from src.data import DATA
from src.stats import N, bootstrap_test, fdr

ROOT = DATA / "seasons"
FROZEN = ("2026-12-26", "aae1645c612d82e26d78fd299823404be887a970a9c29b0755372d54ef3fbc2c")
SEALED = 2024  # the first year that no function returns
FIRST = 1926
CLEAN = np.r_[1938:1963, 2012:2024]  # the years that the study did not measure
SPLIT = 1963

TENTHS = ("Lo 10", *(f"{k}-Dec" for k in range(2, 10)), "Hi 10")
FILES = {
    "industry": "17_Industry_Portfolios",
    "size": "Portfolios_Formed_on_ME",
    "value": "Portfolios_Formed_on_BE-ME",
    "dividend": "Portfolios_Formed_on_D-P",
    "momentum": "10_Portfolios_Prior_12_2",
}
SOURCES = {f: indices.LIBRARY.format(f) for f in FILES.values()}

PAST, LEAST, PICK = 20, 10, 6
SMALL = {"size 1": 270e-4, "size 2": 115e-4, "size 3": 85e-4}  # DATA §22, the top of each range
INSIDE = factors.SIGNALS["momentum"].turnover * factors.ROUND_TRIP
LEVEL = 0.05 / 3
MIN_POWER = 0.8
REPS, SHUFFLES, MAPS = 10_000, 10_000, 2000
LIMIT, LIMIT_BOOTSTRAP = 0.058, 0.12


class Cell(NamedTuple):
    without: tuple[str, ...] = ()  # beginnings of the names left out
    january: bool = True
    published: float | None = None  # between the best six and the worst six


CELLS = {
    "all": Cell(published=130e-4),
    "no_january": Cell(january=False, published=90e-4),
    "tradable": Cell(without=("momentum", *SMALL)),
}


def parse(name: str, raw: bytes, title: str = "Value Weight") -> pl.DataFrame:
    """date and one column per portfolio, "size 1" the smallest tenth. Missing codes are nulls."""
    kind = next(k for k, f in FILES.items() if f == name)
    names, rows = factors.section(raw, title)
    values = np.array([[float(c) for c in r[1:]] for r in rows])
    values = np.where(np.isin(values, (*indices.MISSING, -999.99)), np.nan, values / 100)
    if kind in ("size", "value", "dividend"):  # they also hold thirds, fifths and a group apart
        values = values[:, [names.index(t) for t in TENTHS]]
    elif len(names) != (17 if kind == "industry" else 10):
        raise ValueError(f"{name}: {len(names)} portfolios")
    dates = [date(int(r[0][:4]), int(r[0][4:]), 1) for r in rows]
    columns = {f"{kind} {i + 1}": values[:, i] for i in range(values.shape[1])}
    return pl.DataFrame({"date": dates} | columns).with_columns(pl.exclude("date").fill_nan(None))


def download() -> None:
    out = ROOT / datetime.now(UTC).date().isoformat()
    if out.exists():
        raise FileExistsError(f"{out} exists, and snapshots are never overwritten")
    indices.store(out, SOURCES, {f: get(url) for f, url in SOURCES.items()}, parse)
    print(out, hashlib.sha256((out / "manifest.json").read_bytes()).hexdigest())


def _raws() -> dict[str, bytes]:
    return indices.verified(ROOT / FROZEN[0], FROZEN[1])


def load() -> tuple[list[str], np.ndarray]:
    """Names, and returns by year since FIRST, month and portfolio. Nothing from SEALED on."""
    calendar = pl.DataFrame(
        {"date": [date(y, m, 1) for y in range(FIRST, SEALED) for m in range(1, 13)]}
    )
    raws = _raws()
    for f in FILES.values():
        calendar = calendar.join(parse(f, raws[f]), on="date", how="left", maintain_order="left")
    x = calendar.drop("date")
    return x.columns, x.to_numpy().astype(float).reshape(SEALED - FIRST, 12, -1)


def relative(names: list[str], x: np.ndarray, cell: Cell) -> tuple[list[str], np.ndarray]:
    """The portfolios of a cell, less the mean of all of them in the same month."""
    keep = [i for i, n in enumerate(names) if not any(n == w or n.startswith(f"{w} ")
                                                      for w in cell.without)]  # fmt: skip
    x = x[:, :, keep]
    have = ~np.isnan(x)
    mean = np.where(have, x, 0).sum(axis=2) / np.maximum(have.sum(axis=2), 1)
    return [names[i] for i in keep], x - mean[:, :, None]


def past(rel: np.ndarray, years: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Sum and count of each calendar month in the PAST years before each of `years`."""
    have = ~np.isnan(rel)
    out = []
    for v in (np.where(have, rel, 0), have.astype(float)):
        total = np.concatenate([np.zeros((1, *v.shape[1:])), np.cumsum(v, axis=0)])
        k = years - FIRST
        out.append(total[k] - total[np.maximum(k - PAST, 0)])
    return out[0], out[1]


def signal(rel: np.ndarray, years: np.ndarray) -> np.ndarray:
    s, n = past(rel, years)
    return np.where(n >= LEAST, s / np.maximum(n, 1), -np.inf)


def other_signal(rel: np.ndarray, years: np.ndarray) -> np.ndarray:
    """The mean of the other calendar months between 240 and 12 months before each month."""
    s, n = past(rel, years)
    flat = rel.reshape(-1, rel.shape[2])
    have = ~np.isnan(flat)
    at = (years[:, None] - FIRST) * 12 + np.arange(12)
    out = []
    for v, same in ((np.where(have, flat, 0), s), (have.astype(float), n)):
        total = np.concatenate([np.zeros((1, v.shape[1])), np.cumsum(v, axis=0)])
        out.append(total[at - 11] - total[np.maximum(at - 12 * PAST, 0)] - same)
    return np.where(n >= LEAST, out[0] / np.maximum(out[1], 1), -np.inf)


def book(s: np.ndarray) -> np.ndarray:
    """Positions of the PICK portfolios with the highest signal, by year and month."""
    top = np.argpartition(-s, PICK - 1, axis=2)[:, :, :PICK]
    if np.isneginf(np.take_along_axis(s, top, axis=2)).any():
        raise ValueError("a portfolio without enough past was picked")
    return top


def gains(rel: np.ndarray, years: np.ndarray, top: np.ndarray, january: bool = True):
    """Plain and seasonal gain of the book by year and month."""
    first = 0 if january else 1
    now, top = rel[years - FIRST][:, first:], top[:, first:]
    months = now.shape[1]
    own = np.take_along_axis(now, top, axis=2)
    year = np.take_along_axis(now.sum(axis=1)[:, None].repeat(months, axis=1), top, axis=2)
    return own.mean(axis=2), (own - (year - own) / (months - 1)).mean(axis=2)


def seasonal(rel: np.ndarray, years: np.ndarray, january: bool = True) -> np.ndarray:
    return gains(rel, years, book(signal(rel, years)), january)[1]


def shuffled(rel: np.ndarray, rng, january: bool = True) -> np.ndarray:
    """The months of each year in a random order, the same one for every portfolio."""
    first = 0 if january else 1
    order = rng.permuted(np.tile(np.arange(first, 12), (len(rel), 1)), axis=1)
    out = rel.copy()
    out[:, first:] = np.take_along_axis(rel, order[:, :, None], axis=1)
    return out


def null(rel: np.ndarray, january: bool, reps: int, seed: int) -> np.ndarray:
    """Seasonal gain of each clean year, for `reps` shuffled calendars."""
    rng = np.random.default_rng(seed)
    return np.array([seasonal(shuffled(rel, rng, january), CLEAN, january).mean(axis=1)
                     for _ in range(reps)])  # fmt: skip


def extreme(value: float, reference: np.ndarray) -> float:
    """Two-sided p-value of a mean gain against those of the shuffled calendars."""
    return float(((np.abs(reference) >= abs(value)).sum() + 1) / (len(reference) + 1))


def test(by_year: np.ndarray, reference: np.ndarray, reps: int = REPS, seed: int = 0) -> dict:
    t = bootstrap_test(by_year, range(len(by_year)), "two-sided", reps, seed)
    shuffle = extreme(t["effect"], reference)
    return t | {"p_bootstrap": t["p"], "p_shuffle": shuffle, "p": max(t["p"], shuffle)}


def costs(names: list[str], top: np.ndarray, years: np.ndarray, january: bool = True):
    """Monthly share of the book that is new, and its cost with the fee, over consecutive months."""
    price = np.array([SMALL.get(n, factors.ROUND_TRIP) for n in names])
    inside = np.array([INSIDE if n.startswith("momentum") else 0.0 for n in names])
    flat, share, cost = top.reshape(-1, PICK), [], []
    for i in range(1, len(flat)):
        if (i % 12 == 0 and years[i // 12] != years[i // 12 - 1] + 1) or (
            i % 12 == 0 and not january
        ):
            continue
        new = np.setdiff1d(flat[i], flat[i - 1])
        share.append(len(new) / PICK)
        cost.append((price[new].sum() + inside[flat[i]].sum()) / PICK + factors.FEE)
    return float(np.mean(share)), float(np.mean(cost))


def in_study(rel: np.ndarray, january: bool) -> float:
    """Mean seasonal gain from July 1963 to 2011, the months of the study."""
    s = seasonal(rel, np.arange(SPLIT, 2012), january)
    return float(s.ravel()[6 if january else 5 :].mean())


def assumed(cell: Cell, study: float, cost: float) -> float:
    first = 2 * cost if cell.published is None else cell.published / 2 * 2 / 3
    return min(first, study * 2 / 3)


def _null(job: tuple) -> np.ndarray:
    return null(*job)


def nulls(rels: dict[str, np.ndarray], reps: int, seed: int) -> dict[str, np.ndarray]:
    jobs = [(rels[c], CELLS[c].january, reps, seed) for c in rels]
    with ProcessPoolExecutor(3) as pool:
        return dict(zip(rels, pool.map(_null, jobs), strict=True))


def power() -> dict[str, float]:
    names, x = load()
    data = {c: relative(names, x, v) for c, v in CELLS.items()}
    reference = nulls({c: d[1] for c, d in data.items()}, SHUFFLES, 0)
    rows, size, months = [], 1e4, np.arange(SPLIT, 2012)
    for c, (own, rel) in data.items():
        v = CELLS[c]
        top = book(signal(rel, CLEAN))
        share, cost = costs(own, top, CLEAN, v.january)
        study = in_study(rel, v.january)
        effect = assumed(v, study, cost)
        by_shuffle = reference[c].mean(axis=1).std()
        by_year = (reference[c].std(axis=1) / len(CLEAN) ** 0.5).mean()
        e = max(by_shuffle, by_year)
        rows.append({
            "cell": c, "portfolios": len(own), "months": len(CLEAN) * (12 if v.january else 11),
            "replaced": share, "cost": cost * size, "study": study * size,
            "assumed": effect * size, "error_shuffle": by_shuffle * size,
            "error_years": by_year * size,
            "seen_at_80": (N.inv_cdf(1 - LEVEL / 2) + N.inv_cdf(MIN_POWER)) * e * size,
            "power": chance(effect, e, LEVEL), "power_half_left": chance(effect * 0.75, e, LEVEL),
        })  # fmt: skip
        if v.published:
            s = signal(rel, months)
            best, worst = (gains(rel, months, book(k), v.january)[0] for k in (s, -s))
            print(c, "in the study, best less worst:", round((best - worst).mean() * size, 1))
    factors.show(rows)
    return {r["cell"]: r["power"] for r in rows}


def validate(samples: dict[str, np.ndarray], reference: dict[str, np.ndarray]) -> dict:
    """`samples` are shuffled calendars that take the place of the real one, by cell and year."""
    n = len(next(iter(samples.values()))[0])
    draws = np.random.default_rng(1).integers(0, n, (2000, n))
    out, p = {}, []
    for c, s in samples.items():
        mean = s.mean(axis=1)
        boot = np.array([(np.abs(y[draws].mean(axis=1) - m) >= abs(m)).sum() + 1
                         for y, m in zip(s, mean, strict=True)]) / (len(draws) + 1)  # fmt: skip
        shuffle = np.array([extreme(m, reference[c].mean(axis=1)) for m in mean])
        p.append(np.maximum(boot, shuffle))
        out[c] = {"rejected": (p[-1] < 0.05).mean(), "bootstrap_alone": (boot < 0.05).mean(),
                  "shuffle_alone": (shuffle < 0.05).mean(), "at_level": (p[-1] < LEVEL).mean(),
                  "mean": mean.mean(), "sd": mean.std()}  # fmt: skip
    found = float(np.mean([any(fdr(list(row))) for row in np.array(p).T]))
    passed = found <= LIMIT and all(
        v["rejected"] <= LIMIT and v["bootstrap_alone"] <= LIMIT_BOOTSTRAP for v in out.values()
    )
    return {"passed": bool(passed), "any_discovery": found, "cells": out}


def evaluate(names: list[str], x: np.ndarray, c: str, reference: np.ndarray) -> dict:
    """Test and answers of a cell, but for the discovery, and what is described next to them."""
    v = CELLS[c]
    own, rel = relative(names, x, v)
    top = book(signal(rel, CLEAN))
    plain, season = gains(rel, CLEAN, top, v.january)
    other = gains(rel, CLEAN, book(other_signal(rel, CLEAN)), v.january)[0]
    share, cost = costs(own, top, CLEAN, v.january)
    by_year, late = season.mean(axis=1), CLEAN > SPLIT

    def boot(values: np.ndarray, years: np.ndarray = CLEAN) -> dict:
        blocks = np.repeat(years, values.size // len(years))
        return bootstrap_test(values.ravel(), blocks, "two-sided", REPS)

    flat, year = season.ravel(), np.repeat(CLEAN, season.shape[1])
    keep = np.sort(np.argsort(flat)[:-3])
    size = Cell((*v.without, "size"), v.january)
    _, no_size = relative(names, x, size)
    decades = {f"{d}s": CLEAN // 10 * 10 == d for d in np.unique(CLEAN // 10 * 10)}
    views = {
        "plain gain": boot(plain),
        "plain gain, best of the other months": boot(other),
        "plain gain, same less other months": boot(plain - other),
        "1938-1962": boot(season[~late], CLEAN[~late]),
        "2012-2023": boot(season[late], CLEAN[late]),
        "plain gain, 2012-2023": boot(plain[late], CLEAN[late]),
        "without the 3 best months": bootstrap_test(flat[keep], year[keep], "two-sided", REPS),
        "without the size portfolios": boot(seasonal(no_size, CLEAN, v.january)),
        **{d: boot(season[k], CLEAN[k]) for d, k in decades.items()},
    }
    if v.january:
        views |= {"January": boot(season[:, :1]), "February to December": boot(season[:, 1:])}
    return test(by_year, reference.mean(axis=1)) | {
        "positive_years": int((by_year > 0).sum()), "years": len(CLEAN),
        "answers": {
            "stable": bool((by_year > 0).mean() >= 2 / 3 and by_year[late].mean() > 0
                           and by_year[~late].mean() > 0),
            "month": bool(plain.mean() > other.mean()),
            "pays": bool(min(plain.mean(), season.mean()) > cost),
        },
        "replaced": share, "cost": cost, "described": views,
    }  # fmt: skip


def quality() -> None:
    """Coverage of each file, and the fewest companies of a portfolio in the clean years."""
    rows = []
    for kind, f in FILES.items():
        raw = _raws()[f]
        d, firms = parse(f, raw), parse(f, raw, "Number of Firms in Portfolios")
        months = d["date"].dt.year() * 12 + d["date"].dt.month()
        used = pl.col("date").dt.year().is_in(CLEAN.tolist())
        since = d.filter(pl.col("date") < date(SEALED, 1, 1))
        fewest = firms.filter(used).select(pl.min_horizontal(pl.exclude("date")).min()).item()
        rows.append({
            "file": kind, "portfolios": d.width - 1, "first": f"{d['date'][0]:%Y-%m}",
            "last": f"{d['date'][-1]:%Y-%m}",
            "skipped": int((months.diff().drop_nulls() != 1).sum()),
            "missing": sum(since.null_count().row(0)), "fewest_companies": round(fewest * 100),
        })  # fmt: skip
    factors.show(rows)


def show(out: dict) -> None:
    for c, r in out.items():
        print(c, {k: v for k, v in r.items() if k != "described"})
        for name, t in r["described"].items():
            bp = [f"{1e4 * t[k]:7.1f}" for k in ("effect", "ci_low", "ci_high")]
            print(f"  {name:38}", *bp, f"p {t['p']:.4f}")


REGISTERED = ("all",)  # the cells with power, by the rule of PROTOCOL §22


def main() -> None:
    names, x = load()
    rels = {c: relative(names, x, CELLS[c])[1] for c in REGISTERED}
    config = {"cells": list(rels), "level": LEVEL, "copy": FROZEN, "shuffles": SHUFFLES}
    if sys.argv[1] == "random":
        out = validate(nulls(rels, MAPS, 2), nulls(rels, SHUFFLES, 0))
        registry.log("validation", "H28.random", config | {"maps": MAPS, "limit": LIMIT}, out)
        print(out)
        return
    records = registry.records()
    last = [r["results"] for r in records if r["hypothesis"] == "H28.random"]
    if not last or not last[-1]["passed"]:
        raise SystemExit("the validation on shuffled calendars did not pass")
    if any(r["hypothesis"] == "H28" for r in records):
        raise SystemExit("H28 has already run")
    reference = nulls(rels, SHUFFLES, 0)
    out = {c: evaluate(names, x, c, reference[c]) for c in rels}
    for r in out.values():  # stricter than the Benjamini-Hochberg of the rules with one cell
        r["answers"]["found"] = bool(r["p"] < LEVEL and r["effect"] > 0)
        r["all"] = all(r["answers"].values())
    registry.log("map", "H28", config | {"reps": REPS, "years": CLEAN.tolist()}, out)
    show(out)


COMMANDS = {"download": download, "quality": quality, "power": power, "random": main, "H28": main}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in COMMANDS:
        sys.exit(__doc__)
    COMMANDS[sys.argv[1]]()
