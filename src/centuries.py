"""Were the classical effects there before 1972, the years before their studies? (PROTOCOL §24)

The files, costs and power are in DATA §27.

    uv run python -m src.centuries download   # a dated copy of the two files
    uv run python -m src.centuries quality    # coverage, extreme months, averages; no gains, 5 s
    uv run python -m src.centuries sources    # correlation of both sources
    uv run python -m src.centuries costs      # yearly cost of each signal, on made-up markets, 10 s
    uv run python -m src.centuries power      # noise, assumed effect and power of each cell, 5 s
    uv run python -m src.centuries random     # validation on random signs, logged, first
    uv run python -m src.centuries H29        # the map, logged, once, 5 s

Only H29 prints a mean gain or its sign. Nothing from CLOSED on is returned by any function.
Output: data/centuries/<YYYY-MM-DD>/, the files as published plus manifest.json.
"""

import hashlib
import io
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from datetime import UTC, date, datetime, timedelta

import numpy as np
import polars as pl

from src import factors, indices, registry
from src.binance import get
from src.cells import chance
from src.data import DATA
from src.stats import N, bootstrap_test, fdr

ROOT = DATA / "centuries"
FROZEN = ("2026-12-27", "e472199dc47c2927cb0de78ef3b00ea2bee3dc9e615b36c3da62631dc777c43a")
CLOSED = date(1972, 1, 1)  # the first month that no function returns
FLOATING = date(1940, 1, 1)  # currencies stop here
SOURCES = {
    "global_factor_premiums.xlsx": "https://ndownloader.figshare.com/files/26879918",
    "century_of_factor_premia.xlsx": "https://www.aqr.com/-/media/AQR/Documents/Insights/"
    "Data-Sets/Century-of-Factor-Premia-Monthly.xlsx",
}
MAIN, OTHER = SOURCES

SIGNALS = ("trend", "momentum", "value", "carry", "month")
CLASSES = ("stocks", "bonds", "commodities", "currencies")
USED = ("stocks", "commodities", "currencies", "all")  # bonds left before the power (§24)
SHARED = ("momentum", "value", "carry")  # the signals that AQR has too
AQR = {"stocks": "Equity indices", "bonds": "Fixed income", "commodities": "Commodities"}

# the smaller of the two published Sharpe ratios of each cell (§24); "all" is with four classes
PUBLISHED = {
    "stocks": (0.62, 0.61, 0.19, 0.87, 0.32),
    "commodities": (0.88, 0.62, 0.16, 0.44, 0.30),
    "currencies": (0.43, 0.23, 0.32, 0.53, None),
    "all": (1.04, 0.78, 0.40, 1.07, 0.38),
}
CANDIDATES = 25
LEVEL = 0.05 / CANDIDATES
MIN_POWER = 0.8
REPS, MAPS = 10_000, 2000
LIMIT, LIMIT_WORST = 0.058, 0.12
RELIABLE = 0.3
WINDOWS = ((1927, 1971), (1927, 1949), (1950, 1971))

COST = {"stocks": 6e-4, "commodities": 10e-4}  # one way, since 2003, DATA §12
ROLLS = {"stocks": 4, "commodities": 12}
MARKETS = {"stocks": (14, 0.18), "commodities": (20, 0.28)}  # how many, and their volatility
TURNOVER = {("stocks", "carry"): 6.2, ("commodities", "carry"): 3.6, ("stocks", "value"): 0.9}
TARGET = 0.10
MARKET_SHARPE = 0.4
WARS = (*range(1914, 1919), *range(1939, 1946))

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
LINK = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


