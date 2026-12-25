"""H21, weekend gaps in seven currencies: the rule, its costs, its power and its test (DATA §14).

    uv run python -m src.gaps spreads    # quoted spreads around the weekend in sampled months
    uv run python -m src.gaps quality    # counts, false gaps and costs; never what follows a gap
    uv run python -m src.gaps power      # chance of meeting every criterion of PROTOCOL §12
    uv run python -m src.gaps random     # validation on random sides, logged; first
    uv run python -m src.gaps H21        # the research period, logged
    uv run python -m src.gaps holdout    # the sealed period, once; only if H21 passed

Only the last two say whether gaps close: `power` and `random` give every weekend a random sign
before using what followed its gap.
"""

import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from multiprocessing import get_context
from zipfile import BadZipFile

import numpy as np
import polars as pl

from src import markets, registry
from src.binance import write
from src.markets import CURRENCIES, NY, ROOT, TICKS
from src.stats import N, bootstrap_test, expected_max, max_drawdown, psr_z

# Local minutes of New York between which each price is the first quoted; the reference is the last
REF, SIGNAL = (5, 16 * 60, 17 * 60), (7, 18 * 60 + 5, 18 * 60 + 30)
ENTRY, EXIT = (7, 19 * 60, 20 * 60), (1, 3 * 60, 24 * 60)
# Months sampled: nine of ordinary and crisis times, and the one with most positions of each year
SAMPLE = ["2005/10", "2008/10", "2010/10", "2013/10", "2015/10", "2016/6", "2020/3", "2020/10",
          "2022/10", "2003/5", "2004/2", "2005/9", "2006/11", "2007/10", "2008/11", "2009/3",
          "2010/4", "2011/9", "2012/2", "2013/9", "2014/11", "2015/1", "2017/4", "2018/12",
          "2019/5", "2021/3", "2022/11"]  # fmt: skip


THRESHOLD, CAP = 20 / 1e4, 60 / 1e4
MARGIN = 1.5
TRIAL = 9  # of the strategies of every market
ERA = 2013  # first year of the recent costs
BOOKS, MAX_REJECTED = 2000, 0.06
DELAYED = (7, 20 * 60, 21 * 60)  # the entry of an examination, one hour later
# Sundays of the sealed period: the last one in the data has no Monday to close on
SEALED = (markets.HOLDOUT_START.date(), date(2026, 5, 30))
# Quoted spread at the entry until 2012 and from ERA on: the mean of the weekends sampled, or that
# of those with a gap over the threshold if it is larger (`spreads`, `quality`)
SPREAD_BP = {
    "EURUSD": (2.41, 1.00), "GBPUSD": (3.42, 2.08), "USDJPY": (3.74, 1.41), "AUDUSD": (5.83, 2.22),
    "USDCAD": (5.36, 1.61), "USDCHF": (4.68, 4.00), "NZDUSD": (9.91, 3.49),
}  # fmt: skip
# Added to a gap between bids to get the one between mid prices: half of the spread after the
# opening minus half of the one on Friday, which is the wider of the two. The source quotes nearly
# fixed spreads until 2013, so there is nothing to correct before.
VARIABLE = 2014
FALSE_GAP_BP = {"EURUSD": -1.6, "GBPUSD": -2.1, "USDJPY": -2.5, "AUDUSD": -3.2, "USDCAD": -1.8,
                "USDCHF": -2.9, "NZDUSD": -6.4}  # fmt: skip


def inside(at: str, window: tuple[int, int, int]) -> pl.Expr:
    """Whether an instant falls in a window of one weekday (Monday is 1), end excluded."""
    local = pl.col(at).dt.convert_time_zone(NY)
    minute = local.dt.hour().cast(pl.Int32) * 60 + local.dt.minute()
    day, start, end = window
    return (local.dt.weekday() == day) & (minute >= start) & (minute < end)


def sunday(at: str) -> pl.Expr:
    """The Sunday of the weekend that an instant from Friday to Monday belongs to."""
    day = pl.col(at).dt.convert_time_zone(NY).dt.date()
    return day.dt.offset_by("3d").dt.truncate("1w").dt.offset_by("-1d")


