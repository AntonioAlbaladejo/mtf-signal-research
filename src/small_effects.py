"""H20: two small published effects in one book, at equal risk (HYPOTHESES.md, INDICES §10).

uv run python -m src.small_effects random    # validation on displaced positions, logged; before H20
uv run python -m src.small_effects H20       # the research period, logged
uv run python -m src.small_effects holdout   # the sealed period, once; only if H20 passed

Rebalancing (Harvey, Mazzoleni and Melone) holds stocks against the 10-year note before pension
funds rebalance. The VIX piece (Simon and Campasano) sells VIX futures above the index and buys
them below it, hedged with stocks.
"""

import argparse
import json
import math
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import numpy as np
import polars as pl

from src import flows, markets, registry
from src.carry import criteria
from src.stats import max_drawdown

START = date(1997, 9, 10)  # the first session of the rebalancing study
VIX_START = date(2007, 1, 1)  # 2006 only fits the first hedge
SEALED = markets.HOLDOUT_START.date()
YEAR = 252  # sessions
# Notional of the rebalancing piece, and VIX futures points per unit of capital: 10 % of annual
# volatility each over the research period, 9.24 % and 9.20 points at one unit
SIZE = {"rebalancing": 1.08, "vix": 0.0109}
DELTAS = np.arange(26) / 1000
RESCALE = 0.015  # the study's divisor of the threshold signal
MIN_DAYS, ROLL, HOLD = 10, 0.10, 5  # business days to expiry, points a day, sessions held
GAP = 10  # calendar days without sessions: the unread months before the sealed period
TRIAL, BOOKS, MAX_REJECTED = 8, 2000, 0.06
MAX_DRAWDOWN = 0.30


