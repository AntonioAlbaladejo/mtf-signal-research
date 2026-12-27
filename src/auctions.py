"""Japanese government bonds around their auctions, a map (PROTOCOL §33). Sealed from 2021.

    uv run python -m src.auctions download  # lists of auctions of Japan and Germany, a dated copy
    uv run python -m src.auctions quality   # auctions, dates and overlaps, no gains
    uv run python -m src.auctions power     # noise, costs and power, no gains, 40 s
    uv run python -m src.auctions random    # H36 validation on maps without effect, logged, first
    uv run python -m src.auctions H36       # H36, the map, logged, once

An auction is a pair of positions: its maturity in Panel.years and its session in Panel.dates.
"""

import hashlib
import io
import sys
from datetime import UTC, date, datetime, timedelta
from typing import NamedTuple

import numpy as np
import polars as pl
from python_calamine import CalamineWorkbook

from src import bonds, curves, indices, registry
from src.binance import get
from src.cells import MIN_POWER, chance
from src.data import DATA
from src.stats import bootstrap_test

ROOT = DATA / "auctions"
FROZEN = ("2026-12-27", "f92391580d668aa2f265ef01a70da6ded8cfbdff87ce4eb662d5e4f1af0e81da")
SOURCES = {
    "japan": "https://www.mof.go.jp/english/policy/jgbs/auction/past_auction_results/"
    "Auction_Results_for_JGBs.xls",
    "germany": "https://www.deutsche-finanzagentur.de/fileadmin/user_upload/"
    "Institutionelle-investoren/auktionen/emissionshistorie_en.xlsx",
}
YEARS = (5, 10, 20, 30)
START, FIRST, END = date(1986, 12, 1), date(1989, 4, 1), date(2021, 1, 1)  # END is excluded
SPLIT = 2004  # last year of the first half
SIDE, BACK = 5, 63  # sessions on each side, and of the volatility before them
PUBLISHED = ((8.89, 16.24), (22.54, 34.48), (23.84, 49.75))  # gain and daily volatility, bp
SHARES = {"two thirds": 0.12, "half": 0.09, "a third": 0.06}
ASSUMED = SHARES["two thirds"]
LEVEL = 0.05
ORDERS, COST = 4, 1.5e-4  # one order, in a ten-year bond (DATA §11)
STRETCH = 63
REPS, QUICK, MAPS = 10_000, 1_000, 2_000
LIMIT, DRIFT = 0.058, 0.005


class Panel(NamedTuple):
    dates: np.ndarray  # datetime64[D]
    r: np.ndarray  # maturity x session: gain since the session before, 0 without a yield
    first: np.ndarray  # first session of each maturity with a gain
    cost: np.ndarray  # of one order, as a fraction of the bond


def parse(name: str, raw: bytes) -> pl.DataFrame:
    """A published list -> date and years to maturity of each auction held. Never its prices."""
    book = CalamineWorkbook.from_filelike(io.BytesIO(raw))
    out = []
    if name == "japan":
        for y in YEARS:
            (sheet,) = [s for s in book.sheet_names if s.strip() == f"{y}年債"]
            rows = book.get_sheet_by_name(sheet).to_python()
            head = next(r for r in rows if "Auction Date" in r)
            day = head.index("Auction Date")
            sold = next(i for i, h in enumerate(head) if str(h).startswith("Amounts of Bids Acc"))
            out += [(_day(r[day]), y) for r in rows
                    if isinstance(r[sold], float) and r[sold] > 0 and _day(r[day])]  # fmt: skip
    else:
        for r in book.get_sheet_by_index(0).to_python():
            if str(r[6]).replace(" ", "") == "10Y" and str(r[9]).strip() == "Auc":
                out.append((_day(r[1]), 10))
    return pl.DataFrame(out, {"date": pl.Date, "years": pl.Int64}, orient="row").sort("date")


def _day(cell) -> date | None:
    if isinstance(cell, float):
        return date(1899, 12, 30) + timedelta(int(cell))
    return cell.date() if isinstance(cell, datetime) else cell if isinstance(cell, date) else None


