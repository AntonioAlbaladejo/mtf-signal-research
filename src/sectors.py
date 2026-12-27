"""Following the trend of each US stock sector (PROTOCOL §26, DATA §28). Not registered.

    uv run python -m src.sectors download    # a dated copy of the three files
    uv run python -m src.sectors quality     # coverage, no returns
    uv run python -m src.sectors power       # exposure, costs, assumed effect and power, 1 min
    uv run python -m src.sectors bias        # which side the reference favours, made-up markets
    uv run python -m src.sectors costs       # cost by size of the account, 2000-2023
    uv run python -m src.sectors strategy    # chance that the strategy meets every criterion

No gain of the rule is computed or printed by these commands: noise comes from positions moved at
random in time. Neither the files nor any series from them may be redistributed.
Output: data/sectors/<YYYY-MM-DD>/, the files as published plus manifest.json.
"""

import hashlib
import sys
from datetime import UTC, date, datetime
from functools import cache
from typing import NamedTuple

import numpy as np
import polars as pl

from src import factors, indices
from src.binance import get
from src.cells import chance
from src.data import DATA
from src.stats import N, bootstrap_test, expected_max, fdr, max_drawdown, psr_z

ROOT = DATA / "sectors"
FROZEN = ("2026-12-27", "1cb3fbb9907a96fcd852db8cd80495c5da903089a7aad1c265282e407f18e8b6")
MAP_END = date(2000, 1, 1)  # the first day that load() does not return
SEALED = date(2024, 1, 1)  # the first day that nothing returns
FILES = {49: "49_Industry_Portfolios_daily", 12: "12_Industry_Portfolios_daily"}
RATE = indices.US
SOURCES = {f: indices.LIBRARY.format(f) for f in (*FILES.values(), RATE)}

FAST, SLOW, WIDTH, WARM = 20, 40, 2 * 1.4, 60
VOL_DAYS, TARGET, RESIZE = 14, 0.015, 0.10
LAG = 2  # decided at the close of t, traded at that of t + 1, so it earns from t + 2
FAR = 252  # the shortest displacement
SPREAD, COMMISSION, MINIMUM = 15.9e-4, 5e-4, 1.25  # the last one in euros an order
ONE_WAY = SPREAD / 2 + COMMISSION

PUBLISHED = 1.37 * 0.092 - 0.77 * 0.70 * 0.170  # a year, over the same average exposure
# The study divides the whole return by the volatility, without taking away the short rate, so the
# money out of the market already earned it. 3.1 % a year, the mean of 1926-2023.
CORRECTED = PUBLISHED - (1 - 0.77) * 0.031
SHARPE = 0.5
LATER = PUBLISHED * 4.0 / 10.9  # what was left of the published advantage in 2005-2024
MIN_POWER, REPS, MAPS = 0.8, 10_000, 2000
LIMIT, LIMIT_BOOTSTRAP = 0.058, 0.12
TRIAL, MAX_DRAWDOWN = 10, 0.30


class Cell(NamedTuple):
    sectors: int
    first: int  # years, both included
    last: int = 1999


CELLS = {"49": Cell(49, 1927), "12": Cell(12, 1927), "49 late": Cell(49, 1963),
         "12 late": Cell(12, 1963)}  # fmt: skip
LEVEL = 0.05 / len(CELLS)
STRATEGY = Cell(12, 2000, 2023)


def parse(name: str, raw: bytes) -> pl.DataFrame:
    """date and one column per sector, or date, mkt_rf and rf. Fractions; missing codes as nulls."""
    if name == RATE:
        return indices.parse_library(raw)
    names, rows = factors.section(raw, "Average Value Weighted Returns -- Daily", 8)
    if len(names) != next(k for k, f in FILES.items() if f == name):
        raise ValueError(f"{name}: {len(names)} sectors")
    values = np.array([[float(c) for c in r[1:]] for r in rows])
    values = np.where(np.isin(values, (*indices.MISSING, -999.99)), np.nan, values / 100)
    dates = [datetime.strptime(r[0], "%Y%m%d").date() for r in rows]
    columns = {n: values[:, i] for i, n in enumerate(names)}
    return pl.DataFrame({"date": dates} | columns).with_columns(pl.exclude("date").fill_nan(None))


