"""Chart signals on daily closes of 49 US stock sectors (PROTOCOL §29, DATA §31).

    uv run python -m src.charts quality    # signals by cell, and how alike the controls are
    uv run python -m src.charts power      # costs, noise and power of each cell, 1 min
    uv run python -m src.charts random     # validation on markets without direction, logged, first
    uv run python -m src.charts H32        # the map, logged, once
    uv run python -m src.charts strategy   # chance that its strategy meets every criterion

No gain of a signal, nor its sign, is computed for printing by the first two: noise comes from
gains less their mean and from displaced signals.
"""

import sys
from concurrent.futures import ProcessPoolExecutor
from functools import cache, partial
from multiprocessing import get_context
from typing import NamedTuple

import numpy as np

from src import factors, nations, registry, sectors
from src.cells import chance
from src.figures import classical
from src.reversal import mirrored
from src.sectors import FAR, LAG, Panel, highest, mean_of, months_of, years_of
from src.signals import swings
from src.stats import N, bootstrap_test, fdr

WARM, ATR_DAYS, SWING = 252, 14, 2.0
GAPS = {"high 252": 60, "low 252": 60}  # quiet sessions before a signal; the rest need QUIET
QUIET = 20
HORIZONS = (5, 20)
SIGNALS = ("high 252", "low 252", "high 60", "low 60", "average up", "average down", "double",
           "head_shoulders")  # fmt: skip
CELLS = [(c, h) for c in SIGNALS for h in HORIZONS]
REGISTERED = [c for c in CELLS if c not in (("low 252", 20), ("head_shoulders", 20))]  # DATA §31
LEVEL, MIN_POWER = 0.05 / (len(CELLS) + 1), 0.8  # one more, `near`
COST = 2 * sectors.ONE_WAY
ASSUMED = 2 * COST
PAST, ALIKE = (20, 60, 252), 5  # past gains compared, and sectors most alike
OLD = 1963  # shares did not trade every day before this year
NEAR = ((1928, 1), (1962, 12))
NEAR_HELD, NEAR_ASSUMED = 6, 20e-4  # months; a month, two thirds of half of 60 bp
ODD = ("Paper", "BusSv")  # their prices jump in 1929-1935 (DATA §31)
REPS, MAPS = 10_000, 2000
LIMIT, LIMIT_BOOTSTRAP = 0.058, 0.12


class Signals(NamedTuple):
    """By session and sector: the side of each signal, and where its condition is recent."""

    side: np.ndarray
    recent: dict[int, np.ndarray]  # by side


def accumulated(x: np.ndarray) -> np.ndarray:
    """Sum of the first i rows, in row i."""
    return np.concatenate([np.zeros((1, *x.shape[1:])), np.cumsum(x, axis=0)])


def before(met: np.ndarray, gap: int) -> np.ndarray:
    """Whether a condition was met in any of the `gap` sessions before each one."""
    c = accumulated(met)
    at = np.arange(len(met))
    return c[at] - c[np.maximum(at - gap, 0)] > 0


def drawn(price: np.ndarray) -> dict[tuple[str, int], np.ndarray]:
    """Sessions at which each figure of PROTOCOL §17 is completed, on the closes of one sector."""
    move = np.abs(np.diff(price, prepend=np.nan))
    atr = np.full(len(price), np.nan)
    atr[1:] = 1.4 * mean_of(move[1:], ATR_DAYS)
    out = {
        (f, s): np.zeros(len(price), bool) for f in ("double", "head_shoulders") for s in (1, -1)
    }
    bars = {"high": price, "low": price, "close": price, "atr": atr}
    pivots = swings(price, price, atr, SWING)
    for side in (1, -1):
        x = bars if side == 1 else mirrored(bars)
        for figure, t, stop, goal, *_ in classical(x, [(i, side * k, c) for i, k, c in pivots]):
            if (figure, side) in out and stop < x["close"][t] < goal:
                out[figure, side][t] = True
    return out