def par(coupon: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Price of a 10-year bond with semiannual coupons, per unit of face value."""
    v = (1 + y / 2) ** -20
    return coupon / y * (1 - v) + v


def panel(data: dict) -> pl.DataFrame:
    """Per session: excess returns of stocks (`eq`) and of the 10-year par note (`bond`), both zero
    after a gap, the sessions left in the month, and from 2011 the stock moves around the close."""
    d = data["us"].join(data["dgs10"], on="date", how="left").sort("date")
    d = d.with_columns(pl.col("yield").forward_fill() / 100).drop_nulls("yield")
    day, y = d["date"].to_numpy(), d["yield"].to_numpy()
    days = np.r_[0, np.diff(day).astype(int)]
    bond = np.r_[0, par(y[:-1], y[1:]) - 1 + y[:-1] * days[1:] / 365] - d["rf"].to_numpy()
    gap = (days > GAP) | (np.arange(len(days)) == 0)
    # the exchange publishes its calendar; where the data stop, the weekdays left stand in for it
    month = day.astype("datetime64[M]")
    ends = np.r_[gap[1:], True]
    left = np.zeros(len(day), int)
    for i in range(len(day) - 1, -1, -1):
        if ends[i]:
            left[i] = np.busday_count(
                day[i] + np.timedelta64(1, "D"),
                (month[i] + np.timedelta64(1, "M")).astype("datetime64[D]"),
            )
        elif month[i] == month[i + 1]:
            left[i] = left[i + 1] + 1
    d = d.with_columns(
        eq=pl.Series(np.where(gap, 0, d["mkt_rf"].to_numpy())),
        bond=pl.Series(np.where(gap, 0, bond)),
        gap=pl.Series(gap),
        left=pl.Series(left),
    )
    local = pl.col("time").dt.convert_time_zone(markets.NY)
    minute = local.dt.hour().cast(pl.Int32) * 60 + local.dt.minute()

    def quote(hour: int, past: int) -> pl.Expr:  # the last one in the five minutes up to then
        at = minute.is_between(hour * 60 + past - 4, hour * 60 + past)
        return pl.col("close").filter(at).sort_by(pl.col("time").filter(at)).last()

    spx = data["spx"].group_by(date=local.dt.date())
    spx = spx.agg(a=quote(15, 30), b=quote(16, 0), c=quote(16, 10)).collect()
    moves = spx.select(
        "date",
        last=(pl.col("b") / pl.col("a") - 1).fill_null(0.0),
        late=(pl.col("c") / pl.col("b") - 1).fill_null(0.0),
    )
    return (
        d.join(moves, on="date", how="left")
        .sort("date")
        .with_columns(pl.col("last", "late").fill_null(0.0))
    )


def drift(w, eq, bond):
    return w * (1 + eq) / (w * (1 + eq) + (1 - w) * (1 + bond))


def weights(p: pl.DataFrame, seen: np.ndarray | None = None) -> np.ndarray:
    """The rebalancing piece's stock weight decided at each close, minus that of the note.

    `seen` is the stock return known when deciding, if not that of the close.
    """
    eq, bond, gap, left = (p[c].to_numpy() for c in ("eq", "bond", "gap", "left"))
    seen = eq if seen is None else seen
    w, c = np.full(len(DELTAS), 0.6), 0.6
    out, calendar = np.zeros(len(eq)), np.zeros(len(eq))
    for i in range(len(eq)):
        first = i > 0 and left[i - 1] == 0
        w = np.where((np.abs(w - 0.6) >= DELTAS) | gap[i], 0.6, w)
        c = 0.6 if first or gap[i] else c
        threshold = (drift(w, seen[i], bond[i]) - 0.6).mean()
        now = drift(c, seen[i], bond[i]) - 0.6
        w, c = drift(w, eq[i], bond[i]), drift(c, eq[i], bond[i])
        calendar[i] = c - 0.6
        month_end = 0.0
        if left[i] < 5:
            month_end = -np.sign(now)
        elif first and i >= 4 and not gap[i - 3 : i + 1].any():
            month_end = np.sign(calendar[i - 4])  # the fourth session from the end
        out[i] = (-threshold / RESCALE + month_end) / 2
    return out


def rate(table: dict[int, float], days: pl.Series) -> np.ndarray:
    """One-way cost on each date; zero before the first year of the table."""
    first = min(table)
    return np.array([flows.one_way(table, d) if d.year >= first else 0.0 for d in days])


def held(position: np.ndarray, lag: int = 1) -> np.ndarray:
    """Positions decided at a close, as held over the sessions that end `lag` closes later."""
    return np.r_[np.zeros(lag), position[: len(position) - lag]]


def rebalancing(
    p: pl.DataFrame, lag: int = 1, late: bool = False, early: bool = False
) -> pl.DataFrame:
    """The piece per session: position held, return of one unit, gross and cost. `late` fills
    stocks at 16:10 and `early` decides with the price of 15:30, both from 2011."""
    seen = (1 + p["eq"].to_numpy()) / (1 + p["last"].to_numpy()) - 1 if early else None
    pos = held(weights(p, seen), lag)
    unit = (p["eq"] - p["bond"]).to_numpy()
    trade = np.diff(pos, prepend=0.0)
    gross = pos * unit
    if late:  # bought (sold) at the end of the previous session, after its last move
        gross = gross - trade * held(p["late"].to_numpy())
    bp = rate(flows.STOCK_BP, p["date"]) + rate({1997: flows.BOND_BP}, p["date"])
    cost = bp / 1e4 * (np.abs(trade) + 2 * flows.ROLLS / YEAR * np.abs(pos))
    return pl.DataFrame({"date": p["date"], "pos": pos, "unit": unit, "gross": gross, "cost": cost})


def hedges(front: pl.DataFrame) -> dict[int, np.ndarray]:
    """Per year, (constant, b1, b2) of the front contract's change on the stock return in % alone
    and times the business days left, fitted on every earlier year; 2006 on itself."""
    year = front["date"].dt.year().to_numpy()
    r, left = front["eq"].to_numpy() * 100, front["days"].to_numpy()
    x, y = np.column_stack([np.ones(len(r)), r, r * left]), front["change"].to_numpy()
    return {
        int(k): np.linalg.lstsq(x[fit], y[fit], rcond=None)[0]
        for k in np.unique(year)
        for fit in [year < max(k, flows.FIRST + 1)]
    }


def vix(data: dict, p: pl.DataFrame, lag: int = 1) -> pl.DataFrame:
    """The VIX piece per session, in index points per contract: contracts held, change of the
    hedged front contract, gross and cost. `lag` sessions pass from the signal to the trade."""
    p = p.filter(pl.col("date") >= date(flows.FIRST, 1, 1))
    day = p["date"].to_numpy()
    table = data["vx"].join(p.select("date"), on="date", how="semi")
    table = table.pivot(on="expiry", index="date", values="settle").sort("date")
    names = sorted(c for c in table.columns if c != "date")
    settle = p.select("date").join(table, on="date", how="left", maintain_order="left")
    raw = settle.select(names).to_numpy().astype(float)
    price = settle.select(pl.col(names).forward_fill()).to_numpy().astype(float)
    expiry = np.array(names, dtype="datetime64[D]")
    to_go = np.array([np.busday_count(d, expiry) for d in day])
    front = np.array(
        [np.flatnonzero((g >= MIN_DAYS) & ~np.isnan(x))[0] for g, x in zip(to_go, raw, strict=True)]
    )
    spot = p.select("date").join(data["vix"], on="date", how="left", maintain_order="left")
    n, at = len(day), np.arange(len(day))
    days = to_go[at, front]
    signal = (price[at, front] - spot["vix"].to_numpy()) / days
    gap, eq = p["gap"].to_numpy(), p["eq"].to_numpy()

    # one contract of the front month, always held: the fit of the hedge, and the benchmark
    change = np.zeros(n)
    change[1:] = price[at[1:], front[:-1]] - price[at[:-1], front[:-1]]
    change[gap] = 0
    left = held(days)
    b = hedges(pl.DataFrame({"date": day, "eq": eq, "days": left, "change": change})[1:])
    beta = np.array([b[d.year][1:] for d in p["date"]])
    unit = change - 100 * (beta[:, 0] + beta[:, 1] * left) * eq

    points, bp = rate(flows.VIX_POINTS, p["date"]), rate(flows.STOCK_BP, p["date"]) / 1e4
    pos, gross, cost = np.zeros(n), np.zeros(n), np.zeros(n)
    free = 0  # the first close whose signal can open a trade
    for i in range(n):
        side = -1.0 if signal[i] > ROLL else 1.0 if signal[i] < -ROLL else 0.0
        a, z = i + lag, i + lag + HOLD  # closes of the entry and of the exit
        if i < free or not side:
            continue
        if z >= n or gap[i + 1 : z + 1].any():  # never open what the data cannot close
            continue
        free = i + HOLD + 1
        k, stocks = front[i], -100 * side * (beta[i] @ [1, days[i]])
        for j in range(a + 1, z + 1):
            pos[j] = side
            gross[j] = side * (price[j, k] - price[j - 1, k]) + stocks * eq[j]
            cost[j] += 2 * flows.ROLLS / YEAR * abs(stocks) * bp[j]
            stocks *= 1 + eq[j]  # the number of futures does not change during a trade
        cost[a + 1] += points[a] + abs(stocks) * bp[a]
        cost[z] += points[z] + abs(stocks) * bp[z]
    out = {"date": day, "pos": pos, "unit": unit, "gross": gross, "cost": cost}
    return pl.DataFrame(out | {"roll": held(signal)})


def sized(piece: pl.DataFrame, name: str, start: date) -> pl.DataFrame:
    return piece.with_columns(pl.col("unit", "gross", "cost") * SIZE[name]).filter(
        pl.col("date") >= start
    )


def build(data: dict, lag: int = 0, late: bool = False, early: bool = False) -> dict:
    """Both pieces at their size, with `lag` sessions of delay beyond the registered ones."""
    p = panel(data)
    return {
        "rebalancing": sized(rebalancing(p, 1 + lag, late, early), "rebalancing", START),
        "vix": sized(vix(data, p, 1 + lag), "vix", VIX_START),
    }


def book(pieces: dict, average: dict | None = None, costs: float = 1.0) -> pl.DataFrame:
    """Net daily returns of each piece and of the two at equal risk, over cash (`net`) and over the
    piece's `average` position held all the time without costs (`over`)."""
    out = pieces["rebalancing"].select("date")
    for name, piece in pieces.items():
        mean = piece["pos"].mean() if average is None else average[name]
        net = pl.col("gross") - costs * pl.col("cost")
        cols = {f"{name}_net": net, f"{name}_over": net - mean * pl.col("unit")}
        out = out.join(piece.select("date", **cols), on="date", how="left")
    both = pl.col("vix_net").is_not_null()
    share = pl.when(both).then(1 / math.sqrt(2)).otherwise(1.0)
    return out.with_columns(
        (share * (pl.col(f"rebalancing_{k}") + pl.col(f"vix_{k}").fill_null(0.0))).alias(k)
        for k in ("net", "over")
    ).sort("date")


def months(r: pl.DataFrame) -> pl.Series:
    return r["date"].dt.strftime("%Y-%m")


def annual(x: pl.Series) -> dict:
    x = x.drop_nulls()
    mean, vol = x.mean() * YEAR, x.std() * math.sqrt(YEAR)
    return {"mean": mean, "volatility": vol, "sharpe": mean / vol}


def judge(r: pl.DataFrame, seed: int = 0, trial: int = TRIAL) -> dict:
    """Every criterion that needs only the daily returns of the book and of its pieces."""
    label = months(r)
    tests = {k: criteria(r[k].to_numpy(), label, seed, trial) for k in ("net", "over")}
    year = r["date"].dt.year()
    by_year = r.group_by(year=year).agg(pl.col("net", "over").sum()).sort("year")
    full = by_year.filter(pl.col("year").is_between(START.year + 1, markets.RESEARCH_END.year - 1))
    decade = {
        int(d): {k: float(r.filter(year // 10 * 10 != d)[k].mean()) for k in ("net", "over")}
        for d in (year // 10 * 10).unique()
    }
    drawdown = max_drawdown(r["net"].to_numpy())
    alone = [f"{p}_{k}" for p in ("rebalancing", "vix") for k in ("net", "over")]
    checks = {
        "sharpe": min(t["dsr"] for t in tests.values()) > 0.95,
        "bootstrap": max(t["bootstrap_p"] for t in tests.values()) < 0.05,
        "years": min(float((full[k] > 0).mean()) for k in ("net", "over")) >= 2 / 3,
        "decades": min(min(v.values()) for v in decade.values()) > 0,
        "drawdown": drawdown <= MAX_DRAWDOWN,
        "each_piece": min(r[c].mean() for c in alone) > 0,
    }
    return {
        "checks": checks, "tests": tests, "years": by_year.to_dicts(),
        "years_positive": {k: float((full[k] > 0).mean()) for k in ("net", "over")},
        "without_decade": decade, "max_drawdown": drawdown,
    }  # fmt: skip


def since(piece: pl.DataFrame, start: date = date(2011, 1, 1)) -> float:
    """Net annual mean of a piece from `start`."""
    r = piece.filter(pl.col("date") >= start)
    return float((r["gross"] - r["cost"]).mean() * YEAR)


def displaced(pieces: dict, rng: np.random.Generator) -> dict:
    """Each piece's positions moved in time by an independent number of sessions, end to end, over
    the unit returns that did happen. Over all the shifts, no exclusion, the mean gain above the
    average position is exactly zero."""
    out = {}
    for name, piece in pieces.items():
        n = piece.height
        pos = np.roll(piece["pos"].to_numpy(), int(rng.integers(n)))
        out[name] = piece.with_columns(
            pos=pl.Series(pos), gross=pos * piece["unit"], cost=pl.lit(0.0)
        )
    return out


def flipped(pieces: dict, rng: np.random.Generator) -> dict:
    """The real positions and sizes with one random side per piece and calendar month."""
    out = {}
    for name, piece in pieces.items():
        rank = months(piece).rank("dense").to_numpy() - 1
        s = rng.choice([-1.0, 1.0], int(rank.max()) + 1)[rank]
        out[name] = piece.with_columns(pl.col("pos", "gross") * pl.Series(s), cost=pl.lit(0.0))
    return out


def validate(pieces: dict, books: int = BOOKS) -> dict:
    """Books without skill must earn nothing over their average position, and each test may reject
    at 5 % in at most MAX_REJECTED of them. The displaced ones decide."""
    out = {}
    for k, draw in enumerate((displaced, flipped)):
        rng = np.random.default_rng(200 + k)
        series = [book(draw(pieces, rng)) for _ in range(books)]
        label = months(series[0])

        def test(i: int, series=series, label=label) -> tuple:
            x = series[i]["over"].to_numpy()
            t = criteria(x, label, 20_000_000 + i, TRIAL)
            return x.mean() * YEAR, t["psr"] > 0.95, t["bootstrap_p"] < 0.05, t["dsr"] > 0.95

        with ThreadPoolExecutor(4) as ex:
            m = np.array(list(ex.map(test, range(books))), dtype=float)
        out[draw.__name__] = {
            "mean": m[:, 0].mean(), "se": m[:, 0].std(ddof=1) / math.sqrt(books),
            "rejected": {"psr": m[:, 1].mean(), "bootstrap": m[:, 2].mean()},
            "both": (m[:, 1] * m[:, 2]).mean(), "deflated": (m[:, 3] * m[:, 2]).mean(),
        }  # fmt: skip
    d = out["displaced"]
    passed = abs(d["mean"]) <= 2 * d["se"] and max(d["rejected"].values()) <= MAX_REJECTED
    return out | {"passed": bool(passed)}


def describe(data: dict, pieces: dict, r: pl.DataFrame) -> dict:
    """What decides nothing: each piece, twice the costs, one more session of delay, without the
    crises, and the three best months."""
    crisis = pl.col("date").is_between(date(2008, 1, 1), date(2008, 12, 31)) | pl.col(
        "date"
    ).is_between(date(2020, 3, 1), date(2020, 3, 31))
    month = r.group_by(month=months(r)).agg(pl.col("net", "over").sum()).sort("net")
    delayed = build(data, lag=1)
    earlier = rebalancing(panel(data)).filter(pl.col("date") < START)
    return {
        "annual": {c: annual(r[c]) for c in r.columns if c != "date"},
        "correlation": r.drop_nulls().select(pl.corr("rebalancing_net", "vix_net")).item(),
        "costs": {k: float(v["cost"].mean() * YEAR) for k, v in pieces.items()},
        "average_position": {k: float(v["pos"].mean()) for k, v in pieces.items()},
        "from_2011": {k: since(v) for k, v in pieces.items()},
        "double_costs": {k: annual(book(pieces, costs=2)[k]) for k in ("net", "over")},
        "one_more_session": {c: annual(x) for c, x in book(delayed).drop("date").to_dict().items()},
        "rebalancing_before_1997_gross": annual(earlier["gross"] * SIZE["rebalancing"]),
        "without_crises": {k: annual(r.filter(~crisis)[k]) for k in ("net", "over")},
        "best_months": month.tail(3).to_dicts(),
        "without_best_months": {k: float(month[:-3][k].sum()) for k in ("net", "over")},
        "total": {k: float(month[k].sum()) for k in ("net", "over")},
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("run", choices=["random", "H20", "holdout"])
    command = ap.parse_args().run
    done = {r["hypothesis"]: r["results"] for r in registry.records()}
    needs = {"H20": "H20.displaced", "holdout": "H20"}.get(command)
    if needs and not done.get(needs, {}).get("passed"):
        raise SystemExit(f"{needs} has not passed")
    config = {
        "start": START, "vix_start": VIX_START, "size": SIZE,
        "deltas": "0 to 2.5 % by 0.1", "roll": ROLL, "hold": HOLD, "min_days": MIN_DAYS,
        "max_drawdown": MAX_DRAWDOWN, "strategy_trial": TRIAL, "reps": 2000,
        "snapshot": flows.FROZEN[0],
    }  # fmt: skip
    data = flows.load("H20" if command == "holdout" else None)
    pieces = build(data)
    if command == "random":
        results = validate(pieces)
        registry.log("validation", "H20.displaced", config | {"books": BOOKS}, results)
    else:
        fills = {k: build(data, **{k: True})["rebalancing"] for k in ("late", "early")}
        average = {k: v.filter(pl.col("date") < SEALED)["pos"].mean() for k, v in pieces.items()}
        r = book(pieces, average)
        if command == "H20":
            results = judge(r)
            fill = {k: since(v) for k, v in fills.items()}
            checks = results["checks"] | {"fills": min(fill.values()) > 0}
            results |= {"passed": all(checks.values()), "checks": checks, "fills": fill}
            results |= describe(data, pieces, r)
            registry.log("trial", "H20", config, results)
        else:
            r = r.filter(pl.col("date") >= SEALED)
            fill = {k: since(v, SEALED) for k, v in fills.items()}
            means = {c: annual(r[c]) for c in r.columns if c != "date"}
            passed = min(means["net"]["mean"], means["over"]["mean"], *fill.values()) > 0
            results = {"passed": passed, "annual": means, "fills": fill}
            registry.log("trial", "H20.holdout", config, results)
    print(json.dumps(results, indent=1, default=str))


if __name__ == "__main__":
    main()