def tick_spreads(ticks: pl.DataFrame) -> pl.DataFrame:
    """Per weekend, the gap in bid and in mid prices and four quoted spreads, in basis points.

    The spreads of the entry and the exit are medians of five minutes. Their prices are not kept.
    """
    bid, ask = (pl.col(c).str.strip_chars().cast(pl.Float64) for c in ("bid", "ask"))
    t = ticks.select(
        at=markets.utc(pl.col("stamp").str.slice(0, 15).str.to_datetime("%Y%m%d %H%M%S")),
        bid=bid,
        mid=(bid + ask) / 2,
        spread=(ask - bid).abs() / (ask + bid) * 2e4,  # some early files swap bid and ask
    ).with_columns(sunday=sunday("at"))
    five = [(w[0], w[1], w[1] + 5) for w in (ENTRY, EXIT)]
    ref, signal, entry, leave = (inside("at", w) for w in (REF, SIGNAL, *five))
    return (
        t.group_by("sunday")
        .agg(
            *(
                (pl.col(c).filter(signal).first() / pl.col(c).filter(ref).last()).log().mul(1e4)
                .alias(f"gap_{c}")
                for c in ("bid", "mid")
            ),
            ref=pl.col("spread").filter(ref).last(),
            signal=pl.col("spread").filter(signal).first(),
            entry=pl.col("spread").filter(entry).median(),
            exit=pl.col("spread").filter(leave).median(),
        )
        .drop_nulls()
        .sort("sunday")
    )  # fmt: skip


def spreads() -> None:
    """The ticks are measured and not stored."""

    def one(job: tuple[str, str]) -> pl.DataFrame:
        market, period = job
        for attempt in range(4):
            time.sleep(1 + 10 * attempt)
            try:
                raw = markets.fetch(market, period, TICKS)
                ticks = markets.read_csv(raw, ",", ["stamp", "bid", "ask", "volume"])
                break
            except (OSError, ValueError, BadZipFile) as e:
                print("retry", market, period, e, flush=True)
        return tick_spreads(ticks).with_columns(market=pl.lit(market), period=pl.lit(period))

    path = ROOT / "weekend_spreads.parquet"
    for period in SAMPLE:  # saved month by month, and a month already measured is not repeated
        done = [pl.read_parquet(path)] if path.exists() else []
        if not done or period not in done[0]["period"]:
            jobs = [(m, period) for m in CURRENCIES if int(period[:4]) >= markets.FIRST[m]]
            with ThreadPoolExecutor(2) as pool:
                write(path, pl.concat([*done, *pool.map(one, jobs)]))


def panel(m1: pl.LazyFrame, entry_at: tuple[int, int, int] = ENTRY) -> pl.DataFrame:
    """One row per market and weekend with a price in the last hour of Friday and after the opening.

    `ref` is the last bid of Friday before 17:00. The others are the first bid from their hour on.
    Other weekends, those of most holidays, are skipped, which is known before the entry. An order
    that finds no price until 20:00 is cancelled: `entry` is null. `night` marks an
    exit that found no price until 17:00 on Monday, when a night of financing is charged.
    """
    ref, signal, entry, leave = (inside("open_time", w) for w in (REF, SIGNAL, entry_at, EXIT))
    late = inside("open_time", (1, 17 * 60, 24 * 60))
    return (
        m1.filter(ref | signal | entry | leave)
        .with_columns(sunday=sunday("open_time"))
        .sort("open_time")
        .group_by("symbol", "sunday")
        .agg(
            ref=pl.col("close").filter(ref).last(),
            signal=pl.col("open").filter(signal).first(),
            entry=pl.col("open").filter(entry).first(),
            exit=pl.col("open").filter(leave).first(),
            night=late.filter(leave).first(),
        )
        .filter(pl.col("ref").is_not_null(), pl.col("signal").is_not_null())
        .sort("sunday", "symbol")
        .collect()
    )


def positions(rows: pl.DataFrame) -> pl.DataFrame:
    """Adds the `gap` between mid prices and the `weight` against it, both as fractions.

    Each currency has a seventh of the capital, used in full from a gap of CAP on. The weight is
    set at the signal; a cancelled order has no position.
    """
    variable = pl.col("sunday").dt.year() >= VARIABLE
    false = pl.when(variable).then(pl.col("symbol").replace_strict(FALSE_GAP_BP)).otherwise(0.0)
    gap = (pl.col("signal") / pl.col("ref")).log() + false / 1e4
    size = pl.when(gap.abs() > THRESHOLD).then(gap.clip(-CAP, CAP) / CAP).otherwise(0.0)
    return rows.with_columns(
        gap=gap, weight=pl.when(pl.col("entry").is_null()).then(0.0).otherwise(-size) / 7
    )


