"""A model that only sees the last 60 closes of a stock sector (PROTOCOL §30, DATA §32).

    uv run python -m src.drawing learn     # what it finds when a shape does say something, 75 s
    uv run python -m src.drawing random    # validation on shuffled futures, logged, first
    uv run python -m src.drawing power     # turnover, costs, noise and power of the real model
    uv run python -m src.drawing H33       # the map, logged, once, 3 min

Only the last one computes for printing the gain of the real model, or its sign: the first two never
join a window with its own future, and `power` takes the mean away before measuring the noise.
"""

import os
import sys
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from multiprocessing import get_context
from typing import NamedTuple

import numpy as np

from src import charts, factors, nations, registry, sectors
from src.cells import chance
from src.sectors import LAG, Panel, mean_of, years_of
from src.stats import fdr

WINDOW, HORIZON, COMBOS = 60, 20, 500
GAP = 21  # sessions between the last one learnt from and the first forecast of a year
FIRST, TRIED = 1937, 1932  # first year forecast, and first whose forecasts judge the penalties
PENALTIES = (1e-3, 1e-2, 1e-1, 1.0, 10.0, 100.0)  # over the variance of a standardised input
PAST = (20, 60, 250)
CELLS = (49, 12)
LEVEL, MIN_POWER = 0.05 / len(CELLS), 0.8
BLOCK = 252  # sessions that move together when the future is shuffled
FAR = 13  # periods, over a year: the shortest displacement of the book
REPS, MAPS = 10_000, 2000
LIMIT, LIMIT_BOOTSTRAP = 0.058, 0.12
_rng = np.random.default_rng(30)
WEIGHTS = _rng.normal(0, WINDOW**-0.5, (WINDOW, COMBOS))
SHIFTS = _rng.normal(0, 12**-0.5, COMBOS)


def windows(total: np.ndarray, t: np.ndarray, j: np.ndarray) -> np.ndarray:
    """The last WINDOW closes of each pair, from 0 at their lowest to 1 at their highest."""
    price = np.cumprod(1 + np.nan_to_num(total), axis=0)
    x = np.lib.stride_tricks.sliding_window_view(price, WINDOW, axis=0)[t - WINDOW + 1, j]
    low, high = x.min(axis=1, keepdims=True), x.max(axis=1, keepdims=True)
    return (x - low) / np.where(high > low, high - low, 1)


def inputs(x: np.ndarray) -> np.ndarray:
    """A constant, the closes, and the fixed combinations of them."""
    return np.column_stack([np.ones(len(x)), x, np.maximum((x - 0.5) @ WEIGHTS + SHIFTS, 0)])


def ready(total: np.ndarray, sessions: int = WINDOW) -> np.ndarray:
    return mean_of((~np.isnan(total)).astype(float), sessions) > 1 - 1e-9


def beats(gain: np.ndarray) -> np.ndarray:
    """0.5 where a sector does better than the median of the others, -0.5 where not, 0 unknown."""
    s, n = np.sort(gain, axis=1), (~np.isnan(gain)).sum(axis=1)
    odd, row = n % 2, np.arange(len(gain))
    # with an odd count, the one in the middle is compared with the mean of its two neighbours
    middle = (s[row, np.maximum((n - 1) // 2 - odd, 0)] + s[row, np.minimum(n // 2 + odd,
              gain.shape[1] - 1)]) / 2  # fmt: skip
    return np.where(np.isnan(gain) | (n < 3)[:, None], 0, (gain > middle[:, None]) - 0.5)


def solved(g: np.ndarray, c: np.ndarray) -> np.ndarray:
    """Coefficients for each penalty, from the products of inputs (g) and with the target (c)."""
    n = g[0, 0]
    mean, target = g[0] / n, c[0] / n
    cov = g / n - np.outer(mean, mean)
    sd = np.sqrt(np.diag(cov))
    sd = np.where(sd > 1e-6, sd, np.inf)  # what never moved says nothing
    value, vector = np.linalg.eigh(cov / np.outer(sd, sd))
    side = vector.T @ ((c / n - np.outer(mean, target)) / sd[:, None])
    out = np.stack([vector @ (side / (value + k)[:, None]) for k in PENALTIES]) / sd[:, None]
    out[:, 0] = target - np.einsum("i,kim->km", mean, out)
    return out