def signals(total: np.ndarray) -> dict[str, Signals]:
    have = ~np.isnan(total)
    ready = mean_of(have.astype(float), WARM) > 1 - 1e-9
    price = np.cumprod(1 + np.where(have, total, 0), axis=0)
    nothing = np.zeros(total.shape, bool)
    met = {}
    unknown = np.full((1, total.shape[1]), np.nan)
    last = np.concatenate([unknown, price[:-1]])
    for w in (252, 60):
        met[f"high {w}", 1] = price > highest(last, w)
        met[f"low {w}", -1] = price < -highest(-last, w)
    above = price - mean_of(price, 200)
    yesterday = np.concatenate([unknown, above[:-1]])
    met["average up", 1] = (above > 0) & (yesterday <= 0)
    met["average down", -1] = (above < 0) & (yesterday >= 0)
    figures = []
    for j in range(total.shape[1]):
        start = have[:, j].argmax()
        figures.append({k: np.r_[np.zeros(start, bool), v]
                        for k, v in drawn(price[start:, j]).items()})  # fmt: skip
    for k in figures[0]:
        met[k] = np.stack([f[k] for f in figures], axis=1)
    out = {}
    for cell in SIGNALS:
        gap, side, recent = GAPS.get(cell, QUIET), np.zeros(total.shape), {}
        for s in (1, -1):
            m = met.get((cell, s), nothing) & ready
            side += s * (m & ~before(m, gap))
            recent[s] = m | before(m, gap)
        out[cell] = Signals(side, recent)
    return out


def ahead(total: np.ndarray, horizon: int, lag: int = LAG) -> np.ndarray:
    """Return of the `horizon` sessions that begin `lag` after each one; NaN if any is missing."""
    log, gone = accumulated(np.log1p(np.nan_to_num(total))), accumulated(np.isnan(total))
    out, last = np.full(total.shape, np.nan), len(total) - lag - horizon + 1
    a, b = slice(lag, lag + last), slice(lag + horizon, lag + horizon + last)
    out[:last] = np.where(gone[b] == gone[a], np.expm1(log[b] - log[a]), np.nan)
    return out


def relative(gain: np.ndarray) -> np.ndarray:
    """Less the mean of the other sectors of the same row."""
    count = (~np.isnan(gain)).sum(axis=1, keepdims=True)
    others = (np.nansum(gain, axis=1, keepdims=True) - gain) / np.maximum(count - 1, 1)
    return gain - others


def past(total: np.ndarray) -> np.ndarray:
    """Gain of each sector over the others in the last sessions of PAST: (session, sector, 3)."""
    log = accumulated(np.log1p(np.nan_to_num(total)))
    ready = mean_of((~np.isnan(total)).astype(float), WARM) > 1 - 1e-9
    out = np.full((*total.shape, len(PAST)), np.nan)
    for i, w in enumerate(PAST):
        out[w - 1 :, :, i] = np.expm1(log[w:] - log[:-w])
    out[~ready] = np.nan
    return np.stack([relative(out[..., i]) for i in range(len(PAST))], axis=2)


def twins(gained: np.ndarray, g: np.ndarray, s: Signals, year: np.ndarray, t, j) -> tuple:
    """Mean gain and mean past gains of the ALIKE cases most like each signal.

    They are other sectors on any session of the same year, without the signal, compared by what
    they had gained over the other sectors. NaN where there are fewer than ALIKE.
    """
    mean, had = np.full(len(t), np.nan), np.full((len(t), len(PAST)), np.nan)
    side = s.side[t, j]
    for y in np.unique(year[t]):
        rows = np.flatnonzero(year == y)
        now, first = gained[rows], rows[0]
        for way in (1, -1):
            e = np.flatnonzero((year[t] == y) & (side == way))
            free = ~s.recent[way][rows] & ~np.isnan(g[rows]) & ~np.isnan(now).any(axis=2)
            pt, pj = np.nonzero(free)
            if not len(e) or len(pt) < ALIKE:
                continue
            pool, own = now[pt, pj], gained[t[e], j[e]]
            spread = pool.std(axis=0)
            a, b = own / spread, pool / spread
            far = (a**2).sum(axis=1)[:, None] - 2 * a @ b.T + (b**2).sum(axis=1)
            far[j[e][:, None] == pj] = np.inf
            best = np.argpartition(far, ALIKE - 1, axis=1)[:, :ALIKE]
            enough = np.isfinite(np.take_along_axis(far, best, axis=1)).all(axis=1)
            mean[e[enough]] = g[first + pt[best], pj[best]].mean(axis=1)[enough]
            had[e[enough]] = pool[best].mean(axis=1)[enough]
    return mean, had


