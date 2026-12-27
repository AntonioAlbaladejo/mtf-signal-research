"""The payment cycle at the end of the month in US stocks (PROTOCOL §32).

    uv run python -m src.paycycle quality   # months, sessions and closures, no gains
    uv run python -m src.paycycle power     # noise, assumed effect and power of each cell, no gains
    uv run python -m src.paycycle random    # H35 validation on maps without effect, logged, first
    uv run python -m src.paycycle H35       # H35, the map, logged, once
    uv run python -m src.paycycle strategy  # best chance of a strategy in the sealed years

T is the last session of a month, and every window is counted in sessions from it.
"""

import sys
from datetime import date

import numpy as np
import polars as pl

from src import indices, registry
from src.cells import MIN_POWER, chance
from src.stats import N, bootstrap_test, expected_max, fdr

# What each part serves, the end excluded. Nothing from 2014 on has a loader here.
PARTS = {"map": (date(1926, 7, 1), date(1980, 1, 1)), "copy": (date(1980, 1, 1), date(2014, 1, 1))}
FIRST, SPLIT = 1927, 1952  # first year of the map, and the last one of its first half
FALL = (-8, -4)
# cell -> sessions of the rise, and the published difference in return a day
CELLS = {
    "cycle": ((-3, 3), (77 / 7 + 17 / 5) * 1e-4),
    "before": ((-3, -1), (25 / 3 + 37 / 5) * 1e-4),
}
# published gain a day over the average day in T-8..T-4, T-3..T-1 and T..T+3
PROFILE = {(-8, -4): -37e-4 / 5, (-3, -1): 25e-4 / 3, (0, 3): (48 - 25) * 1e-4 / 4}
SHARE = 2 / 3  # of the published figure
LEVEL = 0.05 / len(CELLS)
COST = 3.1e-4  # round trip, DATA §15
FUTURES = 2.8e-4  # the same with futures, for a strategy
DELAYS = ((1968, 5), (1962, 4), (1953, 3), (1933, 2), (0, 1))  # from each year, sessions to deliver
BACK = 21  # random dates: T moves back 0 to 20 sessions
STRETCH = 63  # sessions of each piece of a made-up market
REPS, MAPS = 10_000, 2_000
LIMIT, LIMIT_WORST, DRIFT = 0.058, 0.12, 0.5e-4
REGISTERED = ("cycle", "before")
TRIAL = 10  # the next strategy
# case -> months with the United States alone, with three other regions alone, and with the four
SEALED = {"US 2014-2026": (147, 0, 0), "regions 1990-2026": (0, 428, 0), "all": (0, 281, 147)}
ABROAD = 2  # times the cost of the United States (INDICES §5)


def load(part: str = "map") -> pl.DataFrame:
    """date, r (over the bill) and total, daily fractions, for the years of `part` alone."""
    start, end = PARTS[part]
    d = indices.research().filter(pl.col("date").is_between(start, end, closed="left"))
    return d.select("date", r="mkt_rf", total=pl.col("mkt_rf") + pl.col("rf"))


def month_ends(dates: pl.Series, first: int = FIRST) -> tuple[np.ndarray, np.ndarray]:
    """Row of each T, and of the T after it. The last month of the data has no T of its own.

    That is what leaves out a month that is still open; `load` ends with a month, so the last `next`
    is a true one.
    """
    m = dates.dt.year().to_numpy() * 12 + dates.dt.month().to_numpy()
    t = np.flatnonzero(np.diff(m))
    after = np.append(t[1:], len(m) - 1)
    keep = dates.dt.year().to_numpy()[t] >= first
    return t[keep], after[keep]


def mean_day(r: np.ndarray, t: np.ndarray, a, b) -> np.ndarray:
    """Mean of r from T+a to T+b, both included; a and b may differ by month."""
    if (t + a).min() < 0 or (t + b).max() >= len(r):
        raise ValueError("a window leaves the data")
    c = np.concatenate([[0.0], np.cumsum(r)])
    return (c[t + b + 1] - c[t + a]) / (b - a + 1)


def gap(r: np.ndarray, t: np.ndarray, cell: str) -> np.ndarray:
    """Mean day of the rise less mean day of the fall, at each T."""
    return mean_day(r, t, *CELLS[cell][0]) - mean_day(r, t, *FALL)


def around(r: np.ndarray, t: np.ndarray, cell: str) -> np.ndarray:
    """Months x BACK: the gap with T where it is (column 0) and moved back 1 to 20 sessions."""
    return np.stack([gap(r, t - k, cell) for k in range(BACK)], axis=1)