def scores(p: Panel, truth: Callable[[np.ndarray, np.ndarray], np.ndarray], at: np.ndarray):
    """Score of each sector at the sessions `at`, by map, and the penalty used by year and map.

    truth(t, j) gives the target of those pairs, one column by map. Each year learns from every
    session that ends its horizon before the year begins, with the penalty whose forecasts for the
    years since TRIED had the least squared error.
    """
    year, live = years_of(p.dates), ready(p.total)
    out, used, error, g, c, waiting = None, [], 0, 0, 0, (0, 0)
    for y in range(year[0], year[-1] + 1):
        rows = np.flatnonzero(year == y)
        beta = solved(g, c) if y >= TRIED else None
        now = at[year[at] == y]
        if len(now):
            best = np.argmin(error, axis=0)
            used.append(best)
            t, j = np.nonzero(live[now])
            if out is None:
                out = np.full((len(at), p.total.shape[1], c.shape[1]), np.nan)
            chosen = beta[best, :, np.arange(c.shape[1])].T
            out[np.searchsorted(at, now)[t], j] = inputs(windows(p.total, now[t], j)) @ chosen
        parts = []
        for some in (rows[:-GAP], rows[-GAP:]):  # the last ones are not known when the year ends
            t, j = np.nonzero(live[some])
            x = inputs(windows(p.total, some[t], j))
            parts.append((x.T @ x, x.T @ truth(some[t], j)))
        if beta is not None:
            fit = np.stack([(b * (parts[0][0] @ b - 2 * parts[0][1])).sum(axis=0) for b in beta])
            error = error + fit
        g, c = (a + b + d for a, b, d in zip((g, c), waiting, parts[0], strict=True))
        waiting = parts[1]
    return out, np.array(used)


def decisions(p: Panel) -> np.ndarray:
    """Every HORIZON sessions since FIRST, with a complete horizon even entering a day later."""
    first = np.flatnonzero(years_of(p.dates) >= FIRST)[0]
    return np.arange(first, len(p.dates) - LAG - HORIZON, HORIZON)


class Market(NamedTuple):
    at: np.ndarray
    live: np.ndarray  # by decision and sector
    known: np.ndarray  # live, and with the past gains too
    left: np.ndarray  # by decision, the matrix that takes the past gains out of a score
    gain: np.ndarray  # of the next HORIZON sessions, over all, by session and sector
    beaten: np.ndarray


def market(p: Panel, lag: int = LAG) -> Market:
    at = decisions(p)
    live = ready(p.total)[at]
    log = charts.accumulated(np.log1p(np.nan_to_num(p.total)))
    had = np.stack([(log[at + 1] - log[at + 1 - w]) for w in PAST], axis=2)
    known = live & ready(p.total, max(PAST))[at]
    left = np.zeros((len(at), live.shape[1], live.shape[1]))
    for i, k in enumerate(known):
        x = np.column_stack([np.ones(k.sum()), np.expm1(had[i, k])])
        left[i][np.ix_(k, k)] = np.eye(k.sum()) - x @ np.linalg.pinv(x)
    gain = charts.ahead(p.total, HORIZON, lag)
    some = ~np.isnan(gain)
    over = np.nan_to_num(gain - np.nansum(gain, axis=1, keepdims=True)
                         / np.maximum(some.sum(axis=1, keepdims=True), 1))  # fmt: skip
    return Market(at, live, known, left, over, beats(gain))


def books(m: Market, score: np.ndarray) -> dict[str, np.ndarray]:
    """Third with the best score less every sector: as it is, and without the past gains."""
    rest = np.einsum("tij,tj->ti", m.left, np.nan_to_num(score))
    out = {}
    for name, s, live in (("whole", score, m.live), ("rest", rest, m.known)):
        n = live.sum(axis=1, keepdims=True)
        rank = np.argsort(np.argsort(np.where(live, -s, np.inf), axis=1, kind="stable"), axis=1)
        top = np.round(n / 3)
        out[name] = (rank < top) / top - live / n
    return out