class Cases(NamedTuple):
    """The signals of a cell with a complete horizon. Gains are times the side."""

    t: np.ndarray
    j: np.ndarray
    side: np.ndarray
    gain: np.ndarray  # over the other sectors
    later: np.ndarray  # the same, one more day later
    twin: np.ndarray  # over the cases most alike, NaN where there are fewer than ALIKE
    had: np.ndarray  # past gains of those cases
    null: np.ndarray  # mean gain for each displacement


def displaced(side: np.ndarray, gain: np.ndarray) -> np.ndarray:
    """Mean gain for each shift of FAR sessions or more, both ways, end to end."""
    n, good = len(gain), ~np.isnan(gain)

    def across(a: np.ndarray, b: np.ndarray) -> np.ndarray:
        a, b = (np.fft.rfft(x, axis=0) for x in (a, b))
        return np.fft.irfft((a * b.conj()).sum(axis=1), n)[FAR : n - FAR + 1]

    total, count = across(np.nan_to_num(gain), side), across(good * 1.0, np.abs(side))
    return total / np.maximum(np.round(count), 1)


def cases(p: Panel, s: Signals, horizon: int, gained: np.ndarray | None = None) -> Cases:
    """`gained` is past(p.total); without it the second comparison is left out."""
    g, late = (relative(ahead(p.total, horizon, lag)) for lag in (LAG, LAG + 1))
    t, j = np.nonzero((s.side != 0) & ~np.isnan(g) & ~np.isnan(late))
    side, mean, had = s.side[t, j], np.full(len(t), np.nan), None
    if gained is not None:
        mean, had = twins(gained, g, s, years_of(p.dates), t, j)
    return Cases(t, j, side, side * g[t, j], side * late[t, j], side * (g[t, j] - mean), had,
                 displaced(s.side, g))  # fmt: skip


@cache
def draws(blocks: int, reps: int) -> np.ndarray:
    rng = np.random.default_rng(0)
    return rng.multinomial(blocks, np.full(blocks, 1 / blocks), reps).astype(float)


def boot_p(g: np.ndarray, block: np.ndarray, blocks: int, reps: int) -> float:
    """Two-sided p-value of the mean, resampling whole blocks, as stats.bootstrap_test."""
    d, mean = draws(blocks, reps), g.mean()
    boot = d @ np.bincount(block, g, blocks) / np.maximum(d @ np.bincount(block, None, blocks), 1)
    return float(((np.abs(boot - mean) >= abs(mean)).sum() + 1) / (reps + 1))


