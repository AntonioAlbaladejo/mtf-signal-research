"""H22: does the dollar rise before the Tokyo fixing on Japanese payment days, and fall after it?

    uv run python -m src.payday_map random   # validation on random dates, logged, first, 1 min
    uv run python -m src.payday_map H22      # the map of 2003-2014, logged, once

An exploratory map (PROTOCOL §10), not a strategy. The payment days of 2015-2023 stay closed: the
rule that decides whether a strategy follows needs only the noise of the other days.
"""

import sys

import numpy as np
import polars as pl

from src import paydays, registry
from src.positioning import bootstrap, contrast, share_beyond
from src.stats import N, fdr

CELLS = ("both", "before", "after")  # the first decides; every one is signed as published
ALPHA = 2 * (1 - N.cdf(paydays.Z))  # of the cell that decides, two-sided: 0.012
Q = 0.05
REPS = 10_000  # months resampled, and sets of random dates
YEARS_PER_BIN = 3  # when days are matched by weekday: a single year has about 20 free Fridays
COST_BP = 2.33  # per payment day (DATA §17)
TRIAL_Z = 3.22  # of strategy number 10
MIN_POWER = 0.5
HISTORIES = 2000
MAX_REJECTED = 0.06
SEED = 220


def table(served: pl.DataFrame) -> pl.DataFrame:
    """Every priced business day with the three measures in basis points, and what it is next to."""
    pay = pl.col("kind") == "pay"
    year, weekday = pl.col("day").dt.year(), pl.col("day").dt.weekday()
    return (
        served.sort("day")
        .with_columns(
            eve=pay.shift(-1, fill_value=False) & (pl.col("kind") == "other"),
            following=pay.shift(1, fill_value=False) & (pl.col("kind") == "other"),
            last=pay & (pl.col("day") == pl.col("day").filter(pay).max().over(
                pl.col("day").dt.truncate("1mo"))),
            month=pl.col("day").dt.truncate("1mo"),
            year=year,
            weekday=weekday,
            by_weekday=(year - 2003) // YEARS_PER_BIN * 10 + weekday,
            after=-pl.col("after"),
        )
        .with_columns(both=pl.col("before") + pl.col("after"))
        .drop_nulls("both")
    )  # fmt: skip


def measure(d: pl.DataFrame, cell: str, bins: str = "year") -> pl.DataFrame:
    """The columns that the shared bootstrap reads: a value, and the group it is compared within."""
    return d.with_columns(excess=pl.col(cell), bin=pl.col(bins))


def compare(d: pl.DataFrame, event: pl.Expr, cell: str = "both", bins: str = "year") -> dict:
    """Mean of the event days minus that of the rest of `d`, within each bin, by months."""
    x = d.select(event.cast(pl.Int8)).to_series().to_numpy()
    return bootstrap(measure(d, cell, bins), x, REPS)[0]


def random_days(d: pl.DataFrame, x: np.ndarray, sets: int, seed: int):
    """Sets of random dates, with as many of each year and weekday as x has."""
    rng = np.random.default_rng(seed)
    stratum = (d["year"] * 10 + d["weekday"]).to_numpy()
    home = np.argsort(stratum, kind="stable")
    for _ in range(sets):
        out = np.empty_like(x)
        out[np.lexsort((rng.random(len(x)), stratum))] = x[home]
        yield out


def effects(d: pl.DataFrame, days, cells=CELLS) -> np.ndarray:
    """The effect of each set of dates (rows) in each cell (columns)."""
    parts = [measure(d, c) for c in cells]
    return np.array([[np.nanmean(contrast(p, x)[0]) for p in parts] for x in days])


def thinned(served: pl.DataFrame) -> tuple[pl.DataFrame, np.ndarray]:
    """The other days alone, some of them marked as if they paid: in each year and weekday, the
    same share that the payment days are of both kinds, counted on the calendar."""
    keys = ["year", "weekday"]
    both = served.filter(pl.col("kind") != "month_end").with_columns(
        year=pl.col("day").dt.year(), weekday=pl.col("day").dt.weekday()
    )
    share = both.group_by(keys).agg(share=(pl.col("kind") == "pay").mean())
    free = table(served).filter(pl.col("kind") == "other")
    free = free.join(share, on=keys, how="left", maintain_order="left")
    marked = pl.int_range(pl.len()).over(keys) < (pl.len().over(keys) * pl.col("share")).round()
    return free, free.select(marked.cast(pl.Int8)).to_series().to_numpy()


