"""H23: buy dollars before the Tokyo fixing on Japanese payment days and sell them after it.

    uv run python -m src.payday_strategy power     # chance of meeting every criterion, 1 min
    uv run python -m src.payday_strategy random    # validation on random dates, logged, first
    uv run python -m src.payday_strategy H23       # 2015 to February 2023, logged, once
    uv run python -m src.payday_strategy holdout   # the sealed period, once; only if H23 passed

Not registered and not run: its validation gave too many false alarms (RESULTS.md, H23).

A single strategy, prepared as an exception to the rule of H22 (PROTOCOL §14). Its days and hours are
those of `src.paydays`. Only the last two commands read what the price did on a payment day.
"""

import json
import sys
from multiprocessing import get_context

import numpy as np
import polars as pl

from src import markets, paydays, registry
from src.payday_map import compare, effects, measure, random_days, table, thinned
from src.positioning import bootstrap, share_beyond
from src.stats import N, bootstrap_test, expected_max, max_drawdown, psr_z

TRIAL = 10  # of the strategies of every market
# Half a spread at the start, one at the fixing and half at the end: mean of the payment days
# sampled in each year (`src.paydays costs`). Later years use the last one.
SPREAD_BP = {2015: 0.76, 2016: 1.31, 2017: 1.09, 2018: 1.01, 2019: 0.55, 2020: 0.66, 2021: 0.57,
             2022: 1.09}  # fmt: skip
STUDY = (2018, 2020)  # years of the study that suggested the idea
REPS = 10_000
HISTORIES, SIMULATED = 2000, 1000
MAX_REJECTED = 0.06
DELAY = 5  # minutes, in an examination
SEED = 230
PAY = pl.col("kind") == "pay"


def book(served: pl.DataFrame) -> pl.DataFrame:
    """Priced payment days and other days, with the gain before costs, `both`, and the `cost`.

    The market closes on 25 December, which is known beforehand: that day is not traded.
    """
    christmas = (pl.col("day").dt.month() == 12) & (pl.col("day").dt.day() == 25)
    markup = (markets.FINANCING["USDJPY"] + paydays.RETAIL_MARKUP) / 360 * 1e4
    spread = pl.col("year").clip(min(SPREAD_BP), max(SPREAD_BP)).replace_strict(SPREAD_BP)
    return (
        table(served)
        .filter(~christmas, pl.col("kind") != "month_end")
        .with_columns(cost=spread + 4 * markets.COMMISSION_BP["USDJPY"]
                      + paydays.nights(pl.col("day")) * markup)
    )  # fmt: skip


def marks(d: pl.DataFrame) -> np.ndarray:
    return d.select(PAY.cast(pl.Int8)).to_series().to_numpy()


def by_dates(d: pl.DataFrame, reps: int = REPS) -> np.ndarray:
    """What random dates of the same years and weekdays would gain over the rest."""
    return effects(d, random_days(d, marks(d), reps, 0), ("both",))[:, 0]


def figures(d: pl.DataFrame, null: np.ndarray, reps: int = REPS) -> dict:
    """What the criteria need, in basis points of the position. `null` comes from by_dates()."""
    paid = d.filter(PAY).with_columns(net=pl.col("both") - pl.col("cost"))
    x, year = paid["net"].to_numpy(), paid["year"].to_numpy()
    months = paid.group_by("month").agg(pl.col("net").sum())["net"].sort()
    over = bootstrap(measure(d, "both"), marks(d), reps)[0]
    over["p_dates"] = share_beyond(null, over["effect"])
    z = psr_z(x)
    return {
        "z": z,
        "dsr": N.cdf(z - expected_max(TRIAL)),
        "net": bootstrap_test(x, paid["month"], reps=reps),
        "over_other_days": over | {"p": max(over["p_months"], over["p_dates"])},
        "years": {int(y): float(x[year == y].mean()) for y in np.unique(year)},
        "without_study": float(x[(year < STUDY[0]) | (year > STUDY[1])].mean()),
        "without_best_months": float(months[:-3].sum()),
        "costs_and_a_half": float((x - paid["cost"].to_numpy() / 2).mean()),
        "drawdown": max_drawdown(x),
        "drawdown_limit": float(x.std(ddof=1) * len(x) ** 0.5),
    }


def criteria(f: dict) -> dict[str, bool]:
    whole = [v for y, v in f["years"].items() if y in SPREAD_BP]  # 2023 has seven weeks
    over = f["over_other_days"]
    met = {
        "deflated": f["dsr"] > 0.95,
        "bootstrap": f["net"]["effect"] > 0 and f["net"]["p"] < 0.05,
        "other_days": over["effect"] > 0 and over["p"] < 0.05,
        "years": sum(v > 0 for v in whole) >= len(whole) * 2 / 3,
        "without_study": f["without_study"] > 0,
        "best_months": f["without_best_months"] > 0,
        "costs": f["costs_and_a_half"] > 0,
        "drawdown": f["drawdown"] <= f["drawdown_limit"],
    }
    return {k: bool(v) for k, v in met.items()}


