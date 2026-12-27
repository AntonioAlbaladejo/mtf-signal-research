"""Published effects in stocks after their publication, buying only the good group (PROTOCOL §21).

    uv run python -m src.factors download    # a dated copy of the French library files
    uv run python -m src.factors quality     # coverage, missing months and companies, no returns
    uv run python -m src.factors costs       # yearly cost of each signal and of the book
    uv run python -m src.factors power       # chance of finding the assumed effect, 1 min
    uv run python -m src.factors strategy    # chance that a strategy abroad meets it all, 20 s

Every gain is a difference between portfolios: the level of a market is never returned nor printed.
No command prints the mean of a signal after its publication. Neither the files nor any series from
them may be redistributed.
Output: data/factors/<YYYY-MM-DD>/, the files as published plus manifest.json.
"""

import hashlib
import io
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime
from typing import NamedTuple

import numpy as np
import polars as pl

from src import indices
from src.binance import get
from src.cells import chance
from src.data import DATA
from src.stats import N, block_bootstrap, bootstrap_test, expected_max, max_drawdown, psr_z

ROOT = DATA / "factors"
FROZEN = ("2026-12-26", "824bb01b040b30aabfcbd6ea4dda7e8313b934d534cdfc41724c15e3bd9af3f9")
SEALED = date(2024, 1, 1)
START = date(1963, 7, 1)
BOOK = date(1994, 1, 1)  # the first month with two published signals
ABROAD = date(1991, 1, 1)
SIZES = (3, 4, 5)  # the largest fifths of size


class Signal(NamedTuple):
    file: str  # in the library, for the United States
    good: int  # position of the good group among those of a size: 0 the lowest, -1 the highest
    sample: tuple[date, date]  # of its study, end excluded
    counts_from: int  # January of this year
    turnover: float  # share of each side replaced in a month (Novy-Marx and Velikov, Table 3)
    abroad: str | None = None  # the end of the file name in the other regions


SIGNALS = {
    "value": Signal("25_Portfolios_5x5", -1, (START, date(1991, 1, 1)), 1993, 0.0291, "BE-ME"),
    "momentum": Signal("25_Portfolios_ME_Prior_12_2", -1, (date(1965, 1, 1), date(1990, 1, 1)),
                       1994, 0.345, "Prior_12_2"),
    "accruals": Signal("25_Portfolios_ME_AC_5x5", 0, (START, date(1992, 1, 1)), 1997, 0.0574),
    "volatility": Signal("25_Portfolios_ME_VAR_5x5", 0, (START, date(2001, 1, 1)), 2007, 0.246),
    "issuance": Signal("25_Portfolios_ME_NI_5x5", 0, (date(1970, 1, 1), date(2004, 1, 1)),
                       2009, 0.144),
    "investment": Signal("25_Portfolios_ME_INV_5x5", 0, (date(1968, 7, 1), date(2003, 7, 1)),
                         2009, 0.0637, "INV"),
    "profitability": Signal("25_Portfolios_ME_OP_5x5", -1, (START, date(2011, 1, 1)),
                            2014, 0.0196, "OP"),
}  # fmt: skip
REGIONS = ("Europe", "Japan", "Asia_Pacific_ex_Japan")
FOUR = tuple(s for s, x in SIGNALS.items() if x.abroad)
MARKETS = {"us": "F-F_Research_Data_Factors"} | {r: f"{r}_3_Factors" for r in REGIONS}
FILES = (*(x.file for x in SIGNALS.values()), *MARKETS.values(),
         *(f"{r}_25_Portfolios_ME_{SIGNALS[s].abroad}" for r in REGIONS for s in FOUR))  # fmt: skip
SOURCES = {f: indices.LIBRARY.format(f) for f in FILES}

ROUND_TRIP = 26e-4  # companies over 2 billion, the highest of its range (DATA §22)
FEE = (0.20 - 0.07) / 100 / 12  # a fund of one signal over an ordinary one, a month (DATA §23)
LEVEL = 0.05 / 4
TRIAL = 10
REPS, SIMULATED = 10_000, 1000
SHARES = {"two thirds": 2 / 3, "42 %": 0.42, "all": 1.0, "nothing": 0.0}