def validate(served: pl.DataFrame, histories: int = HISTORIES, seed: int = SEED) -> dict:
    """The test on random dates among the days that do not pay, which must not find anything."""
    if served.filter(pl.col("kind") == "pay")["before"].is_not_null().any():
        raise ValueError("the payment days must not be read here")
    d, x = thinned(served)
    null = effects(d, random_days(d, x, REPS, seed + 1))
    parts = [measure(d, c) for c in CELLS]
    planted = paydays.ASSUMED * paydays.PUBLISHED_BP
    months, dates, seen = [], [], []
    for i, days in enumerate(random_days(d, x, histories, seed)):
        tests = [bootstrap(p, days, 2000, i)[0] for p in parts]
        months.append([t["p_months"] for t in tests])
        dates.append([share_beyond(null[:, j], t["effect"]) for j, t in enumerate(tests)])
        # the same effect on every event moves the mean and leaves its error as it was
        effect = tests[0]["effect"] + planted
        se = (tests[0]["ci_high"] - tests[0]["ci_low"]) / 3.92
        seen.append(effect > paydays.Z * se and share_beyond(null[:, 0], effect) < ALPHA)
    months, dates = np.array(months), np.array(dates)
    p = np.maximum(months, dates)
    rejected = (p < 0.05).mean(0)
    found = float(np.mean([any(fdr(list(row), Q)) for row in p]))
    return {
        "passed": bool(max(rejected.max(), found) <= MAX_REJECTED),
        "rejected": dict(zip(CELLS, rejected.tolist(), strict=True)),
        "rejected_months": dict(zip(CELLS, (months < 0.05).mean(0).tolist(), strict=True)),
        "histories_with_a_discovery": found,
        "false_alarms_that_decide": float((p[:, 0] < ALPHA).mean()),
        "planted_bp": round(planted, 2), "planted_found": float(np.mean(seen)),
        "marked": int(x.sum()), "controls": int((x == 0).sum()),
    }  # fmt: skip


def strategy_power(effect: float, other: pl.DataFrame) -> float:
    """Chance that a strategy with this gross gain per payment day beats TRIAL_Z in 2015-2023.

    Normal approximation. The noise is that of the other days, weighted by the payment days of
    each year. Only the Sharpe ratio counts, so with every criterion it would be lower.
    """
    d = other.with_columns(x=pl.col("before") - pl.col("after"), year=pl.col("day").dt.year())
    noise = d.filter(pl.col("kind") == "other").group_by("year").agg(v=(pl.col("x") ** 2).mean())
    pay = d.filter(pl.col("kind") == "pay").group_by("year").agg(k=pl.len()).join(noise, on="year")
    n = pay["k"].sum()
    se = float(((pay["k"] * pay["v"]).sum() / n / n) ** 0.5)
    return 1 - N.cdf(TRIAL_Z - (effect - COST_BP) / se)