def sheet(raw: bytes, name: str) -> list[dict[str, str | float]]:
    """The rows of a sheet of an .xlsx, each a dictionary by column letter."""
    z = zipfile.ZipFile(io.BytesIO(raw))
    shared = [
        "".join(t.text or "" for t in s.iter(NS + "t"))
        for s in ET.fromstring(z.read("xl/sharedStrings.xml"))
    ]
    rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
    links = {r.get("Id"): r.get("Target") for r in rels}
    book = ET.fromstring(z.read("xl/workbook.xml")).find(NS + "sheets")
    target = next(links[s.get(LINK)] for s in book if s.get("name") == name).lstrip("/")
    target = target if target.startswith("xl/") else f"xl/{target}"
    rows = []
    for r in ET.fromstring(z.read(target)).iter(NS + "row"):
        row = {}
        for c in r:
            v = c.find(NS + "v")
            if v is not None and c.get("t") != "e":
                kind, column = c.get("t"), re.match("[A-Z]+", c.get("r"))[0]
                row[column] = (
                    shared[int(v.text)]
                    if kind == "s"
                    else v.text
                    if kind == "str"
                    else float(v.text)
                )
        rows.append(row)
    return rows


def _main(raw: bytes) -> pl.DataFrame:
    rows = sheet(raw, "Data BSV_JFE")
    kinds = dict(zip(("EQ", "FI", "COM", "FX"), CLASSES, strict=True))
    titles = {
        "Trend": "trend",
        "Momentum": "momentum",
        "Value": "value",
        "Carry": "carry",
        "Seasonal": "month",
    }
    names, title = {}, None
    for c in sorted(rows[5], key=lambda c: (len(c), c)):
        title = titles.get(rows[4].get(c), None if c in rows[4] else title)
        if title and rows[5][c] in kinds:
            names[c] = f"{title} {kinds[rows[5][c]]}"
    body = [r for r in rows[6:] if isinstance(r.get("A"), float)]
    return pl.DataFrame(
        {"date": [date(int(r["A"]), int(r["B"]), 1) for r in body]}
        | {
            n: [r[c] if isinstance(r.get(c), float) else None for r in body]
            for c, n in names.items()
        },
        schema_overrides=dict.fromkeys(names.values(), pl.Float64),
    )


def _month(value: str | float) -> date:
    if isinstance(value, str):
        month, _, year = value.split("/")
        return date(int(year), int(month), 1)
    return (date(1899, 12, 30) + timedelta(value)).replace(day=1)


def _other(raw: bytes) -> pl.DataFrame:
    rows = sheet(raw, "Century of Factor Premia")
    head = next(i for i, r in enumerate(rows) if r.get("A") == "Date")
    wanted = {
        f"{title} {s.capitalize()}": f"{s} {k}"
        for k, title in AQR.items()
        for s in (*SHARED, "market")
    }
    names = {c: wanted[t] for c, t in rows[head].items() if t in wanted}
    body = [r for r in rows[head + 1 :] if isinstance(r.get("A"), float) or "/" in r.get("A", "")]
    return pl.DataFrame(
        {"date": [_month(r["A"]) for r in body]}
        | {
            n: [r[c] if isinstance(r.get(c), float) else None for r in body]
            for c, n in names.items()
        },
        schema_overrides=dict.fromkeys(names.values(), pl.Float64),
    )


def parse(name: str, raw: bytes) -> pl.DataFrame:
    """date, the first day of the month, and one column per "signal class"."""
    d = {MAIN: _main, OTHER: _other}[name](raw)
    if d.width != {MAIN: 21, OTHER: 13}[name]:
        raise ValueError(f"{name}: {d.columns}")
    return d


def download() -> None:
    out = ROOT / datetime.now(UTC).date().isoformat()
    if out.exists():
        raise FileExistsError(f"{out} exists, and snapshots are never overwritten")
    indices.store(out, SOURCES, {f: get(url) for f, url in SOURCES.items()}, parse)
    print(out, hashlib.sha256((out / "manifest.json").read_bytes()).hexdigest())


def together(signal: str) -> pl.Expr:
    """Stock indices plus commodities over the root of two, where both exist (§24)."""
    return (pl.col(f"{signal} stocks") + pl.col(f"{signal} commodities")) / 2**0.5


def closed(d: pl.DataFrame) -> pl.DataFrame:
    """Nothing from 1972 on, and no currencies after 1939."""
    fx = pl.col("^.* currencies$")
    return d.filter(pl.col("date") < CLOSED).with_columns(
        pl.when(pl.col("date") < FLOATING).then(fx).name.keep()
    )