def cost(symbol: str, year: int) -> float:
    """Round trip as a fraction of the notional: two commissions and one spread, with the margin."""
    old, new = SPREAD_BP[symbol]
    return MARGIN * (2 * markets.COMMISSION_BP[symbol] + (new if year >= ERA else old)) / 1e4


def arrays(rows: pl.DataFrame) -> tuple[list, dict[str, np.ndarray]]:
    """Weekends with some position, and their gap, weight, cost and later move, by market."""
    rows = rows.filter((pl.col("weight") != 0).any().over("sunday"))
    if rows.filter(pl.col("weight") != 0, pl.col("exit").is_null()).height:
        raise ValueError("a position has no exit price")
    rows = rows.with_columns(move=pl.col("exit") / pl.col("entry") - 1)
    days = rows["sunday"].unique().sort()
    grid = pl.DataFrame({"sunday": days}).join(pl.DataFrame({"symbol": CURRENCIES}), how="cross")
    full = grid.join(rows, on=["sunday", "symbol"], how="left", maintain_order="left")
    out = {
        c: full[c].cast(pl.Float64).fill_null(0.0).to_numpy().reshape(len(days), len(CURRENCIES))
        for c in ("gap", "weight", "move", "night")
    }
    out["cost"] = np.array([[cost(m, d.year) for m in CURRENCIES] for d in days])
    # the markup only: the difference between both interest rates can go either way
    out["cost"] += out.pop("night") * np.array([markets.FINANCING[m] for m in CURRENCIES]) / 365
    return days.to_list(), out


def figures(net: np.ndarray, days: list, trials: int = TRIAL) -> dict:
    """What PROTOCOL §12 asks of the net return of each weekend (rows) and currency (columns)."""
    x, year = net.sum(axis=1), np.array([d.year for d in days])
    z = psr_z(x)
    return {
        "z": z,
        "dsr": N.cdf(z - expected_max(trials)),
        "bootstrap": bootstrap_test(x, months(days)),
        "years": {y: float(x[year == y].sum()) for y in range(2003, 2023)},
        "recent": float(x[year >= ERA].mean()),
        "without": dict(zip(CURRENCIES, (x[:, None] - net).mean(axis=0).tolist(), strict=True)),
        "without_best": float(np.sort(x)[:-3].sum()),
        "drawdown": max_drawdown(x),
        "drawdown_limit": float(x.std(ddof=1) * len(x) ** 0.5),
    }


def months(days: list) -> list[int]:
    return [12 * d.year + d.month for d in days]


def criteria(net: np.ndarray, days: list, trials: int = TRIAL) -> dict[str, bool]:
    f = figures(net, days, trials)
    return {
        "deflated": f["dsr"] > 0.95,
        "bootstrap": f["bootstrap"]["p"] < 0.05,
        "years": sum(v > 0 for v in f["years"].values()) >= len(f["years"]) * 2 / 3,
        "recent": f["recent"] > 0,
        "currencies": min(f["without"].values()) > 0,
        "best": f["without_best"] > 0,
        "drawdown": f["drawdown"] <= f["drawdown_limit"],
    }


def research() -> pl.DataFrame:
    return positions(panel(markets.scan(CURRENCIES)))


def quality() -> None:
    """Counts, sizes of the gaps and measured spreads; never what follows a gap."""
    rows = research()
    held = pl.col("weight") != 0
    big = pl.col("gap").abs() > THRESHOLD
    year = pl.col("sunday").dt.year().alias("year")
    table = pl.read_parquet(ROOT / "weekend_spreads.parquet").with_columns(
        recent=pl.col("sunday").dt.year() >= ERA, big=pl.col("gap_mid").abs() > 1e4 * THRESHOLD
    )
    with pl.Config(tbl_rows=-1, tbl_cols=-1, tbl_width_chars=160, float_precision=2):
        print(
            rows.group_by(year)
            .agg(
                weekends=pl.col("sunday").n_unique(),
                traded=pl.col("sunday").filter(held).n_unique(),
                positions=held.sum(),
                cancelled=(big & pl.col("entry").is_null()).sum(),
                late=(held & pl.col("night")).sum(),
                median_gap_bp=pl.col("gap").abs().median() * 1e4,
            )
            .sort("year")
        )
        false = (pl.col("signal") - pl.col("ref")) / 2
        for keys in (["recent", "market"], ["period"]):
            print(
                table.group_by(keys)
                .agg(
                    pl.len(),
                    large=pl.col("big").sum(),
                    normal_entry=pl.col("entry").filter(~pl.col("big")).mean(),
                    large_entry=pl.col("entry").filter("big").mean(),
                    large_exit=pl.col("exit").filter("big").mean(),
                    false_gap=false.mean(),
                    false_since_variable=false.filter(year >= VARIABLE).mean(),
                    threshold_changes=(pl.col("big") != (pl.col("gap_bid").abs() > 20)).sum(),
                )
                .sort(keys)
            )