def section(raw: bytes, title: str, digits: int = 6) -> tuple[list[str], list[list[str]]]:
    """Column names and rows of the table under `title`; without one, the first table. Dates have 6
    digits in monthly tables and 8 in daily ones."""
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        (name,) = z.namelist()
        lines = [x.strip() for x in z.read(name).decode("latin-1").splitlines()]
    top = next(i for i, x in enumerate(lines) if title in x)
    start = next(i for i in range(top, len(lines)) if lines[i].startswith(","))
    rows = []
    for x in lines[start + 1 :]:
        cells = [c.strip() for c in x.split(",")]
        if len(cells[0]) != digits or not cells[0].isdigit():
            break
        rows.append(cells)
    return [c.strip() for c in lines[start].split(",")[1:]], rows


def parse(name: str, raw: bytes, title: str = "Average Value Weighted Returns -- Monthly"):
    """date and one column per portfolio, "1_1" the smallest size and the lowest signal, or date and
    `market`. Fractions; the codes of a missing month become nulls."""
    market = name in MARKETS.values()
    names, rows = section(raw, "" if market else title)
    values = np.array([[float(c) for c in r[1:]] for r in rows])
    values = np.where(np.isin(values, (*indices.MISSING, -99.0, -999.99)), np.nan, values / 100)
    dates = [date(int(r[0][:4]), int(r[0][4:]), 1) for r in rows]
    if market:
        total = values[:, names.index("Mkt-RF")] + values[:, names.index("RF")]
        columns = {"market": total}
    else:
        groups = len(names) // 5
        if len(names) != 5 * groups or groups not in (5, 7):
            raise ValueError(f"{name}: {len(names)} portfolios")
        columns = {f"{i // groups + 1}_{i % groups + 1}": values[:, i] for i in range(len(names))}
    return pl.DataFrame({"date": dates} | columns).with_columns(pl.exclude("date").fill_nan(None))


def download() -> None:
    out = ROOT / datetime.now(UTC).date().isoformat()
    if out.exists():
        raise FileExistsError(f"{out} exists, and snapshots are never overwritten")
    with ThreadPoolExecutor(4) as pool:
        raws = dict(zip(SOURCES, pool.map(get, SOURCES.values()), strict=True))
    indices.store(out, SOURCES, raws, parse)
    print(out, hashlib.sha256((out / "manifest.json").read_bytes()).hexdigest())


def _raws() -> dict[str, bytes]:
    return indices.verified(ROOT / FROZEN[0], FROZEN[1])


def difference(
    portfolios: pl.DataFrame, market: pl.DataFrame, good: int, sizes: tuple[int, ...] = SIZES
) -> pl.DataFrame:
    """date, `groups`: the good group less all the groups of its size, and `market`: less the whole
    market. Mean of those fifths of size; null if any of their portfolios is missing."""
    parts = [[c for c in portfolios.columns if c.startswith(f"{s}_")] for s in sizes]
    own = pl.sum_horizontal(*(pl.col(g[good]) for g in parts), ignore_nulls=False) / len(parts)
    every = pl.sum_horizontal(
        *(pl.sum_horizontal(g, ignore_nulls=False) / len(g) for g in parts), ignore_nulls=False
    ) / len(parts)  # fmt: skip
    return portfolios.join(market, on="date", how="left").select(
        "date", groups=own - every, market=own - pl.col("market")
    )


def _differences(region: str = "us", sizes: tuple[int, ...] = SIZES) -> pl.DataFrame:
    """date, signal, groups and market, sealed months included. Only guarded functions call it."""
    raws = _raws()
    market = parse(MARKETS[region], raws[MARKETS[region]])
    out = []
    for s, x in SIGNALS.items():
        if region == "us" or x.abroad:
            name = x.file if region == "us" else f"{region}_25_Portfolios_ME_{x.abroad}"
            d = difference(parse(name, raws[name]), market, x.good, sizes)
            out.append(d.select("date", pl.lit(s).alias("signal"), "groups", "market"))
    return pl.concat(out).filter(pl.col("date") >= START)


def load(region: str = "us", end: date = SEALED, sizes: tuple[int, ...] = SIZES) -> pl.DataFrame:
    """date, signal, groups and market of the United States before `end`. The other regions and
    everything from SEALED on are refused, whatever the caller asks for (PROTOCOL §21)."""
    if region != "us" or end > SEALED:
        raise PermissionError(f"sealed: every region but the United States, and from {SEALED} on")
    return _differences(sizes=sizes).filter(pl.col("date") < end)


