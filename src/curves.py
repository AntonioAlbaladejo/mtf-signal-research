"""Choosing maturities inside the government debt of each country (PROTOCOL §31, DATA §33).

    uv run python -m src.curves download   # the German curve by month, a dated copy
    uv run python -m src.curves quality    # months, gaps and interpolation, no gains
    uv run python -m src.curves fake       # carry that errors of the fitted curves would invent
    uv run python -m src.curves costs      # yearly cost of each book, by period
    uv run python -m src.curves power      # noise, assumed effect and power of each cell, no gains
    uv run python -m src.curves money      # error of whole contracts by size of the account
    uv run python -m src.curves random     # validation of H34 on random signs, logged, first
    uv run python -m src.curves H34        # H34, the map, logged, once

The curves of the United Kingdom, Japan and the United States come from the copy of src.bonds.
Output: data/curves/<YYYY-MM-DD>/, the files as published plus manifest.json.
"""

import csv
import hashlib
import io
import re
import sys
import zipfile
from datetime import UTC, date, datetime, timedelta
from typing import NamedTuple

import numpy as np
import polars as pl

from src import bonds, factors, indices, premia, registry
from src.binance import get
from src.cells import chance
from src.data import DATA
from src.stats import block_bootstrap, bootstrap_test

ROOT = DATA / "curves"
FROZEN = ("2026-12-27", "72174e91aeaf075205f1b613da5bcbbd65e8554823e954dceecf85f54ef760e2")
# parameters of the curve that the Bundesbank fits: exact at any maturity, unlike its rounded yields
PARAMETERS = ("B0", "B1", "B2", "B3", "T1", "T2")
SOURCES = {
    k: "https://api.statistiken.bundesbank.de/rest/data/BBSIS/"
    f"M.I.ZST.{k}.EUR.S1311.B.A604._Z.R.A.A._Z._Z.A?format=csv&lang=en"
    for k in PARAMETERS
}
SEALED = 2000  # the first year that no function returns
COUNTRIES = ("UK", "DE", "JP")  # they decide; the United States only checks the copy
FIRST = {"US": 1971 * 12 + 7, "UK": 1979 * 12, "DE": 1972 * 12 + 8, "JP": 1974 * 12 + 8}
NODES = np.array([2.0, 3.0, 5.0, 7.0, 9.0])
AGED = NODES - 1 / 12
STALE = 5  # days a curve may be older than the end of its month

WINDOW, WARM = 36, 12  # months behind the volatility of a book
TARGET = 0.05  # volatility a year of each country
CELLS = ("carry", "half")
PUBLISHED = {"carry": 0.68, "momentum": 0.46}  # Sharpe ratios in the United States
ASSUMED = {"carry": 0.45, "momentum": 0.31}  # two thirds, for each country
LEVEL, MIN_POWER = 0.05 / 2, 0.8
REPS, MAPS = 10_000, 2000
LIMIT, LIMIT_WORST = 0.058, 0.12


class Curve(NamedTuple):
    month: np.ndarray  # year * 12 + month - 1, without gaps: a month without data is nan
    now: np.ndarray  # yield of each maturity in NODES, a fraction
    aged: np.ndarray  # the same a month closer to its end
    short: np.ndarray  # rate a year, simple
    par: bool  # quoted as a bond with coupons at par, not as a zero-coupon one


def parse(name: str, raw: bytes) -> pl.DataFrame:
    rows = [line.split(",") for line in raw.decode("utf-8-sig").splitlines()]
    rows = [(date.fromisoformat(r[0] + "-01"), bonds._number(r[1])) for r in rows
            if re.fullmatch(r"\d{4}-\d\d", r[0])]  # fmt: skip
    return pl.DataFrame(rows, {"date": pl.Date, "value": pl.Float64}, orient="row").sort("date")


def download() -> None:
    out = ROOT / datetime.now(UTC).date().isoformat()
    if out.exists():
        raise FileExistsError(f"{out} exists, and snapshots are never overwritten")
    indices.store(out, SOURCES, {k: get(url) for k, url in SOURCES.items()}, parse)
    print(out, hashlib.sha256((out / "manifest.json").read_bytes()).hexdigest())