def download() -> None:
    out = ROOT / datetime.now(UTC).date().isoformat()
    if out.exists():
        raise FileExistsError(f"{out} exists, and snapshots are never overwritten")
    indices.store(out, SOURCES, {n: get(u) for n, u in SOURCES.items()}, parse)
    print(out, hashlib.sha256((out / "manifest.json").read_bytes()).hexdigest())


def panel(d: pl.DataFrame, years: tuple[int, ...], per_year: int) -> Panel:
    """Gains of bonds bought at par each session, from their yields. One column for each maturity.

    Interest and financing are left out: five sessions of each go on both sides of the difference.
    """
    y = d.select(str(k) for k in years).to_numpy().T.astype(float)
    t = np.array(years)[:, None]
    r = np.zeros_like(y)
    r[:, 1:] = bonds.price(y[:, :-1], y[:, 1:], t, per_year) - 1
    known = np.isfinite(r) & (np.arange(y.shape[1]) > 0)
    first = known.argmax(axis=1)
    if any(not k[f:].all() for k, f in zip(known, first, strict=True)):
        raise ValueError("a yield is missing inside a series")

    def duration(y, t):
        return (
            bonds.price(y, y - 5e-5, t, per_year) - bonds.price(y, y + 5e-5, t, per_year)
        ) / 1e-4

    ten = duration(y[years.index(10)], 10.0)
    cost = COST * duration(y, t) / ten
    return Panel(d["date"].to_numpy().astype("datetime64[D]"), np.where(known, r, 0), first,
                 np.nan_to_num(cost))  # fmt: skip


def load(country: str = "japan") -> tuple[Panel, pl.DataFrame]:
    """Gains and auctions until December 2020: the only read for research. The rest is sealed."""
    if country == "japan":
        raw = indices.verified(bonds.ROOT / bonds.FROZEN[0], bonds.FROZEN[1])
        rows = [
            (curves._day(x["Date"]), *(bonds._number(x[f"{y}Y"]) for y in YEARS))
            for x in curves._table(raw["mof"])
        ]
        schema = {"date": pl.Date} | {str(y): pl.Float64 for y in YEARS}
        d = pl.DataFrame(rows, schema, orient="row").sort("date")
        d = d.filter(pl.col("date") >= START).with_columns(pl.exclude("date") / 100)
        years, per_year, since = YEARS, 2, FIRST
    else:
        d = bonds.load()["DE"].select("date", pl.col("yield").alias("10")).drop_nulls()
        years, per_year, since = (10,), 1, date(1999, 1, 1)
    d = d.filter(pl.col("date") < END)
    a = parse(country, indices.verified(ROOT / FROZEN[0], FROZEN[1])[country])
    return panel(d, years, per_year), a.filter(pl.col("date").is_between(since, END, closed="left"))


def held(p: Panel, a: pl.DataFrame, years: tuple[int, ...] = YEARS) -> tuple:
    """Maturity and session of every auction on a day with a yield, and which ones can be used."""
    a = a.unique().sort("date", "years")
    m = np.array([years.index(y) for y in a["years"]])
    day = a["date"].to_numpy().astype("datetime64[D]")
    i = np.searchsorted(p.dates, day)
    there = p.dates[np.minimum(i, len(p.dates) - 1)] == day
    m, i = m[there], i[there]
    return m, i, usable(p, m, i)


def usable(p: Panel, m, i) -> np.ndarray:
    return (i - SIDE - BACK + 1 >= p.first[m]) & (i + SIDE < len(p.dates))


def sides(r: np.ndarray, shift: int = 0) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """At every session: gain of the 5 before (it included), of the 5 after, and volatility before.

    `shift` = 1 counts the session itself as after. Sessions too close to the ends are nan.
    """
    n = r.shape[1]
    c = np.pad(np.cumsum(r, axis=1), ((0, 0), (1, 0)))
    q = np.pad(np.cumsum(r * r, axis=1), ((0, 0), (1, 0)))
    before, after, vol = (np.full_like(r, np.nan) for _ in range(3))
    e = np.arange(SIDE + BACK, n - SIDE + 1)  # sessions before e, and from e on
    a = e - SIDE
    k = e - 1 + shift
    ok = k < n
    e, a, k = e[ok], a[ok], k[ok]
    before[:, k], after[:, k] = c[:, e] - c[:, a], c[:, e + SIDE] - c[:, e]
    mean = (c[:, a] - c[:, a - BACK]) / BACK
    vol[:, k] = np.sqrt(np.maximum((q[:, a] - q[:, a - BACK]) / BACK - mean**2, 0))
    return before, after, vol