def noise(region: str = "us") -> pl.DataFrame:
    """The same without the mean of each signal, taken away over the months a test would read: from
    its publication in the United States, and from 1991 elsewhere."""
    d = load() if region == "us" else _differences(region).filter(pl.col("date") < SEALED)
    first = {s: date(x.counts_from, 1, 1) if region == "us" else ABROAD for s, x in SIGNALS.items()}
    return d.filter(
        pl.col("date") >= pl.col("signal").replace_strict(first, return_dtype=pl.Date)
    ).with_columns(pl.col(c) - pl.col(c).mean().over("signal") for c in ("groups", "market"))


def published() -> dict[str, float]:
    """Mean monthly gain of each signal during the sample of its own study."""
    d = load()
    return {
        s: d.filter(pl.col("signal") == s, pl.col("date").is_between(*x.sample, closed="left"))[
            "groups"
        ].mean()
        for s, x in SIGNALS.items()
    }


def weights() -> dict[str, float]:
    """Inverse of the deviation of each signal before it starts to count."""
    d = load()
    return {
        s: 1 / d.filter(pl.col("signal") == s, pl.col("date") < date(x.counts_from, 1, 1))[
            "groups"
        ].std()
        for s, x in SIGNALS.items()
    }  # fmt: skip


def costs(round_trip: float = ROUND_TRIP) -> dict[str, float]:
    """Monthly cost of owning each good group through funds, the dearer of the two ways."""
    return {s: x.turnover * round_trip + FEE for s, x in SIGNALS.items()}


def combine(x: np.ndarray, w: np.ndarray) -> np.ndarray:
    """Weighted mean of each row over the columns that have a value in it."""
    w = np.where(np.isnan(x), 0, w)
    return np.nansum(x * w, axis=1) / w.sum(axis=1)


def wide(d: pl.DataFrame, column: str) -> tuple[list[date], np.ndarray]:
    p = d.pivot("signal", index="date", values=column).sort("date")
    return p["date"].to_list(), p.select([s for s in SIGNALS if s in p.columns]).to_numpy()


def quarter(d: date) -> int:
    return d.year * 4 + (d.month - 1) // 3


def error(x: np.ndarray, dates: list[date]) -> float:
    """Standard error of a mean, the larger by months or by quarters."""
    blocks = (dates, [quarter(d) for d in dates])
    return max(float(block_bootstrap(x, b, REPS).std()) for b in blocks)


def flipped(quarters: np.ndarray, rng) -> np.ndarray:
    """One random sign per quarter, for all the signals at once: the noise keeps its size, its
    clusters and what the signals share. It loses its asymmetry."""
    _, k = np.unique(quarters, return_inverse=True)
    return rng.choice([-1.0, 1.0], k.max() + 1)[k][:, None]


def positive_years(x: np.ndarray, years: np.ndarray) -> bool:
    means = [x[years == y].mean() for y in np.unique(years)]
    return sum(m > 0 for m in means) >= len(means) * 2 / 3


def test(book, dates: list[date], reps: int = 2000, seed: int = 0) -> dict:
    """Two-sided bootstrap by months and by quarters: the one with the larger p-value."""
    blocks = (dates, [quarter(d) for d in dates])
    both = [bootstrap_test(book, b, "two-sided", reps, seed) for b in blocks]
    return max(both, key=lambda t: (t["p"], t["ci_high"] - t["ci_low"]))


def answers(x, m, w, cost, dates, seed: int = 0, reps: int = 2000) -> dict[str, bool]:
    """The answers of the map for the book (PROTOCOL §21), alone in its entry. `x` and `m` are the
    gains over the groups and over the market, `cost` that of each signal."""
    book, price = combine(x, w), combine(np.where(np.isnan(x), np.nan, cost), w).mean()
    years = np.array([d.year for d in dates])
    return {
        "found": test(book, dates, reps, seed)["p"] < LEVEL and book.mean() > 0,
        "years": positive_years(book, years),
        "signals": (np.nanmean(x, axis=0) > 0).sum() >= x.shape[1] * 2 / 3,
        "pays": book.mean() > price,
        "over_market": combine(m, w).mean() > price,
    }