def download() -> None:
    out = ROOT / datetime.now(UTC).date().isoformat()
    if out.exists():
        raise FileExistsError(f"{out} exists, and snapshots are never overwritten")
    indices.store(out, SOURCES, {f: get(url) for f, url in SOURCES.items()}, parse)
    print(out, hashlib.sha256((out / "manifest.json").read_bytes()).hexdigest())


class Panel(NamedTuple):
    dates: np.ndarray  # datetime64[D]
    names: list[str]
    total: np.ndarray  # daily return by session and sector, NaN where there is none
    rf: np.ndarray


def _read(sectors: int, end: date) -> Panel:
    """Unguarded up to `end`: past MAP_END, no gain may come out of what calls it."""
    raws = indices.verified(ROOT / FROZEN[0], FROZEN[1])
    file = FILES[sectors]
    d = parse(file, raws[file]).join(parse(RATE, raws[RATE]), on="date", how="left")
    d = d.sort("date").filter(pl.col("date") < min(end, SEALED))
    x = d.drop("date", "mkt_rf", "rf")
    if d["rf"].null_count():
        raise ValueError("a session without the short rate")
    return Panel(d["date"].to_numpy(), x.columns, x.to_numpy().astype(float), d["rf"].to_numpy())


def load(sectors: int) -> Panel:
    """What the map reads: nothing from MAP_END on."""
    return _read(sectors, MAP_END)


def highest(x: np.ndarray, n: int) -> np.ndarray:
    """Maximum of the last `n` rows; NaN until there are n."""
    out, width = x, 1
    while width < n:  # each pass joins two windows that overlap or touch
        step = min(width, n - width)
        out, width = np.maximum(out[step:], out[:-step]), width + step
    return np.concatenate([np.full((n - 1, *x.shape[1:]), np.nan), out])


def mean_of(x: np.ndarray, n: int) -> np.ndarray:
    total = np.cumsum(np.concatenate([np.zeros((1, *x.shape[1:])), x]), axis=0)
    return np.concatenate([np.full((n - 1, *x.shape[1:]), np.nan), (total[n:] - total[:-n]) / n])


def average(x: np.ndarray, n: int) -> np.ndarray:
    """Exponential average with weight 2 / (n + 1), from the first row."""
    out, k = np.empty_like(x), 2 / (n + 1)
    out[0] = x[0]
    for t in range(1, len(x)):
        out[t] = k * x[t] + (1 - k) * out[t - 1]
    return out