def gains(r: np.ndarray, shift: int = 0) -> np.ndarray:
    """What an auction at every session would have given, in units of its noise."""
    before, after, vol = sides(r, shift)
    with np.errstate(divide="ignore", invalid="ignore"):
        return (after - before) / (vol * (2 * SIDE) ** 0.5)


def elsewhere(p: Panel, m, i, near: int = 99) -> list[np.ndarray]:
    """For each auction, the flat positions of its random dates: calendar alone.

    A month of its own year, at the session of the month of another auction of its maturity, held
    at most `near` years apart.
    """
    month = p.dates.astype("datetime64[M]").astype(int)
    start = np.searchsorted(month, month[i])
    place, year = i - start, month[i] // 12
    out = []
    for k, y in zip(m, year, strict=True):
        spots = place[(m == k) & (np.abs(year - y) <= near)]
        months = np.arange(y * 12, y * 12 + 12)
        s, e = np.searchsorted(month, months), np.searchsorted(month, months, "right")
        j = (s[:, None] + spots)[s[:, None] + spots < e[:, None]]
        out.append(k * len(month) + j[usable(p, np.full(len(j), k), j)])
    return out


class Draws(NamedTuple):
    """Random choices, made once: they depend on the calendar alone."""

    blocks: dict  # method -> block of each auction, and blocks drawn
    dates: np.ndarray  # reps x auctions, flat positions


def draws(p: Panel, m, i, reps: int, seed: int, near: int = 99) -> Draws:
    rng, blocks = np.random.default_rng(seed), {}
    for name, unit in (("months", "M"), ("years", "Y")):
        _, b = np.unique(p.dates[i].astype(f"datetime64[{unit}]"), return_inverse=True)
        blocks[name] = b, rng.integers(0, b.max() + 1, (reps, b.max() + 1))
    spots = [rng.choice(x, reps) for x in elsewhere(p, m, i, near)]
    return Draws(blocks, np.stack(spots, axis=1).astype(np.int32))


def spreads(z: np.ndarray, everywhere: np.ndarray, d: Draws) -> dict[str, np.ndarray]:
    """What the mean of z could be by chance, by each method."""
    v, out = z - z.mean(), {}
    for name, (b, drawn) in d.blocks.items():
        total, n = np.bincount(b, v), np.bincount(b)
        out[name] = total[drawn].sum(axis=1) / n[drawn].sum(axis=1)
    return out | {"dates": everywhere.ravel()[d.dates].mean(axis=1)}


def p_value(z: np.ndarray, everywhere: np.ndarray, d: Draws) -> float:
    """Two-sided, the largest of the three methods."""
    est = abs(z.mean())
    return float(max(((np.abs(s) >= est).sum() + 1) / (len(s) + 1)
                     for s in spreads(z, everywhere, d).values()))  # fmt: skip


def outside(p: Panel, m, i) -> np.ndarray:
    """Sessions out of every window of their maturity, with a volatility before them."""
    free = np.ones(p.r.shape, bool)
    for k in range(1 - SIDE, SIDE + 1):
        ok = (i + k >= 0) & (i + k < free.shape[1])
        free[m[ok], i[ok] + k] = False
    session = np.arange(free.shape[1])
    return free & np.stack([usable(p, np.full(len(session), k), session) for k in range(len(free))])