def chance(job: tuple[float, float, float], reps: int = 3000) -> dict:
    """Share of simulated histories that meet each criterion.

    The job is the share of the gap that is returned after the entry until 2012, the same from
    2013, and a factor on the costs. The noise of a weekend is what followed its own gap, with one
    random sign for all the currencies: its size and the links between currencies are the real
    ones, and whether the gap closed is lost.
    """
    before, since, factor = job
    days, a = arrays(research())
    share = np.array([before if d.year < ERA else since for d in days])[:, None]
    fixed = -a["weight"] * share * a["gap"] - abs(a["weight"]) * a["cost"] * factor
    noise, rng = a["weight"] * a["move"], np.random.default_rng(0)
    nets = [fixed + rng.choice([-1, 1], (len(days), 1)) * noise for _ in range(reps)]
    met = pl.DataFrame([criteria(net, days) for net in nets])
    totals = [net.sum(axis=1) for net in nets]
    return (
        {"until_2012": before, "since_2013": since, "costs": factor, "weekends": len(days)}
        | {"mean_bp": 1e4 * float(np.mean(totals)), "sd_bp": 1e4 * float(np.std(totals))}
        | {"all": met.select(pl.all_horizontal(pl.all()).mean()).item()}
        | {c: met[c].mean() for c in met.columns}
    )


CASES = [(0.33, 0.33, 1), (0.28, 0.28, 1), (0.2, 0.2, 1), (0.33, 0.2, 1), (0.33, 0.1, 1),
         (0.33, 0.33, 2), (0.0, 0.0, 1), (0.0, 0.0, 0)]  # fmt: skip


def power() -> None:
    with get_context("spawn").Pool(4) as pool:
        table = pl.DataFrame(pool.map(chance, CASES, chunksize=1))
    with pl.Config(tbl_rows=-1, tbl_cols=-1, tbl_width_chars=200, float_precision=3):
        print(table)


def net_of(a: dict[str, np.ndarray], costs: float = 1.0) -> np.ndarray:
    return a["weight"] * a["move"] - abs(a["weight"]) * a["cost"] * costs


def validate(days: list, a: dict[str, np.ndarray], books: int = BOOKS) -> dict:
    """The real book without costs and with a random side per weekend: each test may reject at 5 %
    in at most MAX_REJECTED of the histories, and their mean must be zero."""
    x, label, rng = (a["weight"] * a["move"]).sum(axis=1), months(days), np.random.default_rng(21)
    rows = []
    for i in range(books):
        y = x * rng.choice([-1, 1], len(x))
        rows.append((y.mean(), psr_z(y) > N.inv_cdf(0.95), bootstrap_test(y, label, seed=i)["p"]))
    mean, psr, p = np.array(rows, dtype=float).T
    rejected = {"psr": float(psr.mean()), "bootstrap": float((p < 0.05).mean())}
    se = float(mean.std(ddof=1) / books**0.5)
    passed = max(rejected.values()) <= MAX_REJECTED and abs(mean.mean()) <= 2 * se
    return {"passed": bool(passed), "rejected": rejected, "mean": float(mean.mean()), "se": se}