def share_met(rows: list[dict[str, bool]]) -> dict[str, float]:
    met = pl.DataFrame([{k: bool(v) for k, v in r.items()} for r in rows])
    return {c: met[c].mean() for c in met.columns} | {
        "all": met.select(pl.all_horizontal(pl.all()).mean()).item()
    }


def show(rows: list[dict]) -> None:
    with pl.Config(tbl_rows=-1, tbl_cols=-1, tbl_width_chars=200, float_precision=2,
                   tbl_hide_dataframe_shape=True, tbl_hide_column_data_types=True):  # fmt: skip
        print(pl.DataFrame(rows))


def book_of(per_signal: dict[str, float], dates: list[date], live: np.ndarray) -> float:
    """Mean over the months of the weighted value of the signals that count in each."""
    w = np.array(list(weights().values()))
    return float(combine(np.where(live, list(per_signal.values()), np.nan), w).mean())


def us() -> tuple[list[date], np.ndarray, np.ndarray]:
    """Months of the book and its noise over the groups and over the market."""
    d = noise().filter(pl.col("date") >= BOOK)
    dates, x = wide(d, "groups")
    return dates, x, wide(d, "market")[1]


def costs_report() -> None:
    dates, x, _ = us()
    live, w = ~np.isnan(x), np.array(list(weights().values()))
    year = 12e4
    trading = {s: v.turnover * ROUND_TRIP for s, v in SIGNALS.items()}
    rows = [
        {"signal": s, "turnover_a_month": v.turnover, "shares_bp_a_year": trading[s] * year,
         "fund_bp_a_year": costs()[s] * year, "weight_since_2014": w[i] / w.sum()}
        for i, (s, v) in enumerate(SIGNALS.items())
    ]  # fmt: skip
    rows.append({"signal": "together", "shares_bp_a_year": book_of(trading, dates, live) * year,
                 "fund_bp_a_year": book_of(costs(), dates, live) * year})  # fmt: skip
    show(rows)


def power() -> None:
    size, assumed = 1e4, published()
    dates, x, m = us()
    live, w = ~np.isnan(x), np.array(list(weights().values()))
    rows = []
    for i, s in enumerate((*SIGNALS, "together", "together, over the market")):
        if i < len(SIGNALS):
            d = noise().filter(pl.col("signal") == s)
            values, when = d["groups"].to_numpy(), d["date"].to_list()
            full, cost = assumed[s], costs()[s]
        else:
            values, when = combine(x if i == len(SIGNALS) else m, w), dates
            full, cost = book_of(assumed, dates, live), book_of(costs(), dates, live)
        e = error(values - values.mean(), when)
        rows.append({
            "cell": s, "months": len(when), "study": full * size, "assumed": full * size * 2 / 3,
            "error": e * size, "seen_at_80": (N.inv_cdf(1 - LEVEL / 2) + N.inv_cdf(0.8)) * e * size,
            "power": chance(full * 2 / 3, e, LEVEL), "power_42": chance(full * 0.42, e, LEVEL),
            "cost": cost * size,
        })  # fmt: skip
    show(rows)
    cost, gain = (np.array(list(v.values())) for v in (costs(), assumed))
    q = np.array([quarter(d) for d in dates])
    rows = []
    for name, share in SHARES.items():
        rng, sims = np.random.default_rng(210), []
        for i in range(SIMULATED):
            sign = flipped(q, rng)
            sims.append(
                answers(x * sign + share * gain, m * sign + share * gain, w, cost, dates, i)
            )
        rows.append({"remains": name} | share_met(sims))
    show(rows)


def trailing(x: np.ndarray, dates: list[date], first: int = 36) -> np.ndarray:
    """Weights of each month: the inverse of the deviation before its January, equal until `first`
    months have passed. The position of a month never depends on that month or on later ones."""
    out = np.ones_like(x)
    for i, d in enumerate(dates):
        k = i - d.month + 1  # January
        if k >= first:
            out[i] = 1 / np.nanstd(x[:k], axis=0)
    return out