def answers(p: Panel, r: np.ndarray, m, i, free: np.ndarray) -> dict:
    """The answers of the cell but for the discovery. `r` may be a made-up copy of p.r."""
    before, after, vol = sides(r)
    s, noise = vol[m, i], vol[m, i] * (2 * SIDE) ** 0.5
    z = (after[m, i] - before[m, i]) / noise
    year = p.dates.astype("datetime64[Y]").astype(int) + 1970
    y = year[i]
    with np.errstate(divide="ignore", invalid="ignore"):
        x = np.where(free, r / vol, 0)
    flat = (year - year[0] + np.arange(len(r))[:, None] * (np.ptp(year) + 1)).ravel()
    other = np.bincount(flat, x.ravel()) / np.maximum(np.bincount(flat, free.ravel()), 1)
    other = other[y - year[0] + m * (np.ptp(year) + 1)].mean()
    fall, rise = (before[m, i] / s).mean() / SIDE, (after[m, i] / s).mean() / SIDE
    cost = (ORDERS * p.cost[m, i] / noise).mean()
    by_year = np.array([z[y == k].mean() for k in np.unique(y)])
    halves = [z[y <= SPLIT].mean(), z[y > SPLIT].mean()]
    return {
        "effect": z.mean(), "positive_years": int((by_year > 0).sum()), "years": len(by_year),
        "halves": halves, "fall": fall, "rise": rise, "other": other, "cost": cost,
        "answers": {"stable": bool((by_year > 0).mean() >= 2 / 3 and min(halves) > 0),
                    "both_parts": bool(fall < other < rise), "pays": bool(z.mean() > cost)},
    }  # fmt: skip


