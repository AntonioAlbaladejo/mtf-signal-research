"""H31: choosing countries every month, by past gain and by book value (PROTOCOL §28, DATA §30).

    uv run python -m src.nations download   # a dated copy of the file
    uv run python -m src.nations quality    # coverage and the date of each ratio, no gains
    uv run python -m src.nations power      # costs, noise and power, no gains
    uv run python -m src.nations random     # validation on random books, logged, first, 20 s
    uv run python -m src.nations H31        # the map, logged, once

Neither the file nor any series from it may be redistributed.
Output: data/nations/<YYYY-MM-DD>/, the file as published plus manifest.json.
"""

import hashlib
import io
import sys
import zipfile
from datetime import UTC, date, datetime
from typing import NamedTuple

import numpy as np
import polars as pl

from src import factors, indices, registry
from src.binance import get
from src.cells import chance
from src.data import DATA
from src.stats import bootstrap_test

ROOT = DATA / "nations"
FROZEN = ("2026-12-27", "3bd3f6595b93bbce3d590fbf47c62b321e6e87e4b2da70cecc9eca3e2f545501")
FILE = "F-F_International_Countries"
SOURCES = {FILE: indices.LIBRARY.format(FILE).replace("_CSV", "")}
FIRST, SEALED = 1975, 2021  # SEALED is the first year that no function returns
STUDY = ((1978, 1), (2011, 7))
CLEAN = ((2011, 8), (2020, 12))

PUBLISHED = {"gain": 0.046, "value": 0.028}  # a year, over the mean of the three thirds
ASSUMED = 2 / 3 * sum(PUBLISHED.values()) / 2
LEVEL, MIN_POWER = 0.05, 0.8
REPS, BOOKS = 10_000, 2000
LIMIT, LIMIT_BOOTSTRAP = 0.058, 0.12

COMMISSION = 5e-4  # one side
NO_SPREAD, NO_FEE = 20e-4, 0.50e-2
# quoted spread of an order of 25,000 euros, and yearly fee, of a European fund (DATA §30)
FUNDS = {
    "Australia": (8.5e-4, 0.50e-2), "Austria": (NO_SPREAD, 0.25e-2),
    "Belgium": (NO_SPREAD, 0.50e-2), "Canada": (9.0e-4, 0.33e-2),
    "Denmark": (NO_SPREAD, NO_FEE), "Finland": (NO_SPREAD, 0.18e-2),
    "France": (8.7e-4, 0.25e-2), "Germany": (4.3e-4, 0.09e-2),
    "Hong Kong": (NO_SPREAD, NO_FEE), "Ireland": (NO_SPREAD, NO_FEE),
    "Italy": (4.8e-4, 0.35e-2), "Japan": (9.3e-4, 0.12e-2),
    "Netherlands": (NO_SPREAD, 0.30e-2), "New Zealand": (NO_SPREAD, NO_FEE),
    "Norway": (NO_SPREAD, NO_FEE), "Singapore": (NO_SPREAD, 0.50e-2),
    "Spain": (NO_SPREAD, 0.30e-2), "Sweden": (NO_SPREAD, NO_FEE),
    "Switzerland": (4.3e-4, 0.30e-2), "United Kingdom": (7.1e-4, 0.07e-2),
}  # fmt: skip
NAMES = tuple(FUNDS)
NO_FUND = ("Ireland", "New Zealand")
SHORT = {"Austrlia": "Australia", "HongKong": "Hong Kong", "Nethrlnd": "Netherlands",
         "NewZland": "New Zealand", "Singapor": "Singapore", "Swtzrlnd": "Switzerland",
         "UK": "United Kingdom"}  # fmt: skip


class Panel(NamedTuple):
    month: np.ndarray  # year * 12 + month - 1
    dollar: np.ndarray  # by month and country, in the order of NAMES
    local: np.ndarray
    ratio: np.ndarray  # book value over price that may be used to hold that month


def _rows(lines: list[str], title: str, digits: int, column: int) -> dict[int, float]:
    """The first table after `title`, one column. It ends at the first line that is not a row."""
    top = next(i for i, x in enumerate(lines) if x.strip().startswith(title))
    cells = [x.split() for x in lines[top + 1 :]]
    first = next(i for i, c in enumerate(cells) if c and c[0].isdigit() and len(c[0]) == digits)
    out = {}
    for c in cells[first:]:
        if not c or len(c[0]) != digits or not c[0].isdigit():
            break
        value = float(c[column])
        out[int(c[0])] = np.nan if value <= -99 else value / 100
    return out