def svensson(p: np.ndarray, years: np.ndarray) -> np.ndarray:
    """Yield in percent, by row of six parameters and by maturity."""
    b0, b1, b2, b3, t1, t2 = (p[:, [k]] for k in range(6))
    a, c = years / t1, years / t2
    f, g = (1 - np.exp(-a)) / a, (1 - np.exp(-c)) / c
    return b0 + b1 * f + b2 * (f - np.exp(-a)) + b3 * (g - np.exp(-c))


def between(years: np.ndarray, values: np.ndarray, x: float) -> float:
    """Cubic through the four nearest published maturities; nan outside them."""
    if len(years) < 4 or not years.min() <= x <= years.max():
        return np.nan
    k = np.argsort(np.abs(years - x), kind="stable")[:4]
    y, v = years[k], values[k]
    return float(sum(v[i] * np.prod((x - np.delete(y, i)) / (y[i] - np.delete(y, i)))
                     for i in range(4)))  # fmt: skip


def last_curves(days: list[tuple[date, dict[float, float]]]) -> dict[int, tuple]:
    """month -> the last day whose curve is whole, and its yields in percent at NODES and AGED."""
    out = {}
    for day, curve in sorted(days, key=lambda d: d[0], reverse=True):
        month = day.year * 12 + day.month - 1
        end = (day.replace(day=1) + timedelta(32)).replace(day=1) - timedelta(1)
        if month in out or (end - day).days > STALE:
            continue
        years = np.array(sorted(y for y in curve if y <= 10))
        values = np.array([curve[y] for y in years])
        aged = [between(years, values, x) for x in AGED]
        if set(NODES) <= set(years) and np.isfinite(aged).all():
            out[month] = (day, [curve[y] for y in NODES], aged)
    return out


def _table(raw: bytes) -> list[dict[str, str]]:
    lines = list(csv.reader(raw.decode("utf-8-sig").splitlines()))
    head = next(r for r in lines if r and r[0] == "Date")
    return [dict(zip(head, r, strict=False)) for r in lines
            if r and re.fullmatch(r"\d{4}[-/]\d+[-/]\d+", r[0])]  # fmt: skip


def _day(text: str) -> date:
    return date(*map(int, re.split("[-/]", text)))


def daily(country: str, raw: dict[str, bytes]) -> list[tuple[date, dict[float, float]]]:
    """Published curves by day until the cut, as published."""
    if country == "UK":
        with zipfile.ZipFile(io.BytesIO(raw["boe"])) as z:
            books = [n for n in z.namelist() if n.endswith(".xlsx")]
            books = [n for n in books if int(re.search(r"_(\d{4})", n)[1]) < SEALED]
            days = [d for n in books
                    for d in bonds.boe_curves(zipfile.ZipFile(io.BytesIO(z.read(n))))]  # fmt: skip
    elif country == "JP":
        days = [(_day(r["Date"]), {float(y): v for y in range(1, 11)
                 if (v := bonds._number(r[f"{y}Y"])) is not None})
                for r in _table(raw["mof"])]  # fmt: skip
    else:
        names = ("BETA0", "BETA1", "BETA2", "BETA3", "TAU1", "TAU2")
        rows = [(_day(r["Date"]), [bonds._number(r[k]) for k in names])
                for r in _table(raw["fed"])]  # fmt: skip
        rows = [(d, p) for d, p in rows if None not in p and d.year < SEALED]
        years = np.r_[NODES, AGED]
        fitted = svensson(np.array([p for _, p in rows]), years)
        days = [(d, dict(zip(years, v, strict=True)))
                for (d, _), v in zip(rows, fitted, strict=True)]  # fmt: skip
    return [d for d in days if d[0].year < SEALED]


def by_month(d: pl.DataFrame) -> dict[int, tuple[date, float]]:
    """month -> last value published in it, with its day."""
    return {x.year * 12 + x.month - 1: (x, v) for x, v in d.drop_nulls().sort("date").iter_rows()}