def abroad() -> tuple[list[date], np.ndarray, np.ndarray]:
    """Noise of the twelve pairs, by region and then by signal, over the groups and the market."""
    parts = [noise(r) for r in REGIONS]
    dates = wide(parts[0], "groups")[0]
    both = [np.hstack([wide(p, c)[1] for p in parts]) for c in ("groups", "market")]
    if any(wide(p, "groups")[0] != dates for p in parts) or np.isnan(both).any():
        raise ValueError("the regions do not share their months")
    return dates, *both


def criteria(x, m, w, cost, dates, seed: int = 0) -> dict[str, bool]:
    """Every criterion of the strategy (PROTOCOL §21) on gains before costs of the twelve pairs."""
    net = x - cost
    book, years = combine(net, w), np.array([d.year for d in dates])
    pairs = [(r, s) for r in REGIONS for s in FOUR]
    without = [combine(net[:, k], w[:, k]).mean()
               for i, names in ((0, REGIONS), (1, FOUR)) for n in names
               for k in [[p[i] != n for p in pairs]]]  # fmt: skip
    after = np.array([[y >= SIGNALS[s].counts_from for _, s in pairs] for y in years])
    some = after.any(axis=1)
    return {
        "deflated": N.cdf(psr_z(book) - expected_max(TRIAL)) > 0.95,
        "bootstrap": bootstrap_test(book, [quarter(d) for d in dates], reps=1000, seed=seed)["p"]
        < 0.05,
        "years": positive_years(book, years),
        "without_each": min(without) > 0,
        "best_months": np.sort(book)[:-3].sum() > 0,
        "costs": combine(x - 1.5 * cost, w).mean() > 0,
        "over_market": combine(m - cost, w).mean() > 0,
        "after_publication": combine(np.where(after, net, np.nan)[some], w[some]).mean() > 0,
        "drawdown": max_drawdown(book) <= book.std(ddof=1) * len(book) ** 0.5,
    }


def strategy() -> None:
    dates, x, m = abroad()
    w, q = trailing(x, dates), np.array([quarter(d) for d in dates])
    paid, price = published(), costs(2 * ROUND_TRIP)
    gain, cost = (np.array([v[s] for _ in REGIONS for s in FOUR]) for v in (paid, price))
    size = 1e4
    rows = []
    for name, share in {"two thirds": 2 / 3, "two thirds, twice": 4 / 9, "42 %": 0.42,
                        "nothing": 0.0}.items():  # fmt: skip
        rng, sims = np.random.default_rng(211), []
        for i in range(SIMULATED):
            sign = flipped(q, rng)
            sims.append(
                criteria(x * sign + share * gain, m * sign + share * gain, w, cost, dates, i)
            )
        net = combine(np.broadcast_to(share * gain - cost, x.shape), w).mean() * size
        rows.append({"remains": name, "net_bp_a_month": net} | share_met(sims))
    show(rows)
    book, over = combine(x, w), combine(m, w)
    print("months", len(dates), "error in bp a month over the groups",
          round(error(book - book.mean(), dates) * size, 2), "and over the market",
          round(error(over - over.mean(), dates) * size, 2))  # fmt: skip


def quality() -> None:
    """Rows, dates and gaps of each file, and the fewest companies in a portfolio that is read."""
    rows = []
    for name, raw in _raws().items():
        d = parse(name, raw)
        months = d["date"].dt.year() * 12 + d["date"].dt.month()
        skipped = int((months.diff().drop_nulls() != 1).sum())
        row = {"file": name, "first": f"{d['date'][0]:%Y-%m}", "last": f"{d['date'][-1]:%Y-%m}",
               "months": d.height, "skipped": skipped}  # fmt: skip
        used = d.filter(pl.col("date") >= START)
        if name in MARKETS.values():
            row["missing"] = used["market"].null_count()
        else:
            big = [c for c in d.columns if c[0] in "345"]
            row["missing"] = used.filter(pl.any_horizontal(pl.col(big).is_null())).height
            firms = parse(name, raw, "Number of Firms in Portfolios")
            firms = firms.filter(pl.col("date").is_between(BOOK, SEALED, closed="left"))
            row["fewest_companies"] = round(firms.select(pl.min_horizontal(big).min()).item() * 100)
        rows.append(row)
    show(rows)


COMMANDS = {"download": download, "quality": quality, "costs": costs_report, "power": power,
            "strategy": strategy}  # fmt: skip

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in COMMANDS:
        sys.exit(__doc__)
    COMMANDS[sys.argv[1]]()