def load() -> pl.DataFrame:
    """Every candidate of the main source, `all` included, until December 1971."""
    raw = indices.verified(ROOT / FROZEN[0], FROZEN[1])[MAIN]
    d = closed(parse(MAIN, raw))
    return d.with_columns(together(s).alias(f"{s} all") for s in SIGNALS)


def load_other() -> pl.DataFrame:
    """The portfolios and markets of AQR until December 1971, `all` at equal volatility."""
    raw = indices.verified(ROOT / FROZEN[0], FROZEN[1])[OTHER]
    d = parse(OTHER, raw).filter(pl.col("date") < CLOSED)
    scaled = d.with_columns(pl.exclude("date") / pl.exclude("date").std())
    return d.with_columns(
        scaled.select(together(s).alias(f"{s} all") for s in SHARED).get_columns()
    )


def cells() -> list[str]:
    """The 20 candidates left after bonds, less those without a published figure."""
    return [f"{s} {k}" for k in USED for i, s in enumerate(SIGNALS) if PUBLISHED[k][i]]


def by_year(d: pl.DataFrame, cell: str) -> tuple[np.ndarray, np.ndarray]:
    """Sum and count of the months of each year with data."""
    g = (
        d.drop_nulls(cell)
        .group_by(pl.col("date").dt.year())
        .agg(s=pl.col(cell).sum(), n=pl.len())
        .sort("date")
    )
    return g["s"].to_numpy(), g["n"].to_numpy().astype(float)


def year_error(s: np.ndarray, n: np.ndarray, reps: int = REPS, seed: int = 0) -> float:
    """Standard error of the mean month by whole years, with the mean taken away first."""
    s = s - n * s.sum() / n.sum()
    i = np.random.default_rng(seed).integers(0, len(s), (reps, len(s)))
    return float((s[i].sum(axis=1) / n[i].sum(axis=1)).std())


def sharpe(d: pl.DataFrame, cell: str) -> float:
    """Assumed yearly Sharpe ratio: two thirds of the smaller published figure."""
    s, k = cell.split()
    i = SIGNALS.index(s)
    top = PUBLISHED[k][i]
    if k == "all":
        r = d.select(pl.corr(f"{s} stocks", f"{s} commodities")).item()
        top = min(top, (PUBLISHED["stocks"][i] + PUBLISHED["commodities"][i]) / (2 + 2 * r) ** 0.5)
    return top * 2 / 3


def correlation(
    a: pl.DataFrame,
    b: pl.DataFrame,
    x: str,
    y: str,
    window: tuple[int, int],
    method: str = "pearson",
) -> float:
    both = a.select("date", a=x).join(b.select("date", b=y), on="date").drop_nulls()
    both = both.filter(pl.col("date").dt.year().is_between(*window))
    return both.select(pl.corr("a", "b", method=method)).item()


def reliable(d: pl.DataFrame, other: pl.DataFrame, cell: str) -> tuple[str, list[float]]:
    """Answer 3 of §24: "yes", "no" or "not confirmed", and the correlation in each window."""
    if cell not in other.columns:
        return "not confirmed", []
    r = [correlation(d, other, cell, cell, w) for w in WINDOWS]
    return ("yes" if min(r) >= RELIABLE else "no"), r