def _load() -> dict[str, tuple[Curve, dict[int, date]]]:
    old = indices.verified(bonds.ROOT / bonds.FROZEN[0], bonds.FROZEN[1])
    german = indices.verified(ROOT / FROZEN[0], FROZEN[1])
    dollar = indices.verified(premia.ROOT / premia.FROZEN[0], premia.FROZEN[1])["IR3TIB01USM156N"]
    # an average of a month is known when it ends; the deposits are the last ones of the month
    rates = {
        "US": indices.parse_fred(dollar), "DE": bonds.parse("mark_3m", old["mark_3m"]),
        "UK": bonds.parse("EUDP3MGBP", old["EUDP3MGBP"]),
        "JP": bonds.parse("EUDP3MJPY", old["EUDP3MJPY"]),
    }  # fmt: skip
    out = {}
    for country in ("US", *COUNTRIES):
        month = np.arange(FIRST[country], SEALED * 12)
        now, aged = (np.full((len(month), len(NODES)), np.nan) for _ in range(2))
        if country == "DE":
            p = [by_month(parse(k, german[k])) for k in PARAMETERS]
            found = {m: (p[0][m][0], *np.split(np.log1p(svensson(
                np.array([[x[m][1] for x in p]]), np.r_[NODES, AGED])[0] / 100) * 100, 2))
                for m in month if all(m in x for x in p)}  # fmt: skip
        elif country == "US":
            found = {}
            for day, curve in daily(country, old):
                m = day.year * 12 + day.month - 1
                found[m] = (day, [curve[y] for y in NODES], [curve[y] for y in AGED])
        else:
            found = last_curves(daily(country, old))
        rate = by_month(rates[country])
        # the deposits skip March and April 1984: the last rate known serves for two months more
        rate = {m + k: rate[m] for k in (2, 1, 0) for m in rate}
        short = np.array([rate[m][1] / 100 if m in rate else np.nan for m in month])
        for i, m in enumerate(month):
            if m in found:
                now[i], aged[i] = np.array(found[m][1]) / 100, np.array(found[m][2]) / 100
        days = {m: v[0] for m, v in found.items() if m >= month[0]}
        out[country] = (Curve(month, now, aged, short, country == "JP"), days)
    return out


def load() -> dict[str, Curve]:
    """Country -> its curve by month until December 1999: the only read."""
    return {c: v[0] for c, v in _load().items()}


def gain(c: Curve, start: np.ndarray, end: np.ndarray, short: np.ndarray) -> np.ndarray:
    """Over the short rate, of a month in a bond bought at par or a zero bought at `start`."""
    if c.par:
        value = bonds.price(start, end, AGED, 2)
    else:
        value = np.exp(NODES * start - AGED * end)
    return value - 1 - short[:, None] / 12


def carry(c: Curve) -> np.ndarray:
    """What each maturity earns in the next month if the curve does not change."""
    return gain(c, c.now, c.aged, c.short)


def returns(c: Curve) -> np.ndarray:
    """What it earned from the end of each month to the end of the next one."""
    out = np.full(c.now.shape, np.nan)
    out[:-1] = gain(c, c.now[:-1], c.aged[1:], c.short[:-1])
    return out


def momentum(r: np.ndarray) -> np.ndarray:
    """Mean return of the twelve months before the end of each one, without the last of them."""
    out = np.full(r.shape, np.nan)
    for t in range(12, len(r)):
        out[t] = r[t - 12 : t - 1].mean(axis=0)
    return out


def duration(c: Curve) -> np.ndarray:
    if c.par:
        return (1 - (1 + c.now / 2) ** (-2 * NODES)) / c.now
    return np.broadcast_to(NODES, c.now.shape)


def neutral(signal: np.ndarray, years: np.ndarray) -> np.ndarray:
    """Weights from -1 to 1, with no duration in all, that add up the most signal."""
    if not np.isfinite(signal).all():
        return np.full(len(signal), np.nan)
    risk, need = -years.copy(), years.sum()
    for k in np.argsort(-signal / years, kind="stable"):
        more = min(2 * years[k], need)
        risk[k] += more
        need -= more
    return risk / years