def made_up(p: Panel, rng) -> np.ndarray:
    """Stretches of real sessions without their mean, in random order, on the same calendar."""
    out, cut = np.zeros_like(p.r), p.first.max()
    for a, b in ((1, cut), (cut, p.r.shape[1])):  # before and after the last maturity starts
        real = p.r[:, a:b] - p.r[:, a:b].mean(axis=1, keepdims=True)
        n = b - a
        starts = rng.integers(0, n - STRETCH + 1, n // STRETCH + 1)
        out[:, a:b] = real[:, (starts[:, None] + np.arange(STRETCH)).ravel()[:n]]
    return out


def planted(r: np.ndarray, m, i, size: float) -> np.ndarray:
    """`r` with an effect of `size` at each auction, half as a fall and half as a recovery."""
    step = size * sides(r)[2][m, i] * (2 * SIDE) ** 0.5 / (2 * SIDE)
    r = r.copy()
    for k in range(1 - SIDE, SIDE + 1):
        np.add.at(r, (m, i + k), step if k > 0 else -step)
    return r


def book(r: np.ndarray, m, i) -> float:
    """Error of the mean if days were independent, all the positions of a day added first."""
    w = np.zeros_like(r)
    size = 1 / (sides(r)[2][m, i] * (2 * SIDE) ** 0.5 * len(i))
    for k in range(1 - SIDE, SIDE + 1):
        np.add.at(w, (m, i + k), size if k > 0 else -size)
    day = (w * r).sum(axis=0)[(w != 0).any(axis=0)]
    return float(day.std() * len(day) ** 0.5)


def data(country: str = "japan") -> tuple[Panel, np.ndarray, np.ndarray, np.ndarray]:
    """The panel, the auctions that count, and the sessions out of every window."""
    p, a = load(country)
    m, i, ok = held(p, a, YEARS if country == "japan" else (10,))
    return p, m[ok], i[ok], outside(p, m, i)


def quality() -> None:
    """Counts and dates. Never a gain."""
    for country, years in (("japan", YEARS), ("germany", (10,))):
        p, a = load(country)
        m, i, ok = held(p, a, years)
        print(f"{country}: {a.height} auctions, {a.height - a.unique().height} repeated,",
              f"{a.unique().height - len(i)} without a yield that day,",
              f"{(~ok).sum()} without the sessions around, {ok.sum()} used in",
              len(np.unique(p.dates[i[ok]].astype("datetime64[M]"))), "months")  # fmt: skip
        free, vol = outside(p, m, i), sides(p.r)[2]
        print("  auctions with no volatility before:", int((vol[m[ok], i[ok]] == 0).sum()))
        month = p.dates.astype("datetime64[M]")
        place = i - np.searchsorted(month, month[i])
        left = np.searchsorted(month, month[i], "right") - 1 - i
        for k, y in enumerate(years):
            w = (m == k) & ok
            x, turn = i[w], ((place < SIDE) | (left < SIDE))[w]
            print(f"  {y} years: {len(x)}, {p.dates[x[0]]} to {p.dates[x[-1]]};",
                  f"windows that touch the next: {(np.diff(x) < 2 * SIDE).sum()};",
                  "session of the month, quartiles", np.quantile(place[w], (0.25, 0.5, 0.75)),
                  f"; end of a month inside the window: {turn.mean():.0%};",
                  f"other days: {free[k].sum()}")  # fmt: skip
        days = np.zeros(len(p.dates), int)
        for k in range(1 - SIDE, SIDE + 1):
            np.add.at(days, i[ok] + k, 1)
        print("  sessions by windows open that day:", np.bincount(days).tolist())


def periods(p: Panel, i) -> dict[str, np.ndarray]:
    day = p.dates[i]
    cuts = {"since April 1999": "1999-04-01", "since April 2013": "2013-04-04",
            "since September 2016": "2016-09-21"}  # fmt: skip
    out = {k: day >= np.datetime64(v) for k, v in cuts.items()}
    out |= {k.replace("since", "before"): ~v for k, v in out.items()}
    decade = (day.astype("datetime64[Y]").astype(int) + 1970) // 10 * 10
    return out | {f"{x}s": decade == x for x in np.unique(decade)}


def parts(p: Panel, m, i) -> dict[str, np.ndarray]:
    return {f"{y} years": m == k for k, y in enumerate(YEARS)} | periods(p, i)


def errors(p: Panel, m, i, reps: int = REPS) -> dict[str, float]:
    everywhere = gains(p.r)
    d = draws(p, m, i, reps, 0)
    return {k: float(s.std()) for k, s in spreads(everywhere[m, i], everywhere, d).items()}


def simulate(p: Panel, m, i, free, size: float, maps: int = MAPS) -> dict[str, float]:
    """How often made-up markets with an effect of `size` give each answer."""
    rng, d, rows = np.random.default_rng(5), draws(p, m, i, QUICK, 6), []
    for _ in range(maps):
        x = planted(made_up(p, rng), m, i, size)
        a, everywhere = answers(p, x, m, i, free), gains(x)
        found = a["effect"] > 0 and p_value(everywhere[m, i], everywhere, d) < LEVEL
        rows.append([found, *a["answers"].values(), found and all(a["answers"].values())])
    names = ("found", "stable", "both_parts", "pays", "all")
    return dict(zip(names, np.mean(rows, axis=0).tolist(), strict=True))


def power() -> None:
    """Noise with the mean removed, costs, and how often the assumed effect would be found."""
    p, m, i, free = data()
    published = np.mean([g / s for g, s in PUBLISHED]) / (2 * SIDE) ** 0.5
    print(f"published {published:.3f}, two thirds {published * 2 / 3:.3f}, assumed {ASSUMED}")
    noise = sides(p.r)[2][m, i] * (2 * SIDE) ** 0.5
    cost, everywhere = ORDERS * p.cost[m, i], gains(p.r)
    for name, w in ({"japan": np.ones(len(m), bool)} | parts(p, m, i)).items():
        sd = errors(p, m[w], i[w])
        print(f"{name}: {w.sum()} auctions, noise {noise[w].mean() * 1e4:.0f} bp, error",
              {k: f"{v:.4f}" for k, v in sd.items()}, f"daily book {book(p.r, m[w], i[w]):.4f},",
              "power", {k: f"{chance(v, max(sd.values()), LEVEL):.0%}" for k, v in SHARES.items()},
              f"cost {cost[w].mean() * 1e4:.1f} bp, {(cost / noise)[w].mean():.3f}")  # fmt: skip
        if name == "japan":
            formula = chance(ASSUMED, max(sd.values()), LEVEL)
    # what random dates keep of an effect: planted without any noise
    flat = np.zeros_like(p.r)
    for k in range(1 - SIDE, SIDE + 1):
        np.add.at(flat, (m, i + k), 1 if k > 0 else -1)
    before, after, _ = sides(flat)
    kept = {n: (after - before).ravel()[draws(p, m, i, QUICK, 0, n).dates].mean() for n in (99, 2)}
    print("kept by random dates, by years apart:",
          {k: f"{v / (after - before)[m, i].mean():.0%}" for k, v in kept.items()})  # fmt: skip
    assert np.isfinite(everywhere[m, i]).all()
    g, gm, gi, _ = data("germany")
    sd = errors(g, gm, gi)
    print(f"germany: {len(gi)} auctions, error", {k: f"{v:.4f}" for k, v in sd.items()},
          {k: f"{chance(v, max(sd.values()), LEVEL):.0%}" for k, v in SHARES.items()})  # fmt: skip
    for name, size in SHARES.items():
        out = simulate(p, m, i, free, size)
        print(f"made-up markets, {name}:", {k: f"{v:.1%}" for k, v in out.items()}, flush=True)
        if size == ASSUMED:
            enters = min(formula, out["found"]) >= MIN_POWER
    print("enters" if enters else "cannot be known")


def validate(p: Panel, m, i, maps: int = MAPS) -> dict:
    """Maps without effect through the whole test: random signs by year, and made-up markets."""
    rng, d = np.random.default_rng(2), draws(p, m, i, QUICK, 1)
    real = gains(p.r)
    mean = real[m, i].mean()
    year = p.dates.astype("datetime64[Y]").astype(int)

    def signs() -> tuple[np.ndarray, np.ndarray]:
        s = rng.choice([-1.0, 1.0], np.ptp(year) + 1)[year - year[0]]
        return (real[m, i] - mean) * s[i], real * s

    def markets() -> tuple[np.ndarray, np.ndarray]:
        g = gains(made_up(p, rng))
        return g[m, i], g

    out = {}
    for kind in (signs, markets):
        pairs = [(p_value(z, g, d), z.mean()) for z, g in (kind() for _ in range(maps))]
        alarms = float(np.mean([x < LEVEL for x, _ in pairs]))
        drift = float(np.mean([x for _, x in pairs]))
        out[kind.__name__] = {"alarms": alarms, "drift": drift,
                              "passed": alarms <= LIMIT and abs(drift) <= DRIFT}  # fmt: skip
    return {"passed": all(v["passed"] for v in out.values())} | out


def described(p: Panel, m, i) -> dict:
    """Next to the answers, deciding nothing (PROTOCOL §33)."""

    def test(z, days):
        return bootstrap_test(z, days.astype("datetime64[Y]").astype(int), "two-sided", REPS)

    everywhere = gains(p.r)
    z, late = everywhere[m, i], gains(p.r, shift=1)[m, i]
    out = {k: test(z[w], p.dates[i[w]]) for k, w in parts(p, m, i).items()}
    out["its day counted as after"] = test(late, p.dates[i])
    out["p with dates of the two years around"] = p_value(
        z, everywhere, draws(p, m, i, REPS, 0, near=2)
    )
    g, gm, gi, _ = data("germany")
    return out | {"germany": test(gains(g.r)[gm, gi], g.dates[gi])}


def main() -> None:
    p, m, i, free = data()
    config = {"cell": "japan", "level": LEVEL, "lists": FROZEN, "yields": bonds.FROZEN,
              "end": str(END)}  # fmt: skip
    if sys.argv[1] == "random":
        out = validate(p, m, i)
        registry.log("validation", "H36.random", config | {"maps": MAPS, "limit": LIMIT}, out)
        print(out)
        return
    records = registry.records()
    last = [x["results"] for x in records if x["hypothesis"] == "H36.random"]
    if not last or not last[-1]["passed"]:
        raise SystemExit("the validation did not pass")
    if any(x["hypothesis"] == "H36" for x in records):
        raise SystemExit("H36 has already run")
    everywhere, out = gains(p.r), answers(p, p.r, m, i, free)
    z = everywhere[m, i]
    out["p"] = p_value(z, everywhere, draws(p, m, i, REPS, 0))
    out["answers"]["found"] = out["p"] < LEVEL and out["effect"] > 0
    out["all"] = all(out["answers"].values())
    out["interval"] = bootstrap_test(z, p.dates[i].astype("datetime64[Y]").astype(int),
                                     "two-sided", REPS)  # fmt: skip
    out["described"] = described(p, m, i)
    registry.log("map", "H36", config | {"reps": REPS}, out)
    print(out)


COMMANDS = {"download": download, "quality": quality, "power": power, "random": main, "H36": main}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in COMMANDS:
        sys.exit(__doc__)
    COMMANDS[sys.argv[1]]()