def both_p(g: np.ndarray, month: np.ndarray, months: int, reps: int) -> float:
    """The larger p-value of the bootstraps by months and by quarters."""
    return max(boot_p(g, month, months, reps), boot_p(g, month // 3, (months + 2) // 3, reps))


def block_error(g: np.ndarray, month: np.ndarray, sizes: tuple[int, ...] = (1, 3)) -> float:
    """Error of the mean when whole blocks of so many months are resampled: the largest."""
    centred = g - g.mean()
    return float(
        max(np.sqrt((np.bincount(month // k, centred) ** 2).sum()) for k in sizes) / len(g)
    )


def same_side(values: np.ndarray, sign: float) -> bool:
    return bool((sign * values > 0).mean() >= 2 / 3)


def test(g: np.ndarray, null: np.ndarray, month: np.ndarray, months: int, reps: int) -> dict:
    far = np.abs(null - null.mean()) >= abs(g.mean() - null.mean())
    boot, shift = both_p(g, month, months, reps), float((far.sum() + 1) / (len(null) + 1))
    return {"p": max(boot, shift), "p_bootstrap": boot, "p_displaced": shift}


def answers(g, later, null, year, month, months, j, reps: int = REPS) -> dict:
    """Test and answers of a cell but the second comparison. `g` and `later` by signal."""
    out, sign = test(g, null, month, months, reps), np.sign(g.mean())
    whole = year >= 1928  # signals begin during 1927
    by_year = np.bincount(year[whole] - 1928, g[whole])[np.bincount(year[whole] - 1928) > 0]
    by_sector = np.bincount(j, g)[np.bincount(j) >= 20]
    new = g[year >= OLD]
    return out | {
        "exists": out["p"] < LEVEL,  # with only one discovery; the map uses fdr
        "years": same_side(by_year, sign),
        "sectors": same_side(by_sector, sign),
        "later": bool(sign * later.mean() >= abs(g.mean()) / 2),
        "since_1963": bool(len(new) and sign * new.mean() >= abs(g.mean()) / 2),
        "pays": bool(abs(g.mean()) > COST),
    }


def simulated(p: Panel, s: Signals, horizon: int, effect: float, count: int = 200) -> dict:
    """Share of displaced signals with a planted effect that give each answer."""
    g, late = (relative(ahead(p.total, horizon, lag)) for lag in (LAG, LAG + 1))
    null, n = displaced(s.side, g), len(g)
    t, j = np.nonzero(s.side)
    side, year, month = s.side[t, j], years_of(p.dates), months_of(p.dates)
    out = []
    for k in np.random.default_rng(1).integers(FAR, n - FAR + 1, count):
        at = (t + k) % n
        ok = ~np.isnan(g[at, j]) & ~np.isnan(late[at, j]) & (year[at] >= 1927)
        a, jj, sd = at[ok], j[ok], side[ok]
        r = answers(sd * g[a, jj] + effect, sd * late[a, jj] + effect, null, year[a], month[a],
                    month.max() + 1, jj, 1000)  # fmt: skip
        out.append({c: v for c, v in r.items() if not c.startswith("p") or c == "pays"})
    return factors.share_met(out)


class Book(NamedTuple):
    """The cell `near`, by month held."""

    held: np.ndarray  # datetime64[M]
    weight: np.ndarray
    equal: np.ndarray
    rest: np.ndarray  # the same book by what past gains do not explain of the closeness
    returns: np.ndarray


def unexplained(signal: np.ndarray, gained: np.ndarray, live: np.ndarray) -> np.ndarray:
    """What a regression by row on the past gains leaves of `signal`."""
    out = np.full(signal.shape, np.nan)
    for m in np.flatnonzero(live.any(axis=1)):
        x = np.column_stack([np.ones(live[m].sum()), gained[m, live[m]]])
        y = signal[m, live[m]]
        out[m, live[m]] = y - x @ np.linalg.lstsq(x, y, rcond=None)[0]
    return out


def near(p: Panel, lag: int = LAG) -> Book:
    missing = np.isnan(p.total)
    filled = np.where(missing, np.nanmean(p.total, axis=1, keepdims=True), p.total)
    price = np.cumprod(1 + np.nan_to_num(p.total), axis=0)
    month = p.dates.astype("datetime64[M]")
    # the last session of each month known to have ended, with `lag` sessions after it
    end = np.flatnonzero(month[1:] != month[:-1])
    end = end[(end >= WARM - 1) & (end + lag <= len(price))]
    gained = past(p.total)[end]
    live = ~np.isnan(gained).any(axis=2)
    ratio = (price / highest(price, WARM))[end]
    chosen = nations.third(ratio, live)
    rest = nations.third(unexplained(ratio, gained, live), live)
    equal = live / live.sum(axis=1, keepdims=True)
    log = accumulated(np.log1p(filled))
    returns = np.expm1(log[end[1:] + lag] - log[end[:-1] + lag])
    weight, equal, rest = (
        np.mean([x[NEAR_HELD - 1 - i : len(x) - 1 - i] for i in range(NEAR_HELD)], axis=0)
        for x in (chosen, equal, rest)
    )
    first = NEAR_HELD - 1
    return Book(month[end[first:-1]] + np.timedelta64(1, "M"), weight, equal, rest, returns[first:])


def decisive(b: Book) -> Book:
    """The months of the period, and only the sectors with a price in some of them."""
    first, last = (np.datetime64(f"{y}-{m:02}") for y, m in NEAR)
    use = (b.held >= first) & (b.held <= last)
    if use.sum() != (last - first).astype(int) + 1:
        raise ValueError("the period is not in the data")
    some = b.equal[use].sum(axis=0) > 0
    return Book(b.held[use], *(x[use][:, some] for x in b[1:]))


def near_test(b: Book, reps: int = REPS, seed: int = 0) -> dict:
    t = nations.test(b.weight, b.equal, b.returns, b.held.astype(int), reps, seed)
    return {k: t[k] for k in ("p", "p_bootstrap", "p_exchanged")}


def quality() -> None:
    p = sectors.load(49)
    found, gained, year = signals(p.total), past(p.total), years_of(p.dates)
    rows, alike = [], []
    for cell, s in found.items():
        c = cases(p, s, max(HORIZONS), gained)
        some, by_sector = ~np.isnan(c.twin), np.bincount(c.j)
        rows.append({
            "cell": cell, "signals": int((s.side != 0).sum()), "complete": len(c.t),
            "for": int((c.side > 0).sum()), "against": int((c.side < 0).sum()),
            "since_1963": int((year[c.t] >= OLD).sum()), "sectors": len(set(c.j)),
            "sectors_20": int((by_sector >= 20).sum()),
            "years_without": 72 - len(set(year[c.t]) - {1927}),
            "most_a_day": int(np.bincount(c.t).max()), "without_alike": int((~some).sum()),
        })  # fmt: skip
        side, own = c.side[some, None], gained[c.t, c.j][some]
        left, over = side * (own - c.had[some]), side * own
        row = {"cell": cell}
        for i, w in enumerate(PAST):
            row |= {f"others_{w}": over[:, i].mean() * 100, f"alike_{w}": left[:, i].mean() * 100}
        alike.append(row)
    factors.show(rows)
    print("past gain of the sector over the others, and over the five cases most alike, %")
    factors.show(alike)
    b = near(p)
    ends = [np.flatnonzero(p.dates.astype("datetime64[M]") < m)[-1] for m in b.held]
    use = (b.held >= np.datetime64("1928-01")) & (b.held <= np.datetime64("1962-12"))
    had = np.nan_to_num(gained[ends][use])
    for name, w in (("near", b.weight), ("near, unexplained part", b.rest)):
        left = ((w - b.equal)[use][:, :, None] * had).sum(axis=1).mean(axis=0) * 100
        print(name, "past gain over every sector, %:", left.round(2))
    print("sectors, first and last month:", (decisive(b).equal[[0, -1]] > 0).sum(axis=1))


def needed(error: float, level: float = LEVEL) -> float:
    return (N.inv_cdf(1 - level / 2) + N.inv_cdf(MIN_POWER)) * error


def power() -> dict[tuple[str, int], float]:
    p = sectors.load(49)
    found, gained, year, month = (
        signals(p.total),
        past(p.total),
        years_of(p.dates),
        months_of(p.dates),
    )
    rows, met, out = [], [], {}
    for cell, h in CELLS:
        c = cases(p, found[cell], h, gained)
        block, shift = block_error(c.gain, month[c.t]), float(c.null.std())
        error, new = max(block, shift), year[c.t] >= OLD
        some = ~np.isnan(c.twin)
        twin = block_error(c.twin[some], month[c.t[some]], (1, 3, 12))
        out[cell, h] = chance(ASSUMED, error, LEVEL)
        rows.append({
            "cell": cell, "sessions": h, "cases": len(c.t), "error_blocks": block * 1e4,
            "error_displaced": shift * 1e4, "seen_at_80": needed(error) * 1e4,
            "power": out[cell, h], "power_cost": chance(COST, error, LEVEL),
            "error_since_1963": block_error(c.gain[new], month[c.t[new]]) * 1e4,
            "error_alike": twin * 1e4, "power_alike": chance(ASSUMED, twin, 0.05),
        })  # fmt: skip
        met.append({"cell": cell, "sessions": h} | simulated(p, found[cell], h, ASSUMED))
    factors.show(rows)
    print("share of displaced signals with 52 bp planted that give each answer")
    factors.show(met)
    b = decisive(near(p))
    g = ((b.weight - b.equal) * b.returns).sum(axis=1)
    rest = ((b.rest - b.equal) * b.returns).sum(axis=1)
    block = float(g.std() / len(g) ** 0.5)
    swap = float(nations.exchanged(b.weight, b.equal, b.returns, REPS).std())
    other = float(rest.std() / len(rest) ** 0.5)
    error = max(block, swap)
    trades = nations.traded(b.weight, b.returns).sum(axis=1).mean()
    out["near", 0] = chance(NEAR_ASSUMED, error, LEVEL)
    factors.show([{
        "cell": "near", "months": len(g), "error_months": block * 1e4,
        "error_exchanged": swap * 1e4,
        "seen_at_80": needed(error) * 1e4, "power": out["near", 0], "traded": trades,
        "cost": trades * sectors.ONE_WAY * 1e4, "error_alike": other * 1e4,
        "power_alike": chance(NEAR_ASSUMED, other, 0.05),
    }])  # fmt: skip
    return out


def sideless(p: Panel, rng) -> np.ndarray:
    """Returns whose sessions keep or change side around their mean, all sectors together.

    In logarithms, unlike in `sectors`: a rise of more than 100 % in a day has no mirror image.
    """
    return np.expm1(sectors.unpredictable(p._replace(total=np.log1p(p.total)), rng, 1)[:, 0])


def one_map(p: Panel, cells: list[tuple[str, int]], reps: int, i: int) -> list[tuple]:
    """(p-value, that of the bootstraps, gain) of each cell on a market without direction."""
    rng = np.random.default_rng([29, i])
    fake = p._replace(total=sideless(p, rng))
    found, month, out = signals(fake.total), months_of(p.dates), []
    for cell, h in cells:
        if cell == "near":
            b = decisive(near(fake))
            t, gain = near_test(b, reps, i), ((b.weight - b.equal) * b.returns).sum(axis=1)
        else:
            c = cases(fake, found[cell], h)
            gain = c.gain
            t = test(gain, c.null, month[c.t], month.max() + 1, reps)
        out.append((t["p"], t["p_bootstrap"], float(gain.mean())))
    return out


def validate(cells: list[tuple[str, int]], maps: int = MAPS, reps: int = 2000,
             p: Panel | None = None, workers: int = 4) -> dict:  # fmt: skip
    """The whole test on markets whose direction cannot be known. To be logged, first."""
    run = partial(one_map, p or sectors.load(49), cells, reps)
    with ProcessPoolExecutor(workers, get_context("spawn")) as pool:
        x = np.array(list(pool.map(run, range(maps), chunksize=5)))
    worst, boot, gain = np.moveaxis(x, 2, 0)
    empty = [1.0] * (len(CELLS) + 1 - len(cells))
    found = float(np.mean([any(fdr([*row, *empty])) for row in worst]))
    out = {
        f"{c} {h}": {"rejected": float((worst[:, i] < 0.05).mean()),
                     "bootstrap_alone": float((boot[:, i] < 0.05).mean()),
                     "mean": float(gain[:, i].mean()),
                     "error": float(gain[:, i].std() / maps**0.5)}
        for i, (c, h) in enumerate(cells)
    }  # fmt: skip
    passed = found <= LIMIT and all(
        v["rejected"] <= LIMIT and v["bootstrap_alone"] <= LIMIT_BOOTSTRAP for v in out.values()
    )
    return {"passed": bool(passed), "any_discovery": found, "cells": out}


def interval(g: np.ndarray, month: np.ndarray, reps: int) -> dict:
    t = bootstrap_test(g, month, "two-sided", reps)
    return {k: t[k] for k in ("effect", "ci_low", "ci_high")}


def without(p: Panel, out: list[int]) -> Panel:
    """The market as if those sectors did not exist, neither for signals nor for the mean."""
    keep = np.setdiff1d(np.arange(len(p.names)), out)
    return p._replace(names=[p.names[j] for j in keep], total=p.total[:, keep])


def evaluate(p: Panel, twelve: Panel, cells=REGISTERED, reps: int = REPS) -> dict[str, dict]:
    """Test, answers and description of each cell. Gains in fractions, times the side."""
    found, gained = signals(p.total), past(p.total)
    year, month = years_of(p.dates), months_of(p.dates)
    fewer = [without(p, [j]) for j in range(len(p.names))]
    odd = without(p, [p.names.index(n) for n in ODD])
    odd_found, twelve_found = signals(odd.total), signals(twelve.total)
    out = {}
    for cell, h in cells:
        s = found[cell]
        c = cases(p, s, h, gained)
        y, m = year[c.t], month[c.t]
        r = answers(c.gain, c.later, c.null, y, m, month.max() + 1, c.j, reps)
        mean, sign = c.gain.mean(), np.sign(c.gain.mean())
        some = ~np.isnan(c.twin)
        twin, tm, ty = c.twin[some], m[some], y[some]
        twin_p = max(both_p(twin, tm, month.max() + 1, reps),
                     boot_p(twin, ty - year[0], year[-1] - year[0] + 1, reps))  # fmt: skip
        years = {int(k): float(c.gain[y == k].mean()) for k in np.unique(y)}
        total = {k: sign * c.gain[y == k].sum() for k in years}
        best = sorted(total, key=total.get)[-3:]
        one_out = {}
        for j, q in enumerate(fewer):
            one = cases(q, Signals(np.delete(s.side, j, axis=1), {}), h)
            one_out[p.names[j]] = float(one.gain.mean())
        new, few = y >= OLD, cases(twelve, twelve_found[cell], h)
        out[f"{cell} {h}"] = r | interval(c.gain, m, reps) | {
            "cases": len(c.t), "displaced_mean": float(c.null.mean()),
            "later_mean": float(c.later.mean()),
            "twin": interval(twin, tm, reps) | {"p": twin_p, "cases": len(twin)},
            "not_momentum": bool(sign * twin.mean() > 0 and twin_p < 0.05),
            "since_1963_only": interval(c.gain[new], m[new], reps),
            "years_same_side": float(
                np.mean([sign * v > 0 for k, v in years.items() if k >= 1928])
            ),
            "best_years": best,
            "without_3_best_years": float(c.gain[~np.isin(y, best)].mean()),
            "one_sector_out": dict(sorted(one_out.items(), key=lambda x: sign * x[1])),
            "decades": {
                int(d) * 10: float(c.gain[y // 10 == d].mean()) for d in np.unique(y // 10)
            },
            "sides": {int(w): float(c.gain[c.side == w].mean()) for w in np.unique(c.side)},
            "without_odd": float(cases(odd, odd_found[cell], h).gain.mean()),
            "twelve": interval(few.gain, months_of(twelve.dates)[few.t], reps),
            "pays_at_1.5": bool(abs(mean) > 1.5 * COST),
            "by_year": years,
        }  # fmt: skip
    empty = [1.0] * (len(CELLS) + 1 - len(cells))
    found_all = fdr([*(r["p"] for r in out.values()), *empty])
    asked = ("exists", "years", "sectors", "later", "since_1963", "not_momentum", "pays")
    for r, exists in zip(out.values(), found_all, strict=False):
        r["exists"] = exists
        r["all"] = all(r[k] for k in asked)
    return out


def kept(shift: int) -> tuple[Panel, np.ndarray, np.ndarray, np.ndarray]:
    """The years kept for a strategy: positions of `low 60` against the others, and first and last
    sessions of each. Positions and returns are never aligned, so no gain can come out of it."""
    p = sectors._read(sectors.STRATEGY.sectors, sectors.SEALED)
    side = signals(p.total)["low 60"].side
    use = np.flatnonzero(years_of(p.dates) >= sectors.STRATEGY.first)
    if not FAR <= shift <= len(use) - FAR:
        raise ValueError("years kept for a strategy: positions must be displaced")
    held, legs = np.zeros(side.shape), np.zeros(side.shape)
    for t, j in zip(*np.nonzero(side), strict=True):
        if t + LAG + 20 <= len(side):
            held[t + LAG : t + LAG + 20, j] = side[t, j]
            legs[[t + LAG, t + LAG + 19], j] += 1
    held, legs = (np.roll(x[use], shift, axis=0) / side.shape[1] for x in (held, legs))
    kept_years = p._replace(dates=p.dates[use], total=p.total[use], rf=p.rf[use])
    return kept_years, relative(kept_years.total), held, legs


def strategy(count: int = 300) -> None:
    """Chance that the strategy of PROTOCOL §29 meets every criterion, on displaced positions."""
    n = len(kept(FAR)[1])
    shifts = np.random.default_rng(5).integers(FAR, n - FAR + 1, count)
    p, gain, held, legs = kept(int(shifts[0]))
    rows = []
    for effect in (17.8e-4, 26.7e-4, 39.2e-4):
        sims, sharpes = [], []
        for i, k in enumerate(shifts - shifts[0]):
            w, cost = np.roll(held, k, axis=0), np.roll(legs, k, axis=0) * COST / 2
            plant = np.abs(w) * effect / 20
            later = np.roll(w, 1, axis=0)
            g = w * gain + plant
            sims.append(sectors.criteria(g, later * gain + np.abs(later) * effect / 20, cost,
                                         g.sum(axis=1), p.dates, i))  # fmt: skip
            book = (g - cost).sum(axis=1)
            sharpes.append(book.mean() / book.std() * 252**0.5)
        rows.append({"effect_bp": effect * 1e4, "signals": int(round(legs.sum() * 12 / 2)),
                     "net_a_year": (effect - COST) * legs.sum() / 2 / 24 * 100,
                     "sharpe": float(np.mean(sharpes))} | factors.share_met(sims))  # fmt: skip
    factors.show(rows)


def h32() -> None:
    config = {"cells": REGISTERED, "candidates": len(CELLS) + 1, "copy": sectors.FROZEN,
              "end": sectors.MAP_END}  # fmt: skip
    records = registry.records()
    last = [r["results"] for r in records if r["hypothesis"] == "H32.random"]
    if sys.argv[1] == "random":
        if last:
            raise SystemExit("the validation has already run, and is not repeated")
        out = validate(REGISTERED)
        registry.log("validation", "H32.random", config | {"maps": MAPS, "limit": LIMIT}, out)
    else:
        if not last or not last[-1]["passed"]:
            raise SystemExit("the validation on markets without direction did not pass")
        if any(r["hypothesis"] == "H32" for r in records):
            raise SystemExit("H32 has already run")
        out = evaluate(sectors.load(49), sectors.load(12))
        registry.log("map", "H32", config | {"reps": REPS}, out)
    for k, v in out.items():
        print(k, v)


COMMANDS = {"quality": quality, "power": power, "random": h32, "H32": h32, "strategy": strategy}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in COMMANDS:
        sys.exit(__doc__)
    COMMANDS[sys.argv[1]]()