def simulated(kind: str, signal: str, rho: float, years: int = 400, seed: int = 0):
    """(held, traded in a year) for each unit of capital at TARGET volatility.

    Made-up monthly returns without any effect, and the construction of the study: signs in trend,
    ranks elsewhere, sizes by the volatility of three years.
    """
    n, vol = MARKETS[kind]
    rng = np.random.default_rng(seed)
    m = years * 12
    x = rho**0.5 * rng.standard_normal((m, 1)) + (1 - rho) ** 0.5 * rng.standard_normal((m, n))
    x *= vol / 12**0.5
    total = np.concatenate([np.zeros((1, n)), np.cumsum(x, axis=0)])
    squares = np.concatenate([np.zeros((1, n)), np.cumsum(x**2, axis=0)])
    t = np.arange(240, m)  # decided at the end of month t - 1, held during t
    size = ((squares[t] - squares[t - 36]) / 36) ** -0.5
    if signal == "month":
        s = sum(x[t - 12 * k] for k in range(1, 21))
    elif signal == "value":
        s = -(total[t] - total[t - 60])
    else:
        s = total[t - 1] - total[t - 12]
    s = np.sign(s) if signal == "trend" else s.argsort(axis=1).argsort(axis=1) - (n - 1) / 2
    w = s * size
    gain = (w * x[t]).sum(axis=1)
    w *= TARGET / (gain.std() * 12**0.5)
    held, traded = np.abs(w).sum(axis=1).mean(), np.abs(np.diff(w, axis=0)).sum(axis=1).mean()
    return float(held), float(traded * 12)


def cost(kind: str, signal: str) -> dict:
    """The dearest of the correlations between markets, as a share of the capital a year."""
    if kind == "all":
        parts = [cost(k, signal)["cost"] for k in COST]
        return {"held": None, "traded": None, "cost": sum(parts) / 2**0.5}
    out = []
    for rho in (0.0, 0.3, 0.6):
        held, traded = simulated(kind, signal, rho)
        if (kind, signal) in TURNOVER:  # of a book of one dollar long and one short
            traded = 4 * TURNOVER[kind, signal] * held / 2
        out.append(
            {"held": held, "traded": traded, "cost": COST[kind] * (traded + ROLLS[kind] * held)}
        )
    return max(out, key=lambda c: c["cost"])


def costs() -> None:
    factors.show(
        [
            {"cell": f"{s} {k}"}
            | {n: v and v * (100 if n == "cost" else 1) for n, v in cost(k, s).items()}
            for k in (*COST, "all")
            for s in SIGNALS
        ]
    )


def power(d: pl.DataFrame | None = None) -> dict[str, float]:
    d = load() if d is None else d
    out, rows = {}, []
    for c in cells():
        x = d[c].drop_nulls()
        sd = x.std()
        effect = sharpe(d, c) * sd / 12**0.5
        e = year_error(*by_year(d, c))
        late = d.filter(pl.col("date").dt.year() >= 1875)
        out[c] = chance(effect, e, LEVEL)
        rows.append(
            {
                "cell": c,
                "from": str(d.drop_nulls(c)["date"][0])[:7],
                "months": len(x),
                "vol_%": sd * 12**0.5 * 100,
                "sharpe": sharpe(d, c),
                "assumed_bp": effect * 1e4,
                "error_bp": e * 1e4,
                "seen_at_80": (N.inv_cdf(1 - LEVEL / 2) + N.inv_cdf(MIN_POWER)) * e * 1e4,
                "power": out[c],
                "power_1875": chance(effect, year_error(*by_year(late, c)), LEVEL),
                "power_half": chance(effect * 0.75, e, LEVEL),
            }
        )
    factors.show(rows)
    return out


def sources() -> None:
    d, other = load(), load_other()
    rows = []
    for k in (*AQR, "all"):
        for s in SHARED:
            c = f"{s} {k}"
            answer, r = reliable(d, other, c)
            ranks = [correlation(d, other, c, c, w, "spearman") for w in WINDOWS]
            rows.append(
                {"cell": c, "answer": answer}
                | {f"{a}-{b}": v for (a, b), v in zip(WINDOWS, r, strict=True)}
                | {f"ranks {a}-{b}": v for (a, b), v in zip(WINDOWS, ranks, strict=True)}
            )
    factors.show(rows)
    print("trend and the market of its class: correlation, and the most of its Sharpe ratio that")
    print(f"a constant position explains if the market earns {MARKET_SHARPE}")
    rows = []
    for k in ("stocks", "commodities"):
        for w in WINDOWS:
            r = correlation(d, other, f"trend {k}", f"market {k}", w)
            rows.append(
                {
                    "cell": f"trend {k}",
                    "years": f"{w[0]}-{w[1]}",
                    "r": r,
                    "most": abs(r) * MARKET_SHARPE,
                    "assumed": sharpe(d, f"trend {k}"),
                }
            )
    factors.show(rows)