def displaced(w: np.ndarray, gain: np.ndarray) -> np.ndarray:
    """Mean gain of the whole table of positions moved by FAR periods or more, both ways."""
    a, b = (np.fft.rfft(x, axis=0) for x in (gain, w))
    n = len(w)
    return np.fft.irfft((a * b.conj()).sum(axis=1), n)[FAR : n - FAR + 1] / n


def test(w: np.ndarray, gain: np.ndarray, reps: int = REPS) -> dict:
    """The larger of the bootstraps by one and by three periods, and of displaced positions."""
    g = (w * gain).sum(axis=1)
    return charts.test(g, displaced(w, gain), np.arange(len(g)), len(g), reps)


def shuffled(n: int, rng) -> np.ndarray:
    """For each session, the one whose future it is given: no year-long block keeps its own."""
    known = n - LAG - HORIZON + 1  # the rest have no complete future, for anyone
    count, off = known // BLOCK, rng.integers(known)
    edge = np.linspace(0, known, count + 1).astype(int)
    order = np.arange(count)
    while (order == np.arange(count)).any():
        order = rng.permutation(count)
    place = (np.arange(known) + off) % known
    block = np.searchsorted(edge, place, side="right") - 1
    source = (edge[order[block]] + place - edge[block] - off) % known
    return np.concatenate([source, np.arange(known, n)])


def one_run(m: Market, score: np.ndarray, gain: np.ndarray, reps: int) -> list[tuple]:
    out = []
    for w in books(m, score).values():
        t = test(w, gain, reps)
        out.append((t["p"], t["p_bootstrap"], float((w * gain).sum(axis=1).mean())))
    return out


def validate(panels: dict[int, Panel] | None = None, maps: int = MAPS, reps: int = 2000) -> dict:
    """The whole procedure, learning included, when the future has nothing to do with the window."""
    x = []
    for k in CELLS:
        p = panels[k] if panels else sectors.load(k)
        m = market(p)
        # the same futures in both cells
        source = np.stack([shuffled(len(p.dates), np.random.default_rng([30, i]))
                           for i in range(maps)], axis=1)  # fmt: skip
        s, _ = scores(p, lambda t, j: m.beaten[source[t], j[:, None]], m.at)  # noqa: B023
        x.append([one_run(m, s[..., i], m.gain[source[m.at, i]], reps) for i in range(maps)])
    x = np.array(x)  # cell, map, question, (p, bootstrap, gain)
    out = {}
    for i, k in enumerate(CELLS):
        for q, name in enumerate(("whole", "rest")):
            worst, boot, gain = x[i, :, q].T
            out[f"{k} {name}"] = {
                "rejected": float((worst < 0.05).mean()),
                "bootstrap_alone": float((boot < 0.05).mean()),
                "mean": float(gain.mean()), "error": float(gain.std() / maps**0.5),
                "spread": float(gain.std()),
            }  # fmt: skip
    found = float(np.mean([any(fdr(list(row))) for row in x[:, :, 0, 0].T]))
    passed = found <= LIMIT and all(
        v["rejected"] <= LIMIT and v["bootstrap_alone"] <= LIMIT_BOOTSTRAP for v in out.values()
    )
    return {"passed": bool(passed), "any_discovery": found, "cells": out}


def shapes(total: np.ndarray) -> dict[str, np.ndarray]:
    """Four things that a drawing could say, by session and sector, over the others of the day."""
    live = ready(total)
    t, j = np.nonzero(live)
    x = windows(total, t, j)

    def like(turns: list[tuple[int, float]], least: float) -> np.ndarray:
        figure = np.interp(np.arange(WINDOW), *zip(*turns, strict=True))
        a, b = x - x.mean(axis=1, keepdims=True), figure - figure.mean()
        size = np.sqrt((a**2).sum(axis=1) * (b**2).sum())
        return np.maximum(a @ b / np.where(size > 0, size, 1) - least, 0)

    found = {
        "place": x[:, -1],
        "turn": (x[:, 30] - x[:, 0]) * (x[:, 30] - x[:, -1]),
        "double": like([(0, 1), (15, 0), (30, 0.6), (45, 0), (59, 0.8)], 0.5),
        "head_shoulders": like(
            [(0, 1), (10, 0.4), (20, 0.8), (30, 0), (40, 0.8), (50, 0.4), (59, 0.9)], 0.6
        ),
    }
    out = {}
    for name, v in found.items():
        s = np.zeros(total.shape)
        s[t, j] = v
        s -= s.sum(axis=1, keepdims=True) / np.maximum(live.sum(axis=1, keepdims=True), 1)
        out[name] = np.where(live, s, 0)
    return out