def without_dollar(a: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    """The same weekends with the average position against the dollar taken from each currency."""
    side = np.array([-1 if m.startswith("USD") else 1 for m in CURRENCIES])
    against = a["weight"] * side
    return a | {"weight": (against - against.mean(axis=1, keepdims=True)) * side}


def describe(days: list, a: dict[str, np.ndarray], delayed: tuple) -> tuple[dict, dict]:
    """The examinations of H21, and where its result comes from. Neither is a criterion."""
    net, year = net_of(a), np.array([d.year for d in days])
    gross, size = a["weight"] * a["move"], abs(a["gap"])

    def summary(net: np.ndarray, label: list) -> dict:
        x = net.sum(axis=1)
        return {"z": psr_z(x)} | bootstrap_test(x, months(label))

    def part(rows: np.ndarray) -> dict:
        kept = rows & (a["weight"] != 0)
        # the share of the gap undone after the entry, weighted like the book
        undone = gross[kept].sum() / (abs(a["weight"]) * size)[kept].sum()
        return {"positions": int(kept.sum()), "gross": float(gross[kept].sum()),
                "net": float(net[kept].sum()), "undone": float(undone)}  # fmt: skip

    def since(start: int, end: int = 9999) -> dict:
        keep = (year >= start) & (year <= end)
        return summary(net[keep], [d for d, k in zip(days, keep, strict=True) if k])

    exams = {
        "double_costs": summary(net_of(a, 2), days),
        "one_hour_later": summary(net_of(delayed[1]), delayed[0]),
        "without_2008": summary(net[year != 2008], [d for d in days if d.year != 2008]),
        "since_2016": since(2016),
        "without_dollar": summary(net_of(without_dollar(a)), days),
    }
    x, by_year = net.sum(axis=1), year[:, None]
    parts = {
        "all": part(size > 0),
        "gap_up_to_60": part(size <= CAP), "gap_over_60": part(size > CAP),
        "until_2012": part((by_year < ERA) & (size > 0)), "since_2013": part(by_year >= ERA),
        "by_currency": {m: part(np.arange(7) == i) for i, m in enumerate(CURRENCIES)},
    }  # fmt: skip
    return exams, parts | {
        "gross": summary(gross, days), "triple_costs": summary(net_of(a, 3), days),
        "until_2012_net": since(2003, ERA - 1), "since_2013_net": since(ERA),
        "best": {str(days[i]): float(x[i]) for i in np.argsort(x)[-3:]},
        "worst": {str(days[i]): float(x[i]) for i in np.argsort(x)[:3]},
        "break_even_costs": float(gross.sum() / (abs(a["weight"]) * a["cost"]).sum()),
    }  # fmt: skip


def run(command: str) -> None:
    done = {r["hypothesis"]: r["results"] for r in registry.records()}
    needs = {"H21": "H21.signs", "holdout": "H21"}.get(command)
    if needs and not done.get(needs, {}).get("passed"):
        raise SystemExit(f"{needs} has not passed")
    if command == "holdout" and not done["H21"]["examined"]:
        raise SystemExit("an examination of H21 lost money")
    config = {
        "ref": REF, "signal": SIGNAL, "entry": ENTRY, "exit": EXIT, "threshold": THRESHOLD,
        "cap": CAP, "margin": MARGIN, "spread_bp": SPREAD_BP, "false_gap_bp": FALSE_GAP_BP,
        "strategy_trial": TRIAL, "reps": 2000,
    }  # fmt: skip
    if command == "holdout":
        rows = panel(markets.scan(CURRENCIES, unseal_for="H21"))
        rows = rows.filter(pl.col("sunday").is_between(*SEALED))
        write(ROOT / "weekend_gaps_sealed.parquet", rows)  # the period is read only once
        days, a = arrays(positions(rows))
        x = net_of(a).sum(axis=1)
        results = {"passed": bool(x.mean() > 0), "z": psr_z(x)} | bootstrap_test(x, months(days))
        registry.log("trial", "H21.holdout", config, results)
    else:
        days, a = arrays(research())
        if command == "random":
            results = validate(days, a)
            registry.log("validation", "H21.signs", config | {"books": BOOKS}, results)
        else:
            delayed = arrays(positions(panel(markets.scan(CURRENCIES), DELAYED)))
            checks = {k: bool(v) for k, v in criteria(net_of(a), days).items()}
            exams, parts = describe(days, a, delayed)
            results = {
                "passed": all(checks.values()), "checks": checks,
                "examined": all(e["effect"] > 0 for e in exams.values()),
                **figures(net_of(a), days), "examinations": exams, "parts": parts,
            }  # fmt: skip
            registry.log("trial", "H21", config, results)
    print(json.dumps(results, indent=1, default=str))


def main() -> None:
    commands = {"spreads": spreads, "quality": quality, "power": power}
    commands |= {c: lambda c=c: run(c) for c in ("random", "H21", "holdout")}
    if len(sys.argv) == 2 and sys.argv[1] in commands:
        commands[sys.argv[1]]()
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