def parse(name: str, raw: bytes) -> pl.DataFrame:
    """country, date, dollar, local and ratio, the ratio of the row of that year."""
    parts = []
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        for f in sorted(z.namelist()):
            stem = f.rsplit("/")[-1].removesuffix(".Dat")
            if stem == "Malaysia":
                continue
            lines = z.read(f).decode("latin-1").splitlines()
            dollar = _rows(lines, "Value-Weight Dollar", 6, 1)
            local = _rows(lines, "Value-Weight Local", 6, 1)
            ratio = _rows(lines, "Average of Annual Value-Weight", 4, 2)
            if dollar.keys() != local.keys():
                raise ValueError(f"{f}: the months in dollars are not those in local currency")
            parts += [(SHORT.get(stem, stem), date(m // 100, m % 100, 1), dollar[m], local[m],
                       ratio.get(m // 100, np.nan)) for m in dollar]  # fmt: skip
    out = pl.DataFrame(parts, schema=["country", "date", "dollar", "local", "ratio"], orient="row")
    if set(out["country"]) != set(NAMES):
        raise ValueError(f"{name}: these are not the twenty countries")
    return out


def download() -> None:
    out = ROOT / datetime.now(UTC).date().isoformat()
    if out.exists():
        raise FileExistsError(f"{out} exists, and snapshots are never overwritten")
    indices.store(out, SOURCES, {f: get(url) for f, url in SOURCES.items()}, parse)
    print(out, hashlib.sha256((out / "manifest.json").read_bytes()).hexdigest())


def panel(d: pl.DataFrame) -> Panel:
    """Aligned months of every country. The ratio of a row serves from its July to next June."""
    d = d.filter(pl.col("date") < date(SEALED, 1, 1))
    month = np.arange(FIRST * 12, SEALED * 12)
    at = d.select(pl.col("date").dt.year().cast(int) * 12 + pl.col("date").dt.month() - 1)
    i = at.to_series().to_numpy() - FIRST * 12
    j = np.array([NAMES.index(c) for c in d["country"]])
    dollar, local, own = (np.full((len(month), len(NAMES)), np.nan) for _ in range(3))
    dollar[i, j], local[i, j], own[i, j] = d["dollar"], d["local"], d["ratio"]
    ratio = np.full(own.shape, np.nan)
    for t in range(len(month)):
        year = t // 12 - (t % 12 < 6)
        if year >= 0:
            # a country that starts in a year has its row from the first month of that year
            ratio[t] = own[year * 12]
    return Panel(month, dollar, local, ratio)


def load() -> Panel:
    raw = indices.verified(ROOT / FROZEN[0], FROZEN[1])[FILE]
    return panel(parse(FILE, raw))


def past_gain(returns: np.ndarray) -> np.ndarray:
    """Log return of the twelve months before each one, without the last of them."""
    log = np.log1p(returns)
    out = np.full(log.shape, np.nan)
    for t in range(12, len(log)):
        out[t] = log[t - 12 : t - 1].sum(axis=0)
    return out


def third(signal: np.ndarray, live: np.ndarray) -> np.ndarray:
    """Equal weights of the third of the live countries with the highest signal, by month."""
    w = np.zeros(signal.shape)
    for t in np.flatnonzero(live.any(axis=1)):
        k = round(live[t].sum() / 3)
        w[t, np.argsort(np.where(live[t], -signal[t], np.inf), kind="stable")[:k]] = 1 / k
    return w


def books(p: Panel, allowed: np.ndarray | None = None) -> tuple[dict[str, np.ndarray], np.ndarray]:
    """Weights of each book and of the reference, by month held; `allowed` leaves countries out."""
    gain = past_gain(p.dollar)
    live = ~np.isnan(gain) & ~np.isnan(p.ratio)
    if allowed is not None:
        live &= allowed
    w = {"gain": third(gain, live), "value": third(p.ratio, live)}
    w["half"] = (w["gain"] + w["value"]) / 2
    return w, live / np.maximum(live.sum(axis=1), 1)[:, None]


def span(p: Panel, period=CLEAN) -> np.ndarray:
    first, last = (y * 12 + m - 1 for y, m in period)
    return np.flatnonzero((p.month >= first) & (p.month <= last))


def over(w: np.ndarray, equal: np.ndarray, returns: np.ndarray) -> np.ndarray:
    """Return of a book less that of the reference, by month."""
    return ((w - equal) * np.nan_to_num(returns)).sum(axis=1)


def exchanged(w: np.ndarray, equal: np.ndarray, returns: np.ndarray, reps: int, seed: int = 0):
    """Mean gain of the same table of positions given to the countries in a random order."""
    # over all the months at once: the gain of country i with the positions of country j
    table = (w - equal).T @ np.nan_to_num(returns) / len(returns)
    n = len(table)
    order = np.random.default_rng(seed).permuted(np.tile(np.arange(n), (reps, 1)), axis=1)
    return table[np.arange(n), order].sum(axis=1)


def test(w, equal, returns, month, reps: int = REPS, seed: int = 0) -> dict:
    t = bootstrap_test(over(w, equal, returns), month, "two-sided", reps, seed)
    other = exchanged(w, equal, returns, reps, seed)
    swap = float(((np.abs(other) >= abs(t["effect"])).sum() + 1) / (reps + 1))
    return t | {"p_bootstrap": t["p"], "p_exchanged": swap, "p": max(t["p"], swap)}


def traded(w: np.ndarray, returns: np.ndarray) -> np.ndarray:
    """Bought plus sold by month and country, from the weights that the month before left."""
    r = np.nan_to_num(returns)
    left = w[:-1] * (1 + r[:-1])
    return np.abs(w[1:] - left / left.sum(axis=1, keepdims=True))


def costs(w: np.ndarray, equal: np.ndarray, returns: np.ndarray, times: float = 1.0) -> dict:
    """Yearly cost of a book, with each half traded as one; the reference trades for free."""
    side = np.array([s / 2 + COMMISSION for s, _ in FUNDS.values()])
    fee = np.array([f for _, f in FUNDS.values()])
    orders = traded(w, returns).mean(axis=0) * 12
    held = float(((w - equal) @ fee).mean())
    trading = float(orders @ side) * times
    return {"traded": float(orders.sum()), "trading": trading, "fee": held,
            "cost": trading + max(held, 0.0)}  # fmt: skip


def replaced(w: np.ndarray) -> float:
    """Share of a third that is new, by month."""
    return float(np.abs(np.diff(w, axis=0)).sum(axis=1).mean() / 2)


def noise(w: np.ndarray, equal: np.ndarray, returns: np.ndarray, reps: int = REPS) -> dict:
    """Yearly error of the mean gain, by both methods. The gain itself is not returned."""
    g = over(w, equal, returns)
    months = float(g.std(ddof=1) / len(g) ** 0.5 * 12)
    return {"months": months, "exchanged": float(exchanged(w, equal, returns, reps).std() * 12)}


def power() -> dict[str, float]:
    p, rows = load(), []
    i = span(p)
    w, equal = books(p)
    for name, x in w.items():
        e = noise(x[i], equal[i], p.dollar[i])
        error = max(e.values())
        c = costs(x[i], equal[i], p.dollar[i])
        effect = ASSUMED if name == "half" else 2 / 3 * PUBLISHED[name]
        rows.append({
            "book": name, "months": len(i), "replaced": replaced(x[i]) * 100, "traded": c["traded"],
            "trading": c["trading"] * 100, "fee": c["fee"] * 100, "cost": c["cost"] * 100,
            "error_months": e["months"] * 100, "error_exchanged": e["exchanged"] * 100,
            "assumed": effect * 100, "power": chance(effect, error, LEVEL) * 100,
            "half_left": chance(effect * 0.75, error, LEVEL) * 100,
            "42%_left": chance(effect * 0.63, error, LEVEL) * 100,
            "seen_at_80": error * 2.8016 * 100,
        })  # fmt: skip
    factors.show(rows)
    return {r["book"]: r["power"] / 100 for r in rows}


def persistent(rng, keep: float, steps: int, n: int) -> np.ndarray:
    """Scores that know nothing; `keep` is the correlation of each step with the one before."""
    x = rng.normal(size=(steps, n))
    for t in range(1, steps):
        x[t] = keep * x[t - 1] + (1 - keep**2) ** 0.5 * x[t]
    return x


def random_book(rng, keeps: tuple[float, float], month: np.ndarray, live: np.ndarray) -> list:
    """The two thirds of signals that know nothing: one moves every month, the other every July."""
    year = (month - 6) // 12
    monthly = persistent(rng, keeps[0], len(month), live.shape[1])
    yearly = persistent(rng, keeps[1], year[-1] - year[0] + 1, live.shape[1])[year - year[0]]
    return [third(monthly, live), third(yearly, live)]


def calibrate(targets: tuple[float, float], month, live, seed: int = 1, books: int = 40) -> tuple:
    """Persistence of each random signal that replaces the share of its third in `targets`."""
    grid = np.array([0, 0.3, 0.5, 0.6, 0.7, 0.8, 0.85, 0.9, 0.93, 0.95, 0.97, 0.98, 0.99])
    share = []
    for k in grid:
        rng = np.random.default_rng(seed)
        made = [random_book(rng, (k, k), month, live) for _ in range(books)]
        share.append([np.mean([replaced(m[side]) for m in made]) for side in (0, 1)])
    share = np.array(share)
    return tuple(float(np.interp(-targets[s], -share[:, s], grid)) for s in (0, 1))


def validate(p: Panel, count: int = BOOKS, reps: int = 2000) -> dict:
    i = span(p)
    w, equal = books(p)
    live, month, returns = equal[i] > 0, p.month[i], p.dollar[i]
    targets = (replaced(w["gain"][i]), replaced(w["value"][i]))
    keeps = calibrate(targets, month, live)
    rng, tests, shares = np.random.default_rng(2), [], []
    for s in range(count):
        a, b = random_book(rng, keeps, month, live)
        shares.append((replaced(a), replaced(b)))
        tests.append(test((a + b) / 2, equal[i], returns, month, reps, s))
    both, alone, swap = (np.array([t[k] for t in tests]) <= LEVEL
                         for k in ("p", "p_bootstrap", "p_exchanged"))  # fmt: skip
    return {
        "passed": bool(both.mean() <= LIMIT and alone.mean() <= LIMIT_BOOTSTRAP),
        "rejected": float(both.mean()), "bootstrap_alone": float(alone.mean()),
        "exchanged_alone": float(swap.mean()), "keeps": keeps, "targets": targets,
        "replaced": tuple(np.mean(shares, axis=0).tolist()),
        "mean": float(np.mean([t["effect"] for t in tests]) * 12),
        "sd": float(np.std([t["effect"] for t in tests]) * 12),
    }  # fmt: skip


def evaluate(p: Panel, reps: int = REPS) -> dict:
    """The test, the answers, and what is described next to them. Gains by year, not by month."""
    i = span(p)
    w, equal = books(p)
    g = over(w["half"], equal, p.dollar)
    year = p.month // 12

    def boot(values: np.ndarray, months: np.ndarray) -> dict:
        t = bootstrap_test(values, months, "two-sided", reps)
        return {k: t[k] * 12 for k in ("effect", "ci_low", "ci_high")} | {"p": t["p"]}

    t = test(w["half"][i], equal[i], p.dollar[i], p.month[i], reps)
    t = t | {k: t[k] * 12 for k in ("effect", "ci_low", "ci_high")}
    whole = [y for y in np.unique(year[i]) if (year[i] == y).sum() == 12]
    # the sum of its months, over the reference
    years = {str(y): float(g[i][year[i] == y].sum()) for y in np.unique(year[i])}
    without = {}
    for j, country in enumerate(NAMES):
        x, e = books(p, np.arange(len(NAMES)) != j)
        without[country] = float(over(x["half"], e, p.dollar)[i].mean() * 12)
    keep = np.sort(np.argsort(g[i])[:-3])
    best = float(g[i][keep].mean() * 12)
    late = np.zeros(w["half"].shape)
    late[1:] = w["half"][:-1]
    delayed = float(over(late, equal, p.dollar)[i].mean() * 12)
    c = costs(w["half"][i], equal[i], p.dollar[i])
    answers = {
        "exists": bool(t["p"] <= LEVEL and t["effect"] > 0),
        "stable": bool(np.mean([years[str(y)] > 0 for y in whole]) >= 2 / 3),
        "spread": bool(min(without.values()) > 0 and best > 0 and delayed > 0),
        "pays": bool(t["effect"] > c["cost"]),
    }
    old, middle = span(p, STUDY), len(i) // 2
    funds, e = books(p, np.array([n not in NO_FUND for n in NAMES]))
    gains = {k: over(x, equal, p.dollar) for k, x in w.items()}
    copy = {k: float(gains[k][old].mean() * 12) for k in PUBLISHED}
    described = {
        "past gain alone": boot(gains["gain"][i], p.month[i]),
        "book value alone": boot(gains["value"][i], p.month[i]),
        "local currency": boot(over(w["half"], equal, p.local)[i], p.month[i]),
        "first half": boot(g[i][:middle], p.month[i][:middle]),
        "second half": boot(g[i][middle:], p.month[i][middle:]),
        "countries with a fund": boot(over(funds["half"], e, p.dollar)[i], p.month[i]),
        **{f"1978-2011, {k}": boot(x[old], p.month[old]) for k, x in gains.items()},
    }
    return t | {
        "answers": answers, "all": all(answers.values()), "cost": c, "years": years,
        "without": without, "without_3_best_months": best, "a_month_later": delayed,
        "good_copy": all(copy[k] >= PUBLISHED[k] / 2 for k in PUBLISHED), "described": described,
    }  # fmt: skip


def quality() -> None:
    raw = indices.verified(ROOT / FROZEN[0], FROZEN[1])[FILE]
    d = parse(FILE, raw).filter(pl.col("date") < date(SEALED, 1, 1))
    rows = []
    for c in NAMES:
        x = d.filter(pl.col("country") == c)
        ratio = x.group_by(year=pl.col("date").dt.year()).agg(pl.first("ratio")).sort("year")
        steps = x["date"].dt.year().cast(int) * 12 + x["date"].dt.month()
        rows.append({
            "country": c, "first": f"{x['date'][0]:%Y-%m}", "last": f"{x['date'][-1]:%Y-%m}",
            "skipped": int((steps.diff().drop_nulls() != 1).sum()),
            "missing": sum(int(x[k].is_nan().sum()) for k in ("dollar", "local", "ratio")),
            "repeated": int((x["local"].diff().drop_nulls() == 0).sum()),
            "ratio_min": ratio["ratio"].min(), "ratio_max": ratio["ratio"].max(),
        })  # fmt: skip
    factors.show(rows)
    # the date of a ratio: its change against the market of the year of its label and the one before
    year = d.group_by("country", year=pl.col("date").dt.year(), maintain_order=True).agg(
        pl.first("ratio"), market=pl.col("local").log1p().sum()
    )
    year = year.with_columns(
        change=pl.col("ratio").log().diff().over("country"),
        before=pl.col("market").shift(1).over("country"),
    ).drop_nulls()
    print(year.select(pl.len(), label_year=pl.corr("change", "market"),
                      year_before=pl.corr("change", "before")))  # fmt: skip
    p = load()
    n = (books(p)[1] > 0).sum(axis=1)
    for name, period in (("1978-2011", STUDY), ("2011-2020", CLEAN)):
        i = span(p, period)
        print(name, len(i), "months, countries with both signals:", n[i].min(), "to", n[i].max())


def h31() -> None:
    p = load()
    config = {"period": CLEAN, "level": LEVEL, "copy": FROZEN, "book": "half"}
    if sys.argv[1] == "random":
        out = validate(p)
        registry.log("validation", "H31.random", config | {"books": BOOKS, "limit": LIMIT}, out)
        print(out)
        return
    records = registry.records()
    last = [r["results"] for r in records if r["hypothesis"] == "H31.random"]
    if not last or not last[-1]["passed"]:
        raise SystemExit("the validation on random books did not pass")
    if any(r["hypothesis"] == "H31" for r in records):
        raise SystemExit("H31 has already run")
    out = evaluate(p)
    registry.log("map", "H31", config | {"reps": REPS}, out)
    for k, v in out.items():
        if isinstance(v, dict):
            print(k)
            for name, x in v.items():
                print(f"  {name:28}", x)
        else:
            print(k, v)


COMMANDS = {"download": download, "quality": quality, "power": power, "random": h31, "H31": h31}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in COMMANDS:
        sys.exit(__doc__)
    COMMANDS[sys.argv[1]]()