def averages(months: int = 40_000, seed: int = 0) -> list[dict]:
    """Sharpe ratio of two rules on a price without any effect, from closes and from averages."""
    p = np.cumsum(np.random.default_rng(seed).standard_normal(months * 21)).reshape(months, 21)
    rows = []
    for name, m in (("closes", p[:, -1]), ("averages", p.mean(axis=1))):
        t = np.arange(60, months - 1)
        ahead = m[t + 1] - m[t]
        rules = {
            "trend": m[t] - m[t - 12],
            "trend, last month skipped": m[t - 1] - m[t - 12],
            "buy what fell in five years": m[t - 60] - m[t],
        }
        for rule, s in rules.items():
            g = np.sign(s) * ahead
            rows.append({"prices": name, "rule": rule, "sharpe": g.mean() / g.std() * 12**0.5})
    return rows


def quality() -> None:
    """Coverage, widest months without their sign, and memory of the gains. No means."""
    d, rows = load(), []
    for c in [f"{s} {k}" for k in (*CLASSES, "all") for s in SIGNALS]:
        x = d.drop_nulls(c)
        v = x[c].to_numpy()
        wide = np.abs(v - np.median(v))
        wide /= 1.4826 * np.median(wide)
        top = np.argsort(-wide)[:2]
        around = (v - v.mean()) ** 2
        rows.append(
            {
                "cell": c,
                "from": str(x["date"][0])[:7],
                "to": str(x["date"][-1])[:7],
                "months": len(v),
                "missing": (x["date"][-1].year - x["date"][0].year) * 12
                + x["date"][-1].month
                - x["date"][0].month
                + 1
                - len(v),
                "widest": ", ".join(f"{x['date'][int(i)]:%Y-%m} ({wide[i]:.0f})" for i in top),
                "its_variance_%": around[top[0]] / around.sum() * 100,
            }
            | {
                f"lag1 {a}-{b}": x.filter(pl.col("date").dt.year().is_between(a, b))
                .select(pl.corr(c, pl.col(c).shift()))
                .item()
                for a, b in ((1800, 1919), (1920, 1971))
            }
        )
    factors.show(rows)
    factors.show(averages())