def hidden() -> pl.DataFrame:
    served = paydays.load("strategy")
    if served.filter(PAY)["before"].is_not_null().any():
        raise ValueError("the payment days must not be read here")
    return served


def simulated(served: pl.DataFrame) -> tuple[pl.DataFrame, list, np.ndarray]:
    """The book with its payment days empty; for each day, the days its noise is drawn from: those
    that do not pay, of its year and weekday, or itself if it does not pay."""
    d = book(served.with_columns(
        pl.when(PAY).then(0.0).otherwise(c).alias(c) for c in ("before", "after")))  # fmt: skip
    stratum, pay = (d["year"] * 10 + d["weekday"]).to_numpy(), marks(d) == 1
    pools = [np.flatnonzero((stratum == s) & ~pay) if p else np.array([i])
             for i, (s, p) in enumerate(zip(stratum, pay, strict=True))]  # fmt: skip
    return d, pools, pay


def history(d, pools, pay, gain: float, other: float, noise: float, rng) -> pl.DataFrame:
    """Real sizes with random signs, plus an assumed gain on payment days and on the others."""
    size, values = np.array([len(p) for p in pools]), d["both"].to_numpy()
    drawn = np.array([p[k] for p, k in zip(pools, rng.integers(size), strict=True)])
    x = values[drawn] * rng.choice([-1, 1], len(pools))
    return d.with_columns(both=pl.Series(np.where(pay, noise * x + gain, x + other)))


# Gain before costs of a payment day and of any other day, and size of the noise. H22 measured 10.9
# and 3.1, and 7.8 between them; the published effect is 7.4.
CASES = {
    "two thirds of the map": (7.3, 2.1, 1.0),
    "the same, 10 % more noise": (7.3, 2.1, 1.1),
    "two thirds, other days flat": (5.2, 0.0, 1.0),
    "all of the map": (10.9, 3.1, 1.0),
    "published effect, other days flat": (7.4, 0.0, 1.0),
    "every day gains the same": (7.3, 7.3, 1.0),
    "nothing": (0.0, 0.0, 1.0),
}


def chance(case: str) -> dict:
    (gain, other, noise), rng = CASES[case], np.random.default_rng(SEED)
    base = simulated(hidden())
    null = by_dates(history(*base, 0.0, 0.0, noise, rng), 2000)
    met = pl.DataFrame([
        criteria(figures(history(*base, gain, other, noise, rng), null, 1000))
        for _ in range(SIMULATED)
    ])  # fmt: skip
    return {"case": case, "all": met.select(pl.all_horizontal(pl.all()).mean()).item()} | {
        c: met[c].mean() for c in met.columns
    }


def power() -> None:
    with get_context("spawn").Pool(4) as pool:
        rows = pool.map(chance, CASES, chunksize=1)
    with pl.Config(tbl_rows=-1, tbl_cols=-1, tbl_width_chars=200, fmt_str_lengths=40):
        print(pl.DataFrame(rows))
    d, _, pay = simulated(hidden())
    days = paydays.calendar(*paydays.STRETCHES["holdout"], paydays.holidays())
    n = days.filter(PAY).height
    noise = float((d["both"].to_numpy()[~pay] ** 2).mean() ** 0.5)
    cost, se = d.filter(PAY)["cost"].mean(), noise / n**0.5
    for gain in (10.9, 7.3, 5.2, 0.0):  # the sealed period asks only for a positive mean
        print({"sealed_days": n, "cost_bp": round(cost, 2), "gain_bp": gain,
               "positive": round(N.cdf((gain - cost) / se), 3)})  # fmt: skip


def validate(served: pl.DataFrame, histories: int = HISTORIES, seed: int = SEED) -> dict:
    """Each test where there is nothing to find, on random dates that do not pay. Against the other
    days they keep their gain; against zero, each takes a random side."""
    d, x = thinned(served)
    null = effects(d, random_days(d, x, REPS, seed + 1), ("both",))[:, 0]
    # its own stream: random_days() already draws from the plain seed
    part, rng, rows = measure(d, "both"), np.random.default_rng([seed, 1]), []
    values, months = d["both"].to_numpy(), d["month"].to_numpy()
    for i, days in enumerate(random_days(d, x, histories, seed)):
        test, on = bootstrap(part, days, 2000, i)[0], days == 1
        y = values[on] * rng.choice([-1, 1], on.sum())
        rows.append((max(test["p_months"], share_beyond(null, test["effect"])) < 0.05,
                     test["p_months"] < 0.05, psr_z(y) > N.inv_cdf(0.95),
                     bootstrap_test(y, months[on], seed=i)["p"] < 0.05))  # fmt: skip
    other, by_months, psr, boot = np.array(rows).mean(0).tolist()
    rejected = {"other_days": other, "psr": psr, "bootstrap": boot}
    return {"passed": max(rejected.values()) <= MAX_REJECTED, "rejected": rejected,
            "other_days_by_months_alone": by_months, "marked": int(x.sum()),
            "controls": int((x == 0).sum())}  # fmt: skip