def sized(w: np.ndarray, r: np.ndarray) -> np.ndarray:
    """Positions with a volatility of TARGET a year, by what they would have done in the past."""
    out = np.full(w.shape, np.nan)
    for t in range(len(w)):
        past = r[max(0, t - WINDOW) : t]
        past = past[np.isfinite(past).all(axis=1)]
        if len(past) >= WARM and np.isfinite(w[t]).all():
            out[t] = w[t] * TARGET / ((past @ w[t]) ** 2).mean() ** 0.5 / 12**0.5
    return out


def positions(c: Curve) -> dict[str, np.ndarray]:
    """Positions decided at the end of each month, by book."""
    r, years = returns(c), duration(c)
    w = {name: np.array([neutral(s, d) for s, d in zip(signal, years, strict=True)])
         for name, signal in (("carry", carry(c)), ("momentum", momentum(r)))}  # fmt: skip
    x = {name: sized(v, r) for name, v in w.items()}
    # not sized again: where both disagree the position is small, and stays small
    return x | {"half": (x["carry"] + x["momentum"]) / 2}


def late(x: np.ndarray) -> np.ndarray:
    """The positions of the month before."""
    return np.vstack([np.full((1, x.shape[1]), np.nan), x[:-1]])


def together(by_country: dict[str, tuple[np.ndarray, np.ndarray]]) -> tuple:
    """Months with any country, and the sum of those present, each at its own constant risk."""
    first = min(m[0] for m, _ in by_country.values())
    v = np.full((len(by_country), SEALED * 12 - first), np.nan)
    for row, (m, g) in zip(v, by_country.values(), strict=True):
        row[m - first] = g
    live = np.isfinite(v).any(axis=0)
    return np.arange(first, SEALED * 12)[live], np.nansum(v, axis=0)[live], v[:, live]


def _gains(delay: bool = False, data: dict[str, Curve] | None = None) -> dict[str, tuple]:
    """Book -> months, total and by country. Never print a mean or a sign from it."""
    out = {}
    data = {c: v for c, v in (data or load()).items() if c in COUNTRIES}
    for name in ("carry", "momentum", "half"):
        by = {}
        for country, c in data.items():
            x = positions(c)[name]
            by[country] = (c.month, ((late(x) if delay else x) * returns(c)).sum(axis=1))
        out[name] = together(by)
    return out