def rule(total: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Position held after deciding at each close, what is traded, and the number of orders.

    `total` has sessions first and sectors last; whatever is between them is another market.
    """
    have = ~np.isnan(total)
    r = np.where(have, total, 0)
    price = np.cumprod(1 + r, axis=0)
    move = np.abs(np.diff(price, axis=0, prepend=price[:1]))
    up = np.minimum(highest(price, FAST), average(price, FAST) + WIDTH * mean_of(move, FAST))
    low = np.maximum(-highest(-price, SLOW), average(price, SLOW) - WIDTH * mean_of(move, SLOW))
    centre = mean_of(r, VOL_DAYS)
    variance = (mean_of(r**2, VOL_DAYS) - centre**2) * VOL_DAYS / (VOL_DAYS - 1)
    vol = np.sqrt(np.maximum(variance, 1e-8))  # a price that does not move would ask for no limit
    size = TARGET / np.maximum(have.sum(axis=-1, keepdims=True), 1) / vol
    ready = mean_of(have.astype(float), WARM) > 1 - 1e-9
    inside, stop = np.zeros(r.shape[1:], bool), np.full(r.shape[1:], np.nan)
    held = np.zeros(r.shape[1:])
    out, traded, orders = np.zeros_like(r), np.zeros_like(r), np.zeros(r.shape, bool)
    for t in range(1, len(r)):
        held = held * (1 + r[t])
        enter = ~inside & (price[t] >= up[t - 1]) & ready[t]
        leave = inside & ((price[t] < stop) | ~have[t])
        inside = (inside | enter) & ~leave
        stop = np.where(enter, low[t], np.fmax(stop, low[t]))
        goal = np.where(inside, size[t], 0)
        goal = goal / np.maximum(goal.sum(axis=-1, keepdims=True), 1)
        new = np.where(np.abs(held - goal) > RESIZE * goal, goal, held)
        new = np.where(new.sum(axis=-1, keepdims=True) > 1, goal, new)
        out[t], traded[t], orders[t] = new, np.abs(new - held), new != held
        held = new
    return out, traded, orders


class Study(NamedTuple):
    """A period. `position` is already lagged and is less its average while the sector exists, so
    the gain of the rule over that average is the sum of position x excess."""

    dates: np.ndarray
    position: np.ndarray
    average: np.ndarray
    excess: np.ndarray  # over the short rate, 0 where there is no return
    traded: np.ndarray
    years: float


def years_of(dates: np.ndarray) -> np.ndarray:
    return dates.astype("datetime64[Y]").astype(int) + 1970


def months_of(dates: np.ndarray) -> np.ndarray:
    m = dates.astype("datetime64[M]").astype(int)
    return m - m.min()


def study(p: Panel, cell: Cell, held=None, lag: int = LAG) -> Study:
    held, traded = (held or rule(p.total))[:2]
    y = years_of(p.dates)
    at = np.flatnonzero((y >= cell.first) & (y <= cell.last))
    if not len(at) or at[0] < lag or y[at[-1]] != cell.last:
        raise ValueError("the period is not in the data")
    have = ~np.isnan(p.total[at])
    excess = np.nan_to_num(p.total[at] - p.rf[at].reshape(-1, *[1] * (p.total.ndim - 1)))
    position = np.where(have, held[at - lag], 0)
    average = position.sum(axis=0) / have.sum(axis=0)
    years = cell.last - cell.first + 1
    centred = np.where(have, position - average, 0)
    return Study(p.dates[at], centred, average, excess, traded[at - lag], years)


def displaced(s: Study) -> np.ndarray:
    """Yearly gain for each displacement of FAR sessions or more, both ways, end to end."""
    n = len(s.dates)
    a, w = (np.fft.rfft(x, axis=0) for x in (s.excess, s.position))
    moved = np.fft.irfft((a * w.conj()).sum(axis=-1), n, axis=0)
    return moved[FAR : n - FAR + 1] / s.years


def bootstrap_p(daily: np.ndarray, months: np.ndarray, reps: int, seed: int = 0) -> np.ndarray:
    """Two-sided p-value of the mean of each column, as stats.bootstrap_test on months."""
    count = months.max() + 1
    sums = np.zeros((count, daily.shape[1]))
    np.add.at(sums, months, daily)
    size = np.bincount(months)
    draws = np.random.default_rng(seed).multinomial(count, np.full(count, 1 / count), reps)
    mean = daily.mean(axis=0)
    boot = draws @ sums / (draws @ size)[:, None]
    return ((np.abs(boot - mean) >= np.abs(mean)).sum(axis=0) + 1) / (reps + 1)


def month_error(daily: np.ndarray, months: np.ndarray, years: float) -> np.ndarray:
    """Error of the yearly gain of each column when whole months are resampled."""
    sums = np.zeros((months.max() + 1, daily.shape[1]))
    np.add.at(sums, months, daily - daily.mean(axis=0))
    return np.sqrt((sums**2).sum(axis=0)) / years


def moved(s: Study, count: int, seed: int) -> list[int]:
    n = len(s.dates)
    return np.random.default_rng(seed).integers(FAR, n - FAR + 1, count).tolist()


def noise(s: Study, count: int = 300, seed: int = 0) -> tuple[float, float, float]:
    """Yearly volatility of the gain and its two errors, on displaced positions only."""
    daily = np.stack([(np.roll(s.position, k, axis=0) * s.excess).sum(axis=1)
                      for k in moved(s, count, seed)], axis=1)  # fmt: skip
    vol = float(daily.std(axis=0).mean() * (len(daily) / s.years) ** 0.5)
    return (
        vol,
        float(displaced(s).std()),
        float(month_error(daily, months_of(s.dates), s.years).mean()),
    )


def assumed(vol: float) -> float:
    return min(PUBLISHED * 2 / 3, SHARPE * vol)


def answers(s: Study, effect: float, cost: float, count: int = 500, seed: int = 1) -> dict:
    """Share of displaced books with a planted effect that give each answer of the map.

    The effect is spread evenly over days and sectors, and trading later keeps all of it.
    """
    year, months = years_of(s.dates), months_of(s.dates)
    error, late = displaced(s).std(), year >= 1963
    plant = effect * s.years / s.excess.size
    met = {k: [] for k in ("exists", "years", "sectors", "since_1963", "later", "pays")}
    daily = []
    for k in moved(s, count, seed):
        g = np.roll(s.position, k, axis=0) * s.excess + plant
        later = (np.roll(s.position, k + 1, axis=0) * s.excess + plant).sum()
        book, gain = g.sum(axis=1), g.sum()
        daily.append(book)
        by_year = np.bincount(year - year[0], book)
        met["years"].append((by_year > 0).mean() >= 2 / 3)
        met["sectors"].append((g.sum(axis=0) > 0).mean() >= 2 / 3)
        met["since_1963"].append(book[late].sum() > 0)
        met["later"].append(later > 0 and later >= gain / 2)
        met["pays"].append(gain / s.years > cost)
    daily = np.stack(daily, axis=1)
    gain = daily.sum(axis=0) / s.years
    by_shift = 2 * np.array([N.cdf(-abs(g) / error) for g in gain])
    p = np.maximum(bootstrap_p(daily, months, 2000), by_shift)
    met["exists"] = list((p < LEVEL) & (gain > 0))
    met["all"] = [all(x) for x in zip(*met.values(), strict=True)]
    return {k: float(np.mean(v)) for k, v in met.items()}


def summary(name: str, s: Study, orders: float, held: float) -> dict:
    """What a cell trades, its noise and its power, in % a year."""
    vol, by_shift, by_month = noise(s)
    effect, error = assumed(vol), max(by_shift, by_month)
    cost = float(s.traded.sum() / s.years * ONE_WAY)
    return {
        "cell": name, "exposure": float(s.average.sum()), "time_in": held,
        "traded": float(s.traded.sum() / s.years), "orders": orders, "cost": cost * 100,
        "vol": vol * 100, "assumed": effect * 100, "error_shift": by_shift * 100,
        "error_months": by_month * 100,
        "seen_at_80": (N.inv_cdf(1 - LEVEL / 2) + N.inv_cdf(MIN_POWER)) * error * 100,
        "power": chance(effect, error, LEVEL),
        "power_corrected": chance(min(CORRECTED * 2 / 3, SHARPE * vol), error, LEVEL),
        "power_sharpe": chance(SHARPE * vol, error, LEVEL),
    }  # fmt: skip


def _summaries(p: Panel, cells: dict[str, Cell]) -> tuple[list[dict], dict[str, Study]]:
    held, traded, orders = rule(p.total)
    rows, studies = [], {}
    for name, c in cells.items():
        s = studies[name] = study(p, c, (held, traded))
        y = years_of(p.dates)
        use = (y >= c.first) & (y <= c.last)
        time_in = float((held[use] > 0).sum() / (~np.isnan(p.total[use])).sum())
        rows.append(summary(name, s, float(orders[use].sum() / s.years), time_in))
    return rows, studies


def power() -> dict[str, float]:
    rows, met = [], []
    for k in FILES:
        found, studies = _summaries(load(k), {n: c for n, c in CELLS.items() if c.sectors == k})
        rows += found
        for r in found:
            share = answers(studies[r["cell"]], r["assumed"] / 100, r["cost"] / 100)
            met.append({"cell": r["cell"]} | share)
    factors.show(rows)
    factors.show(met)
    return {r["cell"]: r["power"] for r in rows}


def made_up(rng, sectors: int, markets: int, sessions: int) -> np.ndarray:
    """Markets without any trend: 8 % a year, sectors that share most of their moves."""
    common = rng.normal(0, 0.009, (sessions, markets, 1))
    return 0.08 / 252 + common + rng.normal(0, 0.007, (sessions, markets, sectors))


def yearly_reference(position: np.ndarray, excess: np.ndarray, year: np.ndarray) -> np.ndarray:
    """Yearly gain over the average position of the same calendar year."""
    return np.mean([(position[k] * (excess[k] - excess[k].mean(axis=0))).sum(axis=(0, -1))
                    for k in (year == y for y in np.unique(year))], axis=0)  # fmt: skip


def bias(markets: int = 200, years: int = 73) -> dict:
    """Mean gain where nothing can be gained: what the reference takes from the rule, % a year."""
    out = {}
    for k in FILES:
        rng, whole, same = np.random.default_rng(k), [], []
        for _ in range(markets // 10):
            r = made_up(rng, k, 10, years * 252 + 252)
            held = rule(r)[0][252 - LAG : -LAG]
            r = r[252:]
            whole.append((held * (r - r.mean(axis=0))).sum(axis=(0, 2)) / years)
            same.append(yearly_reference(held, r, np.arange(len(r)) // 252))
        for name, g in (("whole period", whole), ("same year", same)):
            g = np.concatenate(g) * 100
            out[k, name] = (float(g.mean()), float(g.std() / len(g) ** 0.5))
            print(k, name, "mean {:.3f} error {:.3f}".format(*out[k, name]))
    return out


def unpredictable(p: Panel, rng, maps: int) -> np.ndarray:
    """Total returns whose sessions keep or change side around their mean, all sectors together."""
    mean = np.nanmean(p.total, axis=0)
    side = rng.choice([-1.0, 1.0], (len(p.total), maps, 1))
    return mean + side * (p.total - mean)[:, None]


def validate(names: tuple[str, ...], maps: int = MAPS, batch: int = 10, reps: int = 2000,
             panels: dict[int, Panel] | None = None) -> dict:  # fmt: skip
    """The whole test on markets whose direction cannot be known. For SECTOR-2 to log, first."""
    p_value = {c: [] for c in names}
    for k in FILES:
        cells = {c: CELLS[c] for c in names if CELLS[c].sectors == k}
        if not cells:
            continue
        p, rng = (panels or {}).get(k) or load(k), np.random.default_rng(26)  # the same sides
        for _ in range(maps // batch):
            fake = p._replace(total=unpredictable(p, rng, batch))
            held = rule(fake.total)
            for c, v in cells.items():
                s = study(fake, v, held)
                daily = (s.position * s.excess).sum(axis=2)
                gain = daily.sum(axis=0) / s.years
                boot = bootstrap_p(daily, months_of(s.dates), reps)
                null = displaced(s)
                shift = ((np.abs(null) >= np.abs(gain)).sum(axis=0) + 1) / (len(null) + 1)
                p_value[c] += list(zip(boot, shift, gain, strict=True))
    cells, worst = {}, []
    for c, rows in p_value.items():
        boot, shift, gain = np.array(rows).T
        worst.append(np.maximum(boot, shift))
        cells[c] = {"rejected": float((worst[-1] < 0.05).mean()),
                    "bootstrap_alone": float((boot < 0.05).mean()),
                    "shift_alone": float((shift < 0.05).mean()),
                    "mean": float(gain.mean()),
                    "error": float(gain.std() / len(gain) ** 0.5)}  # fmt: skip
    empty = [1.0] * (len(CELLS) - len(names))
    found = float(np.mean([any(fdr([*row, *empty])) for row in np.array(worst).T]))
    passed = found <= LIMIT and all(
        v["rejected"] <= LIMIT and v["bootstrap_alone"] <= LIMIT_BOOTSTRAP for v in cells.values()
    )
    return {"passed": bool(passed), "any_discovery": found, "cells": cells}


@cache
def _strategy() -> Study:
    """The years kept for the strategy with their real positions: only for the two below."""
    return study(_read(STRATEGY.sectors, SEALED), STRATEGY)


def reserved(shift: int | None = None) -> Study:
    """The years kept for the strategy. Only what is traded is real: positions come back moved by
    `shift` sessions, which cannot be short, so no gain of the rule can be computed from them."""
    s = _strategy()
    n = len(s.dates)
    if shift is None or not FAR <= shift <= n - FAR:
        raise ValueError("years kept for the strategy: positions must be displaced")
    return s._replace(position=np.roll(s.position, shift, axis=0))


def costs() -> None:
    """Yearly cost of the strategy by size of the account, with the minimum of each order."""
    p = _read(STRATEGY.sectors, SEALED)  # positions only
    held, traded, orders = rule(p.total)
    y = years_of(p.dates)
    use = (y >= STRATEGY.first) & (y <= STRATEGY.last)
    span = STRATEGY.last - STRATEGY.first + 1
    t = traded[use][orders[use]]
    print("exposure", round(held[use].sum(axis=1).mean(), 3), "orders a year", round(len(t) / span),
          "traded a year", round(t.sum() / span, 2))  # fmt: skip
    factors.show([{"account": a, "median_order": float(np.median(t) * a),
                   "cost": float((t * SPREAD / 2 + np.maximum(t * COMMISSION, MINIMUM / a)).sum()
                                 / span * 100)}
                  for a in (5_000, 10_000, 25_000, 50_000, 100_000, 250_000)])  # fmt: skip


def criteria(g: np.ndarray, later: np.ndarray, cost: np.ndarray, whole: np.ndarray, dates,
             seed: int = 0) -> dict[str, bool]:  # fmt: skip
    """Every criterion of the strategy on daily gains by sector over the reference."""
    net = g - cost
    book, year, months = net.sum(axis=1), years_of(dates), months_of(dates)
    by_month = np.bincount(months, book)
    return {
        "deflated": N.cdf(psr_z(book) - expected_max(TRIAL)) > 0.95,
        "bootstrap": bootstrap_test(book, months, reps=1000, seed=seed)["p"] < 0.05,
        "years": (np.bincount(year - year[0], book) > 0).mean() >= 2 / 3,
        "halves": min(book[year < 2012].sum(), book[year >= 2012].sum()) > 0,
        "each_sector": (book.sum() - net.sum(axis=0)).min() > 0,
        "best_months": np.sort(by_month)[:-3].sum() > 0,
        "costs": (g - 1.5 * cost).sum() > 0,
        "later": (later - cost).sum() > 0,
        "drawdown": max_drawdown(whole - cost.sum(axis=1)) <= MAX_DRAWDOWN,
    }


def strategy(count: int = 1000) -> None:
    s = _strategy()
    vol, by_shift, by_month = noise(s)
    market = (s.average * s.excess).sum(axis=1)  # the reference, for the drawdown only
    cost = s.traded * ONE_WAY
    print({k: round(v * 100, 2) for k, v in {
        "vol": vol, "error_shift": by_shift, "error_months": by_month,
        "cost": cost.sum() / s.years}.items()})  # fmt: skip
    rows = []
    effects = {"decides": min(LATER, assumed(vol)), "map": assumed(vol), "sharpe 0.5": 0.5 * vol,
               "sharpe 1": vol, "nothing": 0.0}  # fmt: skip
    for name, effect in effects.items():
        plant, sims = effect * s.years / s.excess.size, []
        for i, k in enumerate(moved(s, count, 5)):
            w = reserved(k).position
            g = w * s.excess + plant
            whole = g.sum(axis=1) + market
            sims.append(
                criteria(g, np.roll(w, 1, axis=0) * s.excess + plant, cost, whole, s.dates, i)
            )
        net = effect - cost.sum() / s.years
        rows.append({"effect": name, "a_year": effect * 100, "net_sharpe": net / vol})
        # moved positions meet 2008 with any size, so they say little about the real drawdown
        rows[-1] |= factors.share_met(sims) | {
            "but_drawdown": float(np.mean([all(m[c] for c in m if c != "drawdown") for m in sims]))
        }
    factors.show(rows)


def quality() -> None:
    """Coverage of each file until the cut of the strategy: no returns."""
    rows = []
    for k, f in FILES.items():
        p = _read(k, SEALED)
        have, y = ~np.isnan(p.total), years_of(p.dates)
        first = have.argmax(axis=0)
        gap = np.diff(p.dates).astype(int)
        after = [int((~have[i:, j]).sum()) for j, i in enumerate(first)]
        rows.append({
            "file": f, "first": str(p.dates[0]), "last": str(p.dates[-1]), "sessions": len(have),
            "late_sectors": int((first > 0).sum()), "missing_later": sum(after),
            "longest_gap": int(gap.max()), "repeated": int((gap <= 0).sum()),
            "zeros": round(float((p.total == 0)[y < 1963].sum() / have[y < 1963].sum()), 3),
            "zeros_since_1963": round(float((p.total == 0)[y >= 1963].sum()
                                            / have[y >= 1963].sum()), 3),
        })  # fmt: skip
        print({p.names[j]: str(p.dates[i]) for j, i in enumerate(first) if i})
        print({p.names[j]: a for j, a in enumerate(after) if a})
    factors.show(rows)


COMMANDS = {"download": download, "quality": quality, "power": power, "bias": bias,
            "costs": costs, "strategy": strategy}  # fmt: skip

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in COMMANDS:
        sys.exit(__doc__)
    COMMANDS[sys.argv[1]]()