def validate(d: pl.DataFrame, names: list[str], maps: int = MAPS, seed: int = 1) -> dict:
    """The test of §24 on maps where each year keeps or changes its sign, the same in every cell."""
    rng = np.random.default_rng(seed)
    first = d["date"][0].year
    signs = rng.choice([-1.0, 1.0], (maps, CLOSED.year - first))
    p = {}
    for c in names:
        s, n = by_year(d, c)
        years = d.drop_nulls(c)["date"].dt.year().unique().sort().to_numpy()
        flipped = signs[:, years - first] * s
        mean = flipped.sum(axis=1) / n.sum()
        i = rng.integers(0, len(s), (REPS // 5, len(s)))
        total = n[i].sum(axis=1)
        counts = np.zeros((len(i), len(s)))
        np.add.at(counts, (np.arange(len(i))[:, None], i), 1)
        away = np.abs(flipped @ counts.T / total - mean[:, None])
        p[c] = ((away >= np.abs(mean)[:, None]).sum(axis=1) + 1) / (len(i) + 1)
    table = np.array(list(p.values())).T
    rest = [1.0] * (CANDIDATES - len(names))
    found = float(np.mean([any(fdr([*row, *rest])) for row in table]))
    worst = {c: float((v < 0.05).mean()) for c, v in p.items()}
    passed = max(worst.values()) <= LIMIT_WORST and max(found, (table < 0.05).mean()) <= LIMIT
    return {
        "passed": bool(passed),
        "any_discovery": found,
        "all_cells": float((table < 0.05).mean()),
        "cells": worst,
    }


REGISTERED = (  # the cells with power, by the rule of PROTOCOL §24
    "trend stocks",
    "momentum stocks",
    "carry stocks",
    "trend commodities",
    "momentum commodities",
    "trend all",
    "momentum all",
    "carry all",
)


CONFIG = {"cells": REGISTERED, "level": LEVEL, "copy": FROZEN}


def random() -> None:
    out = validate(load(), list(REGISTERED))
    registry.log("validation", "H29.random", CONFIG | {"maps": MAPS}, out)
    print(out)


def evaluate(d: pl.DataFrame, other: pl.DataFrame, cell: str) -> dict:
    """Test and answers of a cell, but for the discovery, and what is described next to them."""
    x = d.drop_nulls(cell).select(v=cell, year=pl.col("date").dt.year())
    v, year = x["v"].to_numpy(), x["year"].to_numpy()

    def boot(keep: np.ndarray, block: int = 1) -> dict:
        return bootstrap_test(v[keep], year[keep] // block, "two-sided", REPS)

    every = np.full(len(v), True)
    decades = {f"{t}s": year // 10 * 10 == t for t in np.unique(year // 10 * 10)}
    whole = {n: float(v[k].mean()) for n, k in decades.items() if k.sum() == 120}
    totals = x.group_by("year").agg(pl.col("v").sum()).sort("v")
    best = totals["year"].to_numpy()[-3:]
    views = {
        "since 1875": boot(year >= 1875),
        "since 1920": boot(year >= 1920),
        "without the 3 best years": boot(~np.isin(year, best)),
        "without the world wars": boot(~np.isin(year, WARS)),
        "blocks of ten years": boot(every, 10),
        **{n: boot(k) for n, k in decades.items()},
    }
    test, paid = boot(every), cost(cell.split()[1], cell.split()[0])["cost"]
    vol = float(v.std(ddof=1) * 12**0.5)
    source, r = reliable(d, other, cell)
    positive = sum(m > 0 for m in whole.values())
    return test | {
        "sharpe": test["effect"] * 12 / vol,
        "assumed_sharpe": sharpe(d, cell),
        "positive_decades": positive,
        "decades": len(whole),
        "positive_years": int((totals["v"] > 0).sum()),
        "best_years": best.tolist(),
        "source": source,
        "correlations": r,
        "cost_year": paid,
        "gain_year": test["effect"] * 12,
        "gain_year_at_target": test["effect"] * 12 * TARGET / vol,
        "answers": {
            "stable": positive >= len(whole) * 2 / 3 and views["since 1875"]["effect"] > 0,
            "reliable": source == "yes",
            "pays": test["effect"] * 12 > paid,
        },
        "described": views,
    }


def discoveries(out: dict[str, dict]) -> None:
    """Add the first answer. The candidates that were not registered count as p = 1."""
    found = fdr([r["p"] for r in out.values()] + [1.0] * (CANDIDATES - len(out)))
    for r, f in zip(out.values(), found, strict=False):
        r["answers"]["exists"] = bool(f and r["effect"] > 0)
        r["all"] = all(r["answers"].values())


def show(out: dict[str, dict]) -> None:
    for c, r in out.items():
        print(c, {k: v for k, v in r.items() if k != "described"})
        for name, t in ({"whole": r} | r["described"]).items():
            bp = [f"{1e4 * t[k]:7.1f}" for k in ("effect", "ci_low", "ci_high")]
            print(f"  {name:26}", *bp, f"p {t['p']:.4f}")


def h29() -> None:
    records = registry.records()
    last = [r["results"] for r in records if r["hypothesis"] == "H29.random"]
    if not last or not last[-1]["passed"]:
        raise SystemExit("the validation on random signs did not pass")
    if any(r["hypothesis"] == "H29" for r in records):
        raise SystemExit("H29 has already run")
    d, other = load(), load_other()
    out = {c: evaluate(d, other, c) for c in REGISTERED}
    discoveries(out)
    registry.log("map", "H29", CONFIG | {"reps": REPS}, out)
    show(out)


COMMANDS = {
    "download": download,
    "quality": quality,
    "sources": sources,
    "costs": costs,
    "power": power,
    "random": random,
    "H29": h29,
}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in COMMANDS:
        sys.exit(__doc__)
    COMMANDS[sys.argv[1]]()