def error(total: np.ndarray, month: np.ndarray) -> dict[str, float]:
    """Standard error of the mean month, by months and by whole years, without its mean."""
    centred = total - total.mean()
    return {"months": float(block_bootstrap(centred, month, REPS, 0).std()),
            "years": float(block_bootstrap(centred, month // 12, REPS, 0).std())}  # fmt: skip


def power() -> dict[str, float]:
    prompt, rows, out = _gains(), [], {}
    for delay, books in ((False, prompt), (True, _gains(delay=True))):
        for name, (month, total, each) in books.items():
            sd = np.nanstd(each, axis=1, ddof=1)
            # correlation of both signals, in all their country-months
            a, b = (books[k][2].ravel() for k in ("carry", "momentum"))
            both = np.isfinite(a) & np.isfinite(b)
            r = float(np.corrcoef(a[both], b[both])[0, 1])
            half = sum(ASSUMED.values()) / (2 + 2 * r) ** 0.5
            sharpe = ASSUMED.get(name, half)
            held = np.isfinite(each).sum(axis=1)
            effect = sharpe * float(sd @ held) / 12**0.5 / len(month)
            e = error(total, month)
            worst = max(e.values())
            rows.append({
                "book": name + (" a month late" if delay else ""), "months": len(month),
                "country_months": int(held.sum()), 
                "vol": " ".join(f"{x * 12**0.5:.1%}" for x in sd),
                "corr": r, "error_months": e["months"] * 12e4, "error_years": e["years"] * 12e4,
                "sharpe": sharpe, "assumed": effect * 12e4,
                "power": chance(effect, worst, LEVEL) * 100,
                "with_0.30": chance(effect * 0.30 / sharpe, worst, LEVEL) * 100,
                "sharpe_seen_at_80": worst / effect * sharpe * 3.0830,
            })  # fmt: skip
            if not delay:
                out[name] = rows[-1]["power"] / 100
    factors.show(rows)
    for name, (_, _, each) in prompt.items():
        pairs = [(i, j) for i in range(3) for j in range(i)]
        print(name, "correlation between countries:", {
            f"{COUNTRIES[j]}-{COUNTRIES[i]}": round(float(np.corrcoef(
                each[:, np.isfinite(each[[i, j]]).all(axis=0)][[i, j]])[0, 1]), 2)
            for i, j in pairs})  # fmt: skip
    return out


def charged(country: str, month: np.ndarray, x: np.ndarray, year: int | None = None) -> np.ndarray:
    """Cost of each month: what changes hands, and four changes of contract a year on what is held.

    With `year`, at the prices of that one."""
    market = f"{country}10"
    side = np.array([premia.one_way(market, year or int(m) // 12) for m in month])
    held = np.nan_to_num(x)
    orders = np.abs(np.diff(held, axis=0, prepend=np.zeros((1, x.shape[1])))).sum(axis=1)
    return (orders + premia.ROLLS["bond"] / 12 * np.abs(held).sum(axis=1)) * side


def paid(data: dict[str, Curve], name: str, year: int | None = None) -> np.ndarray:
    """Cost of each month of the three countries, in the months that have a gain."""
    by = {}
    for country in COUNTRIES:
        c = data[country]
        x = positions(c)[name]
        live = np.isfinite((x * returns(c)).sum(axis=1))
        by[country] = (c.month, np.where(live, charged(country, c.month, x, year), np.nan))
    return together(by)[1]


def costs() -> None:
    rows, data = [], load()
    for name in CELLS:
        for year in (None, 2003):
            print(name, "three countries, bp a year, prices of", year or "each period",
                  round(paid(data, name, year).mean() * 12e4))  # fmt: skip
    for country, c in data.items():
        r = returns(c)
        for name, x in positions(c).items():
            live = np.isfinite((x * r).sum(axis=1))
            sd = (x * r).sum(axis=1)[live].std(ddof=1) * 12**0.5
            then, today = (charged(country, c.month, x, y)[live] * 12 for y in (None, 2003))
            early = c.month[live] < 1993 * 12
            moved = np.abs(np.diff(np.nan_to_num(x), axis=0)).sum(axis=1)[live[1:]].mean() * 12
            rows.append({
                "country": country, "book": name, "traded": moved,
                "held": np.abs(x[live]).sum(axis=1).mean(), "cost": then.mean() * 1e4,
                "in_sharpe": then.mean() / sd, "until_1992": then[early].mean() / sd,
                "since_1993": then[~early].mean() / sd, "prices_of_2003": today.mean() / sd,
            })  # fmt: skip
    factors.show(rows)


def invented(c: Curve, bp: float, keep: float, reps: int = 100, seed: int = 0) -> dict:
    """Sharpe ratio of each cell, decided on time and a month late, when nothing is worth more than
    the short rate and the curve is badly fitted.

    Each real curve is the true one of its month, and its next move is worth nothing on average. An
    error of `bp` in each whole maturity, independent of its neighbours and with a correlation of
    `keep` with the month before, is seen in the signals and in both prices. Only what the error
    adds to the gain is returned, never the gain itself.
    """
    rng, whole = np.random.default_rng(seed), np.arange(1.0, 11.0)
    # what an error at each whole maturity does to a yield between them
    mix = np.array([[between(whole, unit, x) for unit in np.eye(10)] for x in AGED])
    at = np.searchsorted(whole, NODES)
    years, r = duration(c), returns(c)
    clean = positions(c)
    sd = {k: np.nanstd((clean[k] * r).sum(axis=1), ddof=1) for k in CELLS}
    found = {k: [] for k in CELLS}
    for _ in range(reps):
        e = rng.normal(size=(len(r), 10)) * bp / 1e4
        for t in range(1, len(e)):
            e[t] = keep * e[t - 1] + (1 - keep**2) ** 0.5 * e[t]
        x = positions(c._replace(now=c.now + e[:, at], aged=c.aged + e @ mix.T))
        false = np.full(r.shape, np.nan)
        false[:-1] = years[:-1] * (e[:-1, at] - AGED / NODES * (e[1:] @ mix.T))
        false[~np.isfinite(r)] = np.nan
        for k in CELLS:
            found[k].append([np.nanmean((y * false).sum(axis=1)) for y in (x[k], late(x[k]))])
    return {k: np.mean(v, axis=0) / sd[k] * 12**0.5 for k, v in found.items()}


def fake() -> None:
    rows, data = [], load()
    for bp in (1, 3, 5):
        for keep in (0.0, 0.5, 0.9):
            by = [invented(data[country], bp, keep) for country in COUNTRIES]
            row = {"error_bp": bp, "keeps": keep}
            for k in CELLS:
                for i, when in enumerate(("", " late")):
                    row[k + when] = "  ".join(f"{x[k][i]:.2f}" for x in by)
            rows.append(row)
    print("Sharpe ratio invented in", *COUNTRIES)
    factors.show(rows)


def test(total: np.ndarray, month: np.ndarray, reps: int = REPS, seed: int = 0) -> dict:
    """Two-sided, the larger p-value of the bootstraps by months and by whole years."""
    t = [bootstrap_test(total, b, "two-sided", reps, seed) for b in (month, month // 12)]
    return max(t, key=lambda x: x["p"]) | {"p_months": t[0]["p"], "p_years": t[1]["p"]}


def validate(count: int = MAPS, reps: int = 2000) -> dict:
    """Maps in which each whole year keeps or changes its sign at random, the same for each cell."""
    books = _gains()
    rng, p = np.random.default_rng(1), np.empty((count, len(CELLS)))
    for i in range(count):
        sign = rng.choice([-1.0, 1.0], size=SEALED)
        for j, name in enumerate(CELLS):
            month, total, _ = books[name]
            p[i, j] = test(total * sign[month // 12], month, reps, i)["p"]
    out = {"p_below_0.05": dict(zip(CELLS, (p < 0.05).mean(axis=0).tolist(), strict=True)),
           "all_cells": float((p < 0.05).mean()),
           "discovery": float((p <= LEVEL).any(axis=1).mean())}  # fmt: skip
    return out | {"passed": bool((p < 0.05).mean(axis=0).max() <= LIMIT_WORST
                                 and max(out["all_cells"], out["discovery"]) <= LIMIT)}  # fmt: skip


def fixed(c: Curve) -> np.ndarray:
    """Gain of each month of the average positions of the country, always held."""
    x, r = positions(c)["half"], returns(c)
    live = np.isfinite((x * r).sum(axis=1))
    return np.where(live, (x[live].mean(axis=0) * r).sum(axis=1), np.nan)


def evaluate(data: dict[str, Curve], reps: int = REPS) -> dict:
    """The test of `half`, its answers and what is described next to them. Gains a year."""
    books, delayed = _gains(data=data), _gains(True, data)["half"][1]
    month, total, each = books["half"]
    earned = month + 1  # decided at the end of a month, earned in the next one
    year = earned // 12

    def boot(values: np.ndarray, months: np.ndarray) -> dict:
        t = test(values, months, reps)
        return t | {k: t[k] * 12 for k in ("effect", "ci_low", "ci_high")}

    def part(of: np.ndarray) -> dict:
        live = np.isfinite(of).any(axis=0)
        return boot(np.nansum(of, axis=0)[live], month[live])

    t, cost = boot(total, month), paid(data, "half")
    years = {str(y): float(total[year == y].sum()) for y in np.unique(year)}
    whole = [years[str(y)] for y in np.unique(year) if (year == y).sum() == 12]
    countries = {c: part(each[[k]]) for k, c in enumerate(COUNTRIES)}
    held = together({c: (data[c].month, fixed(data[c])) for c in COUNTRIES})[1]
    late_gain, moving = float(delayed.mean() * 12), float((total - held).mean() * 12)
    best = np.argsort([years[k] for k in years])[-3:]
    young = each.copy()
    young[COUNTRIES.index("JP"), earned < 1986 * 12] = np.nan
    us = (positions(data["US"])["carry"] * returns(data["US"])).sum(axis=1)
    copy = float(np.nanmean(us) / np.nanstd(us, ddof=1) * 12**0.5)
    answers = {
        "exists": bool(t["p"] <= LEVEL and t["effect"] > 0),
        "stable": bool(np.mean(np.array(whole) > 0) >= 2 / 3
                       and sum(x["effect"] > 0 for x in countries.values()) >= 2),
        "a_month_later": bool(t["effect"] > 0 and late_gain >= t["effect"] / 2),
        "not_fixed": bool(moving > 0 and moving >= t["effect"] / 2),
        "pays": bool(t["effect"] > cost.mean() * 12),
    }  # fmt: skip
    described = {
        "carry alone": boot(books["carry"][1], books["carry"][0]),
        "momentum alone": boot(books["momentum"][1], books["momentum"][0]),
        "a month later": boot(delayed, _gains(True, data)["half"][0]),
        "average positions": boot(held, month), "what changes": boot(total - held, month),
        **{f"without {c}": part(np.delete(each, k, axis=0)) for k, c in enumerate(COUNTRIES)},
        "without the 3 best years": boot(*(v[~np.isin(year, np.unique(year)[best])]
                                           for v in (total, month))),
        "without Japan before 1986": part(young),
        **{f"{d}0s": boot(total[year // 10 == d], month[year // 10 == d])
           for d in np.unique(year // 10)},
        "after costs": boot(total - cost, month),
        "after costs of 1.5 times": boot(total - 1.5 * cost, month),
        "after costs at prices of 2003": boot(total - paid(data, "half", 2003), month),
    }  # fmt: skip
    return t | {
        "answers": answers, "all": all(answers.values()), "cost": float(cost.mean() * 12),
        "a_month_later": late_gain, "moving": moving, "years": years,
        "positive_years": [int(np.sum(np.array(whole) > 0)), len(whole)], "countries": countries,
        "sharpe": {c: x["effect"] / float(np.nanstd(each[k], ddof=1) * 12**0.5)
                   for k, (c, x) in enumerate(countries.items())},
        "copy": copy, "good_copy": copy >= PUBLISHED["carry"] / 2, "described": described,
    }  # fmt: skip


def random() -> None:
    if any(r["hypothesis"] == "H34.random" for r in registry.records()):
        raise SystemExit("the validation has already run, and is not repeated")
    out = validate()
    config = {"cells": CELLS, "maps": MAPS, "limits": (LIMIT, LIMIT_WORST), "level": LEVEL,
              "copies": (bonds.FROZEN, FROZEN, premia.FROZEN), "end": SEALED}  # fmt: skip
    registry.log("validation", "H34.random", config, out)
    print(out)


def h34() -> None:
    records = registry.records()
    last = [r["results"] for r in records if r["hypothesis"] == "H34.random"]
    if not last or not last[-1]["passed"]:
        raise SystemExit("the validation on random signs did not pass")
    if any(r["hypothesis"] == "H34" for r in records):
        raise SystemExit("H34 has already run")
    out = evaluate(load())
    config = {"book": "half", "level": LEVEL, "reps": REPS, "end": SEALED,
              "copies": (bonds.FROZEN, FROZEN, premia.FROZEN)}  # fmt: skip
    registry.log("map", "H34", config, out)
    for k, v in out.items():
        if isinstance(v, dict):
            print(k)
            for name, x in v.items():
                print(f"  {name:30}", x)
        else:
            print(k, v)


def money() -> None:
    """German book of the three maturities with futures, in whole contracts of 100,000 euros."""
    c = load()["DE"]
    use = [0, 2, 4]  # 2, 5 and 9 years: Schatz, Bobl and Bund
    r, s = returns(c)[:, use], carry(c)[:, use]
    w = np.array([neutral(x, NODES[use]) for x in s])
    live = np.isfinite((w * r).sum(axis=1))
    w, r = w[live], r[live]
    sd = (w * r).sum(axis=1).std() * 12**0.5
    rows = []
    for contracts in (1, 2, 3, 4, 5, 10, 20):
        off = np.round(w * contracts) / contracts - w
        rows.append({
            "most_contracts": contracts, "vol_of_book": sd * 100,
            "error_share": (off * r).sum(axis=1).std() * 12**0.5 / sd * 100,
            # two countries that do not move together, for an account with 10 % of volatility
            "account": contracts * 1e5 * sd * 2**0.5 / 0.10,
        })  # fmt: skip
    factors.show(rows)


def quality() -> None:
    rows, data = [], _load()
    for country, (c, days) in data.items():
        whole = np.isfinite(c.now).all(axis=1) & np.isfinite(c.short)
        r = np.isfinite(returns(c)).all(axis=1)
        name = [f"{m // 12}-{m % 12 + 1:02d}" for m in c.month]
        first = int(np.argmax(whole))
        rows.append({
            "country": country, "curves_from": name[int(np.argmax(np.isfinite(c.now[:, 0])))],
            "usable_from": name[first], "usable": int(whole.sum()), "returns": int(r.sum()),
            "carry_book": int(np.isfinite(positions(c)["carry"] * returns(c)).all(axis=1).sum()),
            "half_book": int(np.isfinite(positions(c)["half"] * returns(c)).all(axis=1).sum()),
            "missing_after": " ".join(n for n, ok in zip(name[first:], whole[first:], strict=True)
                                      if not ok),
            "unchanged": int((np.abs(np.diff(c.now, axis=0)) < 1e-9).all(axis=1).sum()),
        })  # fmt: skip
        if country != "DE":
            day = [d.day for d in days.values()]
            print(country, "earliest day used in a month:", min(day))
    factors.show(rows)
    # the published yields against the fitted curve, and the interpolation at a month less
    old = indices.verified(bonds.ROOT / bonds.FROZEN[0], bonds.FROZEN[1])
    german = indices.verified(ROOT / FROZEN[0], FROZEN[1])
    table = [by_month(parse(k, german[k])) for k in PARAMETERS]
    months = data["DE"][0].month
    p = np.array([[x[m][1] for x in table] for m in months])
    print("months with a parameter at its limit of 30, by decade:",
          {d * 10: int((np.abs(p[months // 120 == d, 1:4]) >= 30).any(axis=1).sum())
           for d in (197, 198, 199)})  # fmt: skip
    ends = by_month(bonds.parse("bundesbank", old["bundesbank"]))
    gap = [abs(ends[m][1] - round(float(svensson(x[None], np.array([10.0]))[0, 0]), 2))
           for m, x in zip(months, p, strict=True) if m in ends]  # fmt: skip
    print(f"month less last day, 10 years, {len(gap)} months: at most {max(gap):.3f} points")
    whole = np.arange(1.0, 11.0)
    fitted, exact = (np.log1p(svensson(p, y) / 100) for y in (whole, AGED))
    off = np.array([[between(whole, row, x) for x in AGED] for row in fitted]) - exact
    print("price error of interpolating, bp, by maturity: deviation",
          (off * AGED).std(axis=0).round(5) * 1e4, "largest",
          np.abs(off * AGED).max(axis=0).round(5) * 1e4)  # fmt: skip


COMMANDS = {"download": download, "quality": quality, "fake": fake, "costs": costs,
            "power": power, "money": money, "random": random, "H34": h34}  # fmt: skip

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in COMMANDS:
        sys.exit(__doc__)
    COMMANDS[sys.argv[1]]()