def draws(years: np.ndarray, reps: int, seed: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The random choices of the three methods: months, whole years and dates."""
    rng, n, y = np.random.default_rng(seed), len(years), len(np.unique(years))
    size = (reps, n)
    return rng.integers(0, n, size), rng.integers(0, y, (reps, y)), rng.integers(0, BACK, size)


def spreads(g: np.ndarray, years: np.ndarray, d: tuple) -> dict[str, np.ndarray]:
    """What the mean of column 0 could be by chance, around zero, by each method."""
    v = g[:, 0] - g[:, 0].mean()
    _, y = np.unique(years, return_inverse=True)
    total, n = np.bincount(y, v), np.bincount(y)
    return {
        "months": v[d[0]].mean(axis=1),
        "years": total[d[1]].sum(axis=1) / n[d[1]].sum(axis=1),
        "dates": g[np.arange(len(g)), d[2]].mean(axis=1),
    }


def p_value(g: np.ndarray, years: np.ndarray, d: tuple) -> float:
    """Two-sided, the largest of the three methods."""
    est = abs(g[:, 0].mean())
    return max(((np.abs(s) >= est).sum() + 1) / (len(s) + 1) for s in spreads(g, years, d).values())


def made_up(r: np.ndarray, rng) -> np.ndarray:
    """Stretches of real sessions, without the mean, in random order on the same calendar."""
    starts = rng.integers(0, len(r) - STRETCH + 1, len(r) // STRETCH + 1)
    return (r - r.mean())[(starts[:, None] + np.arange(STRETCH)).ravel()[: len(r)]]


def answers(r: np.ndarray, t: np.ndarray, after: np.ndarray, years: np.ndarray, cell: str) -> dict:
    """The answers of a cell but for the discovery."""
    g, (a, b) = gap(r, t, cell), CELLS[cell][0]
    by_year = np.array([g[years == y].mean() for y in np.unique(years)])
    rise, fall = (mean_day(r, t, *w).mean() for w in ((a, b), FALL))
    other = mean_day(r, t, 4, after - t - 9).mean()
    extra = (b - a + 1) * (rise - r[t[0] + FALL[0] :].mean())
    halves = g[years <= SPLIT].mean(), g[years > SPLIT].mean()
    return {
        "effect": g.mean(), "positive_years": int((by_year > 0).sum()), "years": len(by_year),
        "halves": halves, "rise": rise, "fall": fall, "other": other, "extra": extra,
        "answers": {"stable": bool((by_year > 0).mean() >= 2 / 3 and min(halves) > 0),
                    "both_parts": bool(fall < other < rise), "pays": bool(extra > COST)},
    }  # fmt: skip


def data() -> tuple[pl.Series, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    d = load()
    t, after = month_ends(d["date"])
    return d["date"], d["r"].to_numpy(), t, after, d["date"].dt.year().to_numpy()[t]


def quality() -> None:
    """Calendar of the map: counts and dates, never a return."""
    dates, r, t, after, years = data()
    day = dates.to_numpy().astype("datetime64[D]")
    month = dates.dt.truncate("1mo").value_counts().sort("date")[1:]
    short = month.sort("count")[0]
    gaps = np.diff(day).astype(int)
    inside = [str(day[i]) for i in np.flatnonzero(gaps > 4)
              if ((t + FALL[0] <= i) & (i < t + 3)).any()]  # fmt: skip
    print(f"{len(t)} months, {day[t[0]]} to {day[t[-1]]}, {len(np.unique(years))} years")
    print(f"shortest month: {short['date'][0]:%Y-%m}, {short['count'][0]} sessions")
    print(f"other days between two windows: {(after - t - 12).min()} to {(after - t - 12).max()}")
    print(f"T on a Friday: {(dates.dt.weekday().to_numpy()[t] == 5).sum()}")
    print(f"months with a Saturday in the windows: {saturdays(dates, t).sum()}")
    print(f"missing returns: {np.isnan(r).sum()}; repeated dates: {len(day) - len(np.unique(day))}")
    print(f"last session before a closure of over 4 days, inside a window: {inside}")
    n = delay(years)
    print("months by sessions to deliver:", {k: int((n == k).sum()) for k in range(1, 6)})


def saturdays(dates: pl.Series, t: np.ndarray) -> np.ndarray:
    return mean_day((dates.dt.weekday() == 6).to_numpy().astype(float), t, FALL[0], 3) > 1e-9


def delay(years: np.ndarray) -> np.ndarray:
    return np.array([next(n for start, n in DELAYS if y >= start) for y in years])


def planted(r: np.ndarray, t: np.ndarray, share: float) -> np.ndarray:
    """`r` with a share of the published gain of each part of the cycle added to its sessions."""
    r = r.copy()
    for (a, b), size in PROFILE.items():
        r[(t[:, None] + np.arange(a, b + 1)).ravel()] += share * size
    return r


def power() -> None:
    """Noise with the mean removed, and how often the assumed effect would give every answer."""
    _, r, t, after, years = data()
    d = draws(years, REPS, 0)
    for c, (_, published) in CELLS.items():
        sd = {k: s.std() for k, s in spreads(around(r, t, c), years, d).items()}
        error = max(sd.values())
        by_share = {f: chance(f * published, error, LEVEL) for f in (SHARE, 1 / 2, 1 / 3)}
        print(f"{c}: assumed {SHARE * published * 1e4:.1f} bp a day, error",
              {k: f"{v * 1e4:.2f}" for k, v in sd.items()},
              "| power", {f"{k:.2f}": f"{v:.0%}" for k, v in by_share.items()},
              "| enters" if by_share[SHARE] >= MIN_POWER else "| cannot be known")  # fmt: skip
    rng = np.random.default_rng(5)
    markets = [made_up(r, rng) for _ in range(MAPS)]
    quick = draws(years, 1_000, 6)
    for f in (SHARE, 1 / 2, 1 / 3):
        for c in CELLS:
            rows = []
            for m in markets:
                x = planted(m, t, f)
                a = answers(x, t, after, years, c)
                found = a["effect"] > 0 and p_value(around(x, t, c), years, quick) < LEVEL
                rows.append([found, *a["answers"].values(), found and all(a["answers"].values())])
            names = ("found", "stable", "both_parts", "pays", "all")
            share = np.mean(rows, axis=0)
            print(f"made-up markets with {f:.2f} of the published, {c}:",
                  {k: f"{v:.0%}" for k, v in zip(names, share, strict=True)})  # fmt: skip


def validate(r: np.ndarray, t: np.ndarray, years: np.ndarray, maps: int = MAPS) -> dict:
    """Maps without the effect through the whole test: random signs by year, and made-up markets."""
    rng, d = np.random.default_rng(2), draws(years, 2_000, 1)
    _, y = np.unique(years, return_inverse=True)
    real = {c: around(r, t, c) for c in REGISTERED}

    def signs() -> list[np.ndarray]:
        s = rng.choice([-1.0, 1.0], y.max() + 1)[y][:, None]
        return [np.column_stack([g[:, 0] - g[:, 0].mean(), g[:, 1:]]) * s for g in real.values()]

    def markets() -> list[np.ndarray]:
        m = made_up(r, rng)
        return [around(m, t, c) for c in REGISTERED]

    out = {}
    for kind in (signs, markets):
        p, mean = np.empty((maps, len(REGISTERED))), np.empty((maps, len(REGISTERED)))
        for i in range(maps):
            gs = kind()
            p[i] = [p_value(g, years, d) for g in gs]
            mean[i] = [g[:, 0].mean() for g in gs]
        alarms, found = (p < 0.05).mean(axis=0), float(np.mean([any(fdr(list(x))) for x in p]))
        drift = mean.mean(axis=0)
        out[kind.__name__] = {
            "alarms": dict(zip(REGISTERED, alarms.tolist(), strict=True)), "any_discovery": found,
            "drift": dict(zip(REGISTERED, drift.tolist(), strict=True)),
            "passed": bool(alarms.max() <= LIMIT_WORST and max(alarms.mean(), found) <= LIMIT
                           and np.abs(drift).max() <= DRIFT),
        }  # fmt: skip
    return {"passed": all(v["passed"] for v in out.values())} | out


def described(dates: pl.Series, r: np.ndarray, t: np.ndarray, after, years, cell: str) -> dict:
    """Next to the answers, deciding nothing (PROTOCOL §32)."""
    g, n, up = gap(r, t, cell), delay(years), CELLS[cell][0][1]
    c = np.concatenate([[0.0], np.cumsum(r**2)])
    k = t + FALL[0]  # the volatility of the 63 sessions before the first of the fall
    vol = np.sqrt((c[k] - c[k - 63]) / 63)
    friday, saturday = dates.dt.weekday().to_numpy()[t] == 5, saturdays(dates, t)
    views = {
        "in daily volatilities": g / vol,
        "windows moved with the delivery": mean_day(r, t, -n, up) - mean_day(r, t, -n - 5, -n - 1),
        "T to T+3 less other days": mean_day(r, t, 0, 3) - mean_day(r, t, 4, after - t - 9),
    }
    parts = {"T on a Friday": friday, "T on another day": ~friday, "with Saturdays": saturday,
             "without Saturdays": ~saturday}  # fmt: skip
    parts |= {f"{x}s": years // 10 * 10 == x for x in np.unique(years // 10 * 10)}
    out = {name: bootstrap_test(v, years, "two-sided", REPS) for name, v in views.items()}
    return out | {k: bootstrap_test(g[m], years[m], "two-sided", REPS) for k, m in parts.items()}


def copy_of_study() -> dict:
    """Mean gain of both windows in July 1995 to 2013, bill included, against the published one."""
    d = load("copy")
    t, _ = month_ends(d["date"], 1995)
    t = t[d["date"].to_numpy()[t] >= np.datetime64("1995-07-01")]
    x = d["total"].to_numpy()
    fall, rise = 5 * mean_day(x, t, *FALL).mean(), 7 * mean_day(x, t, -3, 3).mean()
    return {"fall": fall, "rise": rise,
            "good": bool(max(abs(fall + 17e-4), abs(rise - 77e-4)) <= 10e-4)}  # fmt: skip


def over_holding(r: np.ndarray, t: np.ndarray, after: np.ndarray) -> np.ndarray:
    """Gain of T-3 to T+3 at each T over as many average sessions of its cycle."""
    return 7 * (mean_day(r, t, -3, 3) - mean_day(r, t, FALL[0], after - t - 9))


def ceiling(gain: float, sd: float, months: tuple[int, int, int], together: float) -> dict:
    """Chance of the Deflated Sharpe Ratio alone, a month at a time and markets at equal weight."""
    books = ((1, 1), (3, ABROAD), (4, (1 + 3 * ABROAD) / 4))  # markets, times the cost
    n = sum(months)
    net = sum(k * (gain - FUTURES * c) for k, (_, c) in zip(months, books, strict=True)) / n
    var = sum(k * (1 + (m - 1) * together) / m for k, (m, _) in zip(months, books, strict=True))
    error = sd * var**0.5 / n
    z = expected_max(TRIAL) + N.inv_cdf(0.95)
    return {"net_bp": net * 1e4, "sharpe": net / (error * n**0.5) * 12**0.5,
            "chance": N.cdf(net / error - z)}  # fmt: skip


def strategy() -> None:
    """Noise of 1980-2013 with the mean removed, for years and regions that stay sealed."""
    d = load("copy")
    t, after = month_ends(d["date"], 1980)
    keep = t + FALL[0] >= 0
    x = over_holding(d["r"].to_numpy(), t[keep], after[keep])
    published = sum((b - a + 1) * v for (a, b), v in PROFILE.items() if a > FALL[0])
    print(f"{len(x)} months, sd {x.std(ddof=1) * 1e4:.0f} bp; published {published * 1e4:.0f} bp")
    for name, months in SEALED.items():
        for share in (SHARE, 1 / 3):
            for together in (0.6, 0.3):
                out = ceiling(share * published, x.std(ddof=1), months, together)
                print(f"{name}, {share:.2f} of the published, correlation {together}:",
                      {k: round(v, 2) for k, v in out.items()})  # fmt: skip


def main() -> None:
    dates, r, t, after, years = data()
    config = {"cells": REGISTERED, "level": LEVEL, "copy": indices.FROZEN, "cost": COST}
    if sys.argv[1] == "random":
        out = validate(r, t, years)
        registry.log("validation", "H35.random", config | {"maps": MAPS, "limit": LIMIT}, out)
        print(out)
        return
    records = registry.records()
    last = [x["results"] for x in records if x["hypothesis"] == "H35.random"]
    if not last or not last[-1]["passed"]:
        raise SystemExit("the validation did not pass")
    if any(x["hypothesis"] == "H35" for x in records):
        raise SystemExit("H35 has already run")
    d, out = draws(years, REPS, 0), {}
    for c in REGISTERED:
        out[c] = answers(r, t, after, years, c) | {"p": p_value(around(r, t, c), years, d)}
        out[c]["interval"] = bootstrap_test(gap(r, t, c), years, "two-sided", REPS)
        out[c]["described"] = described(dates, r, t, after, years, c)
    for x, found in zip(out.values(), fdr([x["p"] for x in out.values()]), strict=True):
        x["answers"]["found"] = bool(found and x["effect"] > 0)
        x["all"] = all(x["answers"].values())
    out["copy of the study"] = copy_of_study()
    registry.log("map", "H35", config | {"reps": REPS}, out)
    print(out)


COMMANDS = {"quality": quality, "power": power, "random": main, "H35": main,
            "strategy": strategy}  # fmt: skip

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in COMMANDS:
        sys.exit(__doc__)
    COMMANDS[sys.argv[1]]()
