"""Does the simulator hold? The control's paper log against the backtest (docs/PAPER.md §3).

    uv run python -m src.compare    # evaluated once, logged; before 8 clean weeks it only counts

It never writes to the log. The archives that cover the clean weeks must be on disk first.
"""

import json
import math
from datetime import UTC, datetime

import polars as pl

from src import costs, registry
from src.backtest import book
from src.carry import COMPONENTS, DAY, MS, WEEK, panel, rebalances, returns
from src.data import files, scan
from src.paper import HOUR, UTC_MS, account, at, read

NAME = "PAPER.control_comparison"
# The first rebalance after the timer started. The fix of a failed check moves it to the first
# rebalance after the fix, which restarts the count.
COUNT_FROM = datetime(2026, 12, 24, tzinfo=UTC)
WEEKS = 8
MIN_CORRELATION, MAX_BIAS_SE, MAX_SLIPPAGE, MAX_FUNDING, MIN_CLEAN = 0.95, 2.0, 1.25, 0.10, 2 / 3


def day(observation: dict) -> datetime:
    return at(observation).replace(hour=0, minute=0, second=0, microsecond=0)


def clean_weeks(log: list[dict]) -> tuple[list[datetime], int]:
    """The rebalance times that start a clean week, and how many weeks have ended since COUNT_FROM.
    A week needs 8 marks on time: its rebalance, 6 more days, and the one that closes it."""
    on_time = {day(o): o for o in log if at(o) - day(o) <= HOUR}
    ended = rebalances(COUNT_FROM, max(COUNT_FROM, at(log[-1]) - WEEK + MS)) if log else []

    def clean(due: datetime) -> bool:
        plan = on_time[due]["rebalance"] if due in on_time else None
        return (
            plan is not None
            and datetime.fromisoformat(plan["due"]) == due
            and all(due + i * DAY in on_time for i in range(8))
        )

    return [due for due in ended if clean(due)], len(ended)


def symbols(plan: dict) -> dict[str, str]:
    """The Binance symbol of each coin traded at a rebalance."""
    kept = [s for s in plan["universe"] if s not in plan["excluded"]]
    names = {c: s for s in kept for c, _ in costs.candidates(s) if c in plan["weights"]}
    if len(set(names.values())) != len(plan["weights"]):
        raise ValueError(f"no one-to-one Binance symbols at the rebalance of {plan['due']}")
    return names


def missing(log: list[dict], names: dict[str, str], end: datetime) -> list[str]:
    """Archive files the replay needs, up to `end`, that are not on disk: Hyperliquid's costs for
    every day, and Binance's bars and funding for every month in which a coin is held."""
    span = pl.datetime_range(day(log[0]), end, DAY, closed="left", eager=True)
    out = [f"{kind}/{d:%Y%m%d}" for kind in ("ctx_hourly", "ctx_minute") for d in span
           if not (costs.HL / kind / f"{d:%Y%m%d}.parquet").exists()]  # fmt: skip
    # a coin is held from one observation to the next, whatever the gap between them
    held = {(names[c], f"{d:%Y-%m}") for o, later in zip(log, log[1:], strict=False)
            for c in o["quotes"] for d in span if day(o) <= d < day(later)}  # fmt: skip
    for kind in ("klines/1d", "fundingRate"):
        have = {(p.parent.name, p.stem) for p in files(kind, sorted(set(names.values())))}
        out += [f"{kind}/{s}/{month}" for s, month in sorted(held - have)]
    return out


def incomplete(log: list[dict], names: dict[str, str], end: datetime) -> list[str]:
    """Days whose files are on disk but cut short: a coin held without its daily bar or without its
    24 hours of costs. The replay would give no error, only a wrong result, and it runs once."""
    span = pl.datetime_range(day(log[0]), end, DAY, closed="left", eager=True)
    held = pl.DataFrame(
        [(c, names[c], d) for o, later in zip(log, log[1:], strict=False)
         for c in o["quotes"] if not later["quotes"].get(c, {}).get("delisted")
         for d in span if day(o) <= d < day(later)],
        schema={"coin": pl.String, "symbol": pl.String, "open_time": UTC_MS}, orient="row",
    )  # fmt: skip
    bars = scan("klines/1d", sorted(set(names.values())), forward=True)
    bars = bars.select("symbol", "open_time").collect()
    no_bar = held.join(bars, on=["symbol", "open_time"], how="anti").sort("symbol", "open_time")
    hours = costs.hourly(forward=True).filter(pl.col("time") >= span[0], pl.col("time") < end)
    hours = hours.group_by("coin", open_time=pl.col("time").dt.truncate("1d")).len()
    short = (
        held.join(hours, on=["coin", "open_time"], how="left")
        .filter(pl.col("len").fill_null(0) < 24)
        .group_by("open_time")
        .agg(pl.len())
        .sort("open_time")
    )
    return [f"klines/1d/{s}: no bar of {d:%Y-%m-%d}" for _, s, d in no_bar.iter_rows()] + [
        f"ctx_hourly/{d:%Y%m%d}: hours missing in {n} coins" for d, n in short.iter_rows()
    ]