def planted(p: Panel, name: str, sizes: tuple[float, ...], maps: int, seed: int = 1) -> list[dict]:
    """What the model gets when who knew the shape would earn `sizes` a period.

    Real windows, futures shuffled as in the validation, and the effect added to them.
    """
    m, shape = market(p), shapes(p.total)[name]
    ideal = (books(m, shape[m.at])["whole"] * shape[m.at]).sum(axis=1).mean()
    raw = charts.ahead(p.total, HORIZON)
    source = [shuffled(len(raw), np.random.default_rng([seed, i])) for i in range(maps)]
    gains = [(s, e / ideal * shape) for e in sizes for s in source]
    beaten = np.stack([beats(raw[s] + more).astype(np.float32) for s, more in gains], axis=2)
    score, _ = scores(p, lambda t, j: beaten[t, j], m.at)
    rows = []
    for i, e in enumerate(sizes):
        runs = np.array([
            one_run(m, score[..., i * maps + k], (m.gain[s] + e / ideal * shape)[m.at], 1000)[0]
            for k, s in enumerate(source)
        ])  # fmt: skip
        rows.append({
            "sectors": p.total.shape[1], "shape": name, "perfect": e * 1e4,
            "model": runs[:, 2].mean() * 1e4, "error": runs[:, 2].std() / maps**0.5 * 1e4,
            "found": float((runs[:, 0] < LEVEL).mean()),
        })  # fmt: skip
    return rows


def learn(maps: int = 60) -> None:
    factors.show([
        row for k in CELLS for name in ("place", "turn", "double", "head_shoulders")
        for row in planted(sectors.load(k), name, (17e-4, 35e-4, 70e-4), maps)
    ])  # fmt: skip


def turnover(w: np.ndarray, live: np.ndarray, returns: np.ndarray) -> float:
    """Share of the money bought and sold in a period. The reference trades for free."""
    held = w + live / live.sum(axis=1, keepdims=True)
    return float(nations.traded(held, returns).sum(axis=1).mean())


def power() -> None:
    rows = []
    for k in CELLS:
        p = sectors.load(k)
        m = market(p)
        score, used = scores(p, lambda t, j: m.beaten[t, j][:, None], m.at)  # noqa: B023
        returns = charts.ahead(p.total, HORIZON)[m.at]
        for name, w in books(m, score[..., 0]).items():
            live = m.live if name == "whole" else m.known
            traded = turnover(w, live, returns)
            cost = traded * sectors.ONE_WAY
            g = (w * m.gain[m.at]).sum(axis=1)
            block = charts.block_error(g, np.arange(len(g)))
            shift = float(displaced(w, m.gain[m.at]).std())
            error, level = max(block, shift), LEVEL if name == "whole" else 0.05
            rows.append({
                "sectors": k, "book": name, "periods": len(g), "traded": traded,
                "cost": cost * 1e4, "error_blocks": block * 1e4, "error_displaced": shift * 1e4,
                "seen_at_80": charts.needed(error, level) * 1e4,
                "power": chance(cost, error, level),
            })  # fmt: skip
        print(k, "penalties by year:", [PENALTIES[i] for i in used[:, 0]])
    factors.show(rows)


def own(p: Panel) -> tuple[Market, dict[str, np.ndarray]]:
    """The market and the books of the model that learns from the real futures."""
    m = market(p)
    return m, books(m, scores(p, lambda t, j: m.beaten[t, j][:, None], m.at)[0][..., 0])