def net_test(d: pl.DataFrame, costs: float = 1.0) -> dict:
    paid = d.filter(PAY)
    return bootstrap_test(paid["both"] - costs * paid["cost"], paid["month"], reps=REPS)


def describe(d: pl.DataFrame, late: pl.DataFrame) -> tuple[dict, dict]:
    """The examinations, all of which must be positive to open the sealed period, and the parts of
    the result, which decide nothing."""
    paid, rest = d.filter(PAY), d.filter(~PAY)
    net = paid.group_by("year").agg(net=(pl.col("both") - pl.col("cost")).sum()).sort("net")
    year = pl.col("year")
    exams = {
        "double_costs": net_test(d, 2),
        "five_minutes_late": net_test(late),
        "without_fridays": net_test(d.filter(pl.col("weekday") != 5)),
        "without_last_of_month": net_test(d.filter(~pl.col("last"))),
        "without_best_year": net_test(d.filter(year != net["year"][-1])),
        "since_2019": net_test(d.filter(year >= 2019)),
        "same_weekday": compare(d, PAY, bins="by_weekday"),
    }
    parts = {
        "gross": {c: {"pay": paid[c].mean(), "other": rest[c].mean()}
                  for c in ("both", "before", "after")},
        "over_other_days": {c: compare(d, PAY, c) for c in ("before", "after")},
        "years": d.group_by("year").agg(
            days=PAY.sum(), pay=pl.col("both").filter(PAY).mean(),
            other=pl.col("both").filter(~PAY).mean(), cost=pl.col("cost").filter(PAY).mean(),
        ).sort("year").to_dicts(),
        "cost": paid["cost"].mean(),
        "median": {"pay": paid["both"].median(), "other": rest["both"].median()},
        "deviation": {"pay": paid["both"].std(), "other": rest["both"].std()},
    }  # fmt: skip
    return exams, parts


def evaluate(served: pl.DataFrame, delayed: pl.DataFrame) -> dict:
    d = book(served)
    f = figures(d, by_dates(d))
    checks, (exams, parts) = criteria(f), describe(d, book(delayed))
    return {"passed": all(checks.values()), "checks": checks,
            "examined": all(e["effect"] > 0 for e in exams.values()), **f,
            "unpriced": served.filter(PAY, pl.col("before").is_null() | pl.col("after").is_null())
            ["day"].to_list(), "examinations": exams, "parts": parts}  # fmt: skip


def sealed(served: pl.DataFrame) -> dict:
    d = book(served)
    net, over = net_test(d), compare(d, PAY)
    return {"passed": net["effect"] > 0 and over["effect"] > 0, "net": net,
            "over_other_days": over}  # fmt: skip


def config() -> dict:
    return {"hours": paydays.HOURS, "stretches": paydays.STRETCHES, "spread_bp": SPREAD_BP,
            "commission_bp": 4 * markets.COMMISSION_BP["USDJPY"], "strategy_trial": TRIAL,
            "financing": markets.FINANCING["USDJPY"] + paydays.RETAIL_MARKUP, "reps": REPS,
            "delay": DELAY, "exception": "PROTOCOL 14", "map_cells": 3}  # fmt: skip


def run(command: str) -> None:
    done = {r["hypothesis"]: r["results"] for r in registry.records()}
    name = {"random": "H23.random", "H23": "H23", "holdout": "H23.holdout"}[command]
    needs = {"H23": "H23.random", "holdout": "H23"}.get(command)
    if needs and not done.get(needs, {}).get("passed"):
        raise SystemExit(f"{needs} has not passed")
    if command == "holdout" and not done["H23"]["examined"]:
        raise SystemExit("an examination of H23 lost money")
    if needs and name in done:
        raise SystemExit(f"{name} already ran, and it runs once")
    if command == "random":
        results = validate(hidden())
        registry.log("validation", name, config() | {"histories": HISTORIES}, results)
    elif command == "H23":
        served = paydays.load("strategy", "H23")
        late = paydays.prices(markets.scan(["USDJPY"]), DELAY)
        results = evaluate(served, paydays.legs(late, served.select("day", "kind")))
        registry.log("trial", name, config(), results)
    else:
        results = sealed(paydays.load("holdout", "H23"))
        registry.log("trial", name, config(), results)
    print(json.dumps(results, indent=1, default=str))


def main() -> None:
    if sys.argv[1:] == ["power"]:
        power()
    elif len(sys.argv) == 2 and sys.argv[1] in ("random", "H23", "holdout"):
        run(sys.argv[1])
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