def replay(log: list[dict], names: dict[str, str], end: datetime) -> pl.DataFrame:
    """The recorded weights through backtest.book, on Binance daily bars and the archives' costs,
    from the first observation to `end`. A late rebalance trades at the open of its day; it only
    sets the positions that the next clean week starts from."""
    targets = pl.DataFrame(
        [(names[c], day(o), w) for o in log if o["rebalance"] and day(o) < end
         for c, w in o["rebalance"]["weights"].items()],
        schema={"symbol": pl.String, "open_time": UTC_MS, "weight": pl.Float64}, orient="row",
    )  # fmt: skip
    start = day(log[0])
    daily = scan("klines/1d", sorted(set(names.values())), forward=True)
    daily = daily.filter(pl.col("open_time") >= start, pl.col("open_time") < end).collect()
    hl = costs.hourly(forward=True).filter(pl.col("time") >= start, pl.col("time") < end)
    mapping = (
        pl.DataFrame({"coin": list(names), "symbol": list(names.values())})
        .join(hl, on="coin")
        .group_by("symbol", "coin")
        .agg(
            first_hl=pl.col("time").min(),
            last_hl=pl.col("time").max(),
            median_impact_bps=pl.col("impact_bps").median(),
        )
    )
    times = targets["open_time"].unique().sort()
    return book(panel(daily, targets, times, mapping, forward=True), targets)


def checks(paper: pl.DataFrame, backtest: pl.DataFrame, clean: list[datetime], ended: int) -> dict:
    """PAPER §3's table, from both books' daily components."""
    weeks = pl.DataFrame({"week": clean}, schema={"week": UTC_MS})
    days = weeks.select("week", open_time=pl.datetime_ranges("week", pl.col("week") + 6 * DAY))
    days = days.explode("open_time")
    both = days.join(paper, on="open_time").join(backtest, on="open_time", suffix="_bt")
    if both.height != 7 * len(clean):
        raise ValueError(f"{both.height} days in both books, expected {7 * len(clean)}")
    total = both.select(pl.exclude("week", "open_time").sum()).row(0, named=True)
    weekly = both.group_by("week").agg(d=(pl.col("gross") - pl.col("gross_bt")).sum())["d"]
    table = {
        "correlation": (both.select(pl.corr("gross", "gross_bt")).item(), MIN_CORRELATION),
        "weekly_bias": (abs(weekly.mean()), MAX_BIAS_SE * weekly.std() / math.sqrt(len(weekly))),
        "slippage_ratio": (
            total["slippage"] / total["traded"] / (total["slippage_bt"] / total["traded_bt"]),
            MAX_SLIPPAGE,
        ),
        "funding_gap": (
            abs(total["funding"] - total["funding_bt"]) / both["funding_bt"].abs().sum(),
            MAX_FUNDING,
        ),
        "clean_share": (len(clean) / ended, MIN_CLEAN),
    }
    at_least = {"correlation", "clean_share"}
    results = {
        k: {"value": x, "limit": y, "passed": x >= y if k in at_least else x <= y}
        for k, (x, y) in table.items()
    }
    return {
        "passed": all(r["passed"] for r in results.values()),
        "checks": results,
        "weekly_difference": weekly.mean(),
        "paper": {c: total[c] for c in COMPONENTS},
        "backtest": {c: total[f"{c}_bt"] for c in COMPONENTS},
    }


def compare(log: list[dict]) -> dict:
    """The one evaluation, on the first WEEKS clean weeks, whenever it is run."""
    config = {
        "count_from": COUNT_FROM.isoformat(), "weeks": WEEKS, "min_correlation": MIN_CORRELATION,
        "max_bias_se": MAX_BIAS_SE, "max_slippage_ratio": MAX_SLIPPAGE,
        "max_funding_gap": MAX_FUNDING, "min_clean_share": MIN_CLEAN,
    }  # fmt: skip
    if any(r["hypothesis"] == NAME and r["config"]["count_from"] == config["count_from"]
           for r in registry.records()):  # fmt: skip
        raise SystemExit(f"already evaluated, once, for the count from {COUNT_FROM:%Y-%m-%d}")
    clean, ended = clean_weeks(log)
    if len(clean) < WEEKS:
        raise SystemExit(
            f"{len(clean)} clean weeks of the {WEEKS} required ({ended} ended since "
            f"{COUNT_FROM:%Y-%m-%d}): {WEEKS - len(clean)} to go, nothing computed"
        )
    clean = clean[:WEEKS]
    end = clean[-1] + WEEK
    ended = (end - COUNT_FROM) // WEEK
    log = [o for o in log if day(o) <= end]
    names = {c: s for o in log if o["rebalance"] for c, s in symbols(o["rebalance"]).items()}
    if absent := missing(log, names, end) or incomplete(log, names, end):
        raise SystemExit("archives missing or cut short, nothing computed:\n" + "\n".join(absent))
    paper = returns(account(log)).with_columns(pl.col("open_time").dt.truncate("1d"))
    results = checks(paper, returns(replay(log, names, end)), clean, ended)
    results = {"weeks": [f"{w:%Y-%m-%d}" for w in clean], "weeks_ended": ended} | results
    registry.log("validation", NAME, config, results)
    return results


if __name__ == "__main__":
    print(json.dumps(compare(read()), indent=1))