def interval(g: np.ndarray, reps: int) -> dict:
    """Mean and 95 % interval: the wider of those by one and by three periods."""
    n = np.arange(len(g))
    return max((charts.interval(g, n // k, reps) for k in (1, 3)),
               key=lambda x: x["ci_high"] - x["ci_low"])  # fmt: skip


def gain_without(p: Panel, j: int) -> float:
    m, book = own(charts.without(p, [j]))
    return float((book["whole"] * m.gain[m.at]).sum(axis=1).mean())


def evaluate(p: Panel, reps: int = REPS) -> dict:
    """Test, answers and description of one cell. Gains in fractions of the money, by period."""
    m, book = own(p)
    w, gain = book["whole"], m.gain[m.at]
    g, rest = ((book[k] * gain).sum(axis=1) for k in ("whole", "rest"))
    late = (w * market(p, LAG + 1).gain[m.at]).sum(axis=1)  # the same book, a day later
    mean, sign, year = g.mean(), np.sign(g.mean()), years_of(p.dates)[m.at]
    new = g[year >= charts.OLD]
    traded = turnover(w, m.live, charts.ahead(p.total, HORIZON)[m.at])
    cost = traded * sectors.ONE_WAY
    years = {int(y): float(g[year == y].mean()) for y in np.unique(year)}
    best = sorted(years, key=lambda y: sign * g[year == y].sum())[-3:]
    # The model learns again without each sector. Read by the new processes when they load numpy:
    # with a thread for every core in each of them, they stop one another.
    os.environ["OPENBLAS_NUM_THREADS"] = "3"
    with ProcessPoolExecutor(4, mp_context=get_context("spawn")) as pool:
        one_out = dict(zip(p.names, pool.map(partial(gain_without, p), range(len(p.names))),
                           strict=True))  # fmt: skip
    without = test(book["rest"], gain, reps)
    return test(w, gain, reps) | interval(g, reps) | {
        "periods": len(g), "displaced_mean": float(displaced(w, gain).mean()),
        "stable": charts.same_side(np.array(list(years.values())), sign),
        "later": bool(sign * late.mean() >= abs(mean) / 2),
        "since_1963": bool(sign * new.mean() >= abs(mean) / 2),
        "not_momentum": bool(sign * rest.mean() > 0 and without["p"] < 0.05),
        "pays": bool(mean > cost), "pays_at_1.5": bool(mean > 1.5 * cost),
        "traded": traded, "cost": cost, "later_mean": float(late.mean()),
        "since_1963_only": interval(new, reps), "rest": without | interval(rest, reps),
        "years_same_side": float(np.mean([sign * v > 0 for v in years.values()])),
        "best_years": best, "without_3_best_years": float(g[~np.isin(year, best)].mean()),
        "one_sector_out": dict(sorted(one_out.items(), key=lambda x: sign * x[1])),
        "decades": {int(d) * 10: float(g[year // 10 == d].mean()) for d in np.unique(year // 10)},
        "by_year": years,
    }  # fmt: skip


def decided(cells: dict[str, dict]) -> dict[str, dict]:
    """Discoveries over the cells together, and which ones meet every answer."""
    asked = ("exists", "stable", "later", "since_1963", "not_momentum", "pays")
    for r, exists in zip(cells.values(), fdr([r["p"] for r in cells.values()]), strict=True):
        r["exists"] = exists
        r["all"] = all(r[k] for k in asked)
    return cells


def h33() -> None:
    records = registry.records()
    last = [r["results"] for r in records if r["hypothesis"] == "H33.random"]
    if not last or not last[-1]["passed"]:
        raise SystemExit("the validation on shuffled futures did not pass")
    if any(r["hypothesis"] == "H33" for r in records):
        raise SystemExit("H33 has already run")
    out = decided({str(k): evaluate(sectors.load(k)) for k in CELLS})
    config = {"cells": CELLS, "reps": REPS, "penalties": PENALTIES, "copy": sectors.FROZEN,
              "end": sectors.MAP_END}  # fmt: skip
    registry.log("map", "H33", config, out)
    for k, v in out.items():
        print(k, v)


def random() -> None:
    if any(r["hypothesis"] == "H33.random" for r in registry.records()):
        raise SystemExit("the validation has already run, and is not repeated")
    out = validate()
    config = {"cells": CELLS, "maps": MAPS, "block": BLOCK, "limit": LIMIT,
              "penalties": PENALTIES, "copy": sectors.FROZEN, "end": sectors.MAP_END}  # fmt: skip
    registry.log("validation", "H33.random", config, out)
    for k, v in out.items():
        print(k, v)


COMMANDS = {"learn": learn, "random": random, "power": power, "H33": h33}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in COMMANDS:
        sys.exit(__doc__)
    COMMANDS[sys.argv[1]]()