def evaluate(d: pl.DataFrame, other: pl.DataFrame) -> dict:
    """The three answers (PROTOCOL §10), whether the payment explains them, and what follows."""
    pay, rest = pl.col("kind") == "pay", pl.col("kind") == "other"
    main = d.filter(pay | rest)
    x = main.select(pay.cast(pl.Int8)).to_series().to_numpy()
    null = effects(main, random_days(main, x, REPS, 0))
    cells = []
    for j, cell in enumerate(CELLS):
        test, diff = bootstrap(measure(main, cell), x, REPS)
        test["p_dates"] = share_beyond(null[:, j], test["effect"])
        test["p"] = max(test["p_months"], test["p_dates"])
        e = main.with_columns(diff=pl.Series(diff)).filter(pay)
        years = dict(e.group_by("year").agg(pl.col("diff").mean()).sort("year").rows())
        same = float(np.mean([v * test["effect"] > 0 for v in years.values()]))
        raw = {k: main.filter(w)[cell].mean() for k, w in (("raw_pay", pay), ("raw_other", rest))}
        cells.append({"cell": cell, **test, **raw, "years": same, "by_year": years})
        if cell == "both":
            months = e.group_by("month").agg(pl.col("diff").sum()).sort("diff", descending=True)
            best = months["month"].head(3)
    for row, found in zip(cells, fdr([c["p"] for c in cells], Q), strict=True):
        row["discovery"] = found
    top = cells[0]
    friday, monday = pl.col("weekday") == 5, pl.col("weekday") == 1
    near = pl.col("eve") | pl.col("following")
    checks = {
        "same weekday": compare(main, pay, bins="by_weekday"),
        "against neighbours": compare(main.filter(pay | near), pay),
        "without Fridays": compare(main.filter(~friday), pay),
        "without the last of each month": compare(main.filter(~pl.col("last")), pay),
        "only Fridays": compare(main.filter(friday), pay, bins="by_weekday"),
        "only the last of each month": compare(main.filter(rest | pl.col("last")), pay),
        "without Mondays": compare(main.filter(~monday), pay),
        "without 2008": compare(main.filter(pl.col("year") != 2008), pay),
        "without the 3 best months": compare(main.filter(~pl.col("month").is_in(best.implode())),
                                             pay),
        "the day before, as if it paid": compare(main.filter(rest), pl.col("eve")),
        "the day after, as if it paid": compare(main.filter(rest), pl.col("following")),
        "month ends that do not pay": compare(d.filter(~pay), pl.col("kind") == "month_end"),
    }  # fmt: skip
    effect = top["effect"]
    names = list(checks)
    answers = {
        "differs": top["discovery"] and top["p"] < ALPHA,
        "stable": top["years"] >= paydays.MIN_YEARS,
        "pays": effect > COST_BP and top["raw_pay"] > COST_BP,
        "explained_by_payment": all(checks[k]["effect"] * effect > 0 for k in names[:4])
        and all(checks[k]["p_months"] < 0.05 for k in names[:2]),
    }
    power = {k: strategy_power(paydays.ASSUMED * v, other)
             for k, v in (("measured", effect), ("ci_low", top["ci_low"]),
                          ("ci_high", top["ci_high"]))}  # fmt: skip
    follows = all(answers.values()) and power["measured"] >= MIN_POWER
    return {"answers": answers, "strategy_power_at_two_thirds": power, "strategy_follows": follows,
            "cells": cells, "checks": checks}  # fmt: skip


def config() -> dict:
    return {"stretch": paydays.STRETCHES["map"], "hours": paydays.HOURS, "cells": CELLS,
            "alpha": ALPHA, "q": Q, "reps": REPS, "years_per_bin": YEARS_PER_BIN,
            "min_years": paydays.MIN_YEARS, "cost_bp": COST_BP, "trial_z": TRIAL_Z,
            "assumed": paydays.ASSUMED, "min_power": MIN_POWER}  # fmt: skip


def show(results: dict) -> None:
    wide = [{k: v for k, v in c.items() if k != "by_year"} for c in results.pop("cells")]
    checks = [{"check": k} | v for k, v in results.pop("checks").items()]
    with pl.Config(tbl_rows=-1, tbl_cols=-1, tbl_width_chars=200, fmt_str_lengths=40):
        print(pl.DataFrame(wide), pl.DataFrame(checks), results, sep="\n")


def main() -> None:
    if sys.argv[1:] == ["random"]:
        results = validate(paydays.load("map"))
        extra = {"histories": HISTORIES, "seed": SEED}
        registry.log("validation", "H22.random", config() | extra, results)
        print(results)
    elif sys.argv[1:] == ["H22"]:
        past = registry.records()
        if any(r["hypothesis"] == "H22" for r in past):
            raise SystemExit("H22 already ran, and it runs once")
        if not [r for r in past if r["hypothesis"] == "H22.random"][-1]["results"]["passed"]:
            raise SystemExit("the validation on random dates did not pass")
        results = evaluate(table(paydays.load("map", "H22")), paydays.load("strategy"))
        registry.log("map", "H22", config(), results)
        show(results)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
