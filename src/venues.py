"""H19, the same coin held on Binance and Hyperliquid in opposite directions (HYPOTHESES.md).

uv run python -m src.venues random       # validation on random sides, logged; before H19
uv run python -m src.venues H19          # the research period, logged
uv run python -m src.venues confirm      # the confirmation year, logged; only if H19 passed
"""

import argparse
import json
import math
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from itertools import count

import numpy as np
import polars as pl

from src import costs, registry
from src.carry import criteria
from src.data import HOLDOUT_START, scan
from src.hyperliquid import HL
from src.official import _read
from src.stats import bootstrap_test, max_drawdown, sharpe
from src.universe import UNIVERSE

# Decisions at 08:00 UTC, a settlement on both venues. Hyperliquid's archive loses the last hours of
# some 120 days of 2024, so midnight often has no price; before noon it is complete.
OPEN = timedelta(hours=8)
RESEARCH = (datetime(2023, 5, 27, 8, tzinfo=UTC), datetime(2025, 3, 31, 8, tzinfo=UTC))
CONFIRMATION = (datetime(2025, 4, 1, 8, tzinfo=UTC), datetime(2026, 3, 31, 8, tzinfo=UTC))
HOUR, DAY, WEEK = timedelta(hours=1), timedelta(days=1), timedelta(days=7)
SLOTS = 10  # one per universe member, each of 1/SLOTS of the capital per venue
WINDOW, HORIZON = 7, 28  # days of the signal, and days at its pace that must cover the round trip
FEES = 0.0005 + costs.TAKER  # Binance's base taker fee and Hyperliquid's
TRANSFER = 0.0002  # on the collateral moved between venues each day
MAINTENANCE = 0.10  # a venue's equity over its notional, at the worst price of each hour
TRIAL, BOOKS, MAX_REJECTED = 7, 2000, 0.06
MIN_TRIPS, MAX_DRAWDOWN = 100, 0.05


def hourly(
    minutes: pl.DataFrame, bn_funding: pl.DataFrame, hl: pl.DataFrame, mapping: pl.DataFrame
) -> pl.DataFrame:
    """One row per symbol and hour end `time`, on a complete grid while both venues list the coin.

    `minutes` has the close of the 1m bar that opens two minutes before the hour, the instant of
    Hyperliquid's last snapshot of the hour (stamped at the open of its last minute). Without one
    of the two prices an hour is not `priced`: no trade happens, and the mark keeps the last gap.
    `hl` has a null mid when its last snapshot is older than that. Rates are those settled at
    `time`; an hour missing from Hyperliquid's archive takes the last known rate, because the
    missing hours are the last of the day and counting them as zero would bias the difference.
    """
    h = hl.join(mapping.select("symbol", "coin", "factor"), on="coin").select(
        "symbol",
        time=pl.col("time") + HOUR,
        hl=pl.col("mid") * pl.col("factor"),
        hl_rate="funding",
        impact="impact_bps",
    )
    span = h.group_by("symbol").agg(a=pl.col("time").min(), b=pl.col("time").max())
    ends = minutes.group_by("symbol").agg(c=pl.col("time").min(), d=pl.col("time").max())
    grid = (
        span.join(ends, on="symbol")
        .with_columns(a=pl.max_horizontal("a", "c"), b=pl.min_horizontal("b", "d"))
        .filter(pl.col("a") <= pl.col("b"))
        .select("symbol", time=pl.datetime_ranges("a", "b", "1h"))
        .explode("time")
    )
    rates = bn_funding.group_by("symbol", time=pl.col("time").dt.round("1h")).agg(
        bn_rate=pl.col("funding_rate").sum()
    )
    priced = pl.col("hl").is_not_null() & (pl.col("volume") > 0).fill_null(False)
    return (
        grid.join(minutes, on=["symbol", "time"], how="left")
        .join(h, on=["symbol", "time"], how="left")
        .join(rates, on=["symbol", "time"], how="left")
        .sort("symbol", "time")
        .with_columns(priced=priced, bn=pl.col("bn").forward_fill().over("symbol"))
        .with_columns(
            hl=pl.col("bn")
            * pl.when("priced").then(pl.col("hl") / pl.col("bn")).forward_fill().over("symbol"),
            hl_rate=pl.col("hl_rate").forward_fill().over("symbol"),
            bn_rate=pl.col("bn_rate").fill_null(0.0),
        )
    )


def day_of(column: str) -> pl.Expr:
    """The decision that opened the day in which the hour ending at `column` falls."""
    return (pl.col(column) - HOUR - OPEN).dt.truncate("1d") + OPEN


def signals(hours: pl.DataFrame, universe: pl.DataFrame) -> pl.DataFrame:
    """Per symbol and decision: `diff`, Hyperliquid's rates minus Binance's settled in the WINDOW
    days up to but not including that instant; the round trip it has to cover, at the last hour's
    impact; and whether the coin is in the month's universe."""
    settled = (pl.col("hl_rate") - pl.col("bn_rate")).shift(1).rolling_sum(WINDOW * 24)
    return (
        hours.sort("symbol", "time")
        .with_columns(diff=settled.over("symbol"))
        .filter(pl.col("time").dt.hour() == OPEN.seconds // 3600)
        .join(
            universe.select("symbol", "rank", month="month"),
            left_on=["symbol", pl.col("time").dt.truncate("1mo")],
            right_on=["symbol", "month"],
            how="left",
        )
        .select(
            "symbol", "time", "bn", "priced", "diff", "rank",
            round_trip=2 * (FEES + 2 * pl.col("impact") / 1e4),
            final=pl.col("time") == pl.col("time").filter("priced").max().over("symbol"),
        )
        .sort("symbol", "time")
    )  # fmt: skip


def positions(sig: pl.DataFrame, start: datetime, end: datetime, slots: int = SLOTS):
    """Signed units per symbol and day from `start` to `end`, positive when long on Binance and
    short on Hyperliquid, and the `trip` (a position from opening to closing) of each.

    Open against the sign of `diff` when its pace over HORIZON days exceeds the round trip; close
    when it reaches zero or turns, when the coin leaves the universe, or at the last decision at
    which both venues trade it (delistings are announced); back to equal size on the 1st of each
    month.
    """
    rows, trip = [], 0
    window = sig.filter(pl.col("time").is_between(start, end))
    for (symbol,), g in window.group_by("symbol", maintain_order=True):
        units = 0.0
        for d in g.iter_rows(named=True):
            before, closed = units, trip
            if d["priced"]:
                member = d["rank"] is not None and d["diff"] is not None
                stop = not member or d["final"] or d["time"] == end
                if units and (stop or units * d["diff"] <= 0):
                    units = 0.0
                if not stop and (
                    units
                    or (d["round_trip"] and HORIZON / WINDOW * abs(d["diff"]) > d["round_trip"])
                ):
                    if not units:
                        trip += 1
                    if not units or d["time"].day == 1:
                        units = math.copysign(1 / slots / d["bn"], units or d["diff"])
            if before or units:
                rows.append((symbol, d["time"], before, units, closed, trip))
    schema = {"symbol": pl.String, "time": sig.schema["time"], "before": pl.Float64,
              "units": pl.Float64, "trip_before": pl.Int64, "trip": pl.Int64}  # fmt: skip
    return pl.DataFrame(rows, schema=schema, orient="row")


def ledger(hours: pl.DataFrame, held: pl.DataFrame, slip: pl.Series) -> pl.DataFrame:
    """Cash flows per trip and day, over the capital. A day runs from its 08:00 to the next, its
    trades are at its start, and settlements belong to whoever held before them. `slip` is the
    slippage on each venue at each row of `held`."""
    prices = hours.select("symbol", "time", "bn", "hl")
    at_open = held.with_columns(slip=slip).join(prices, on=["symbol", "time"])
    same = pl.col("trip") == pl.col("trip_before")
    unit_cost = pl.col("bn") + pl.col("hl")
    trades = pl.concat(
        [
            at_open.filter(same).with_columns(q=(pl.col("units") - pl.col("before")).abs()),
            at_open.filter(~same).with_columns(q=pl.col("before").abs(), trip="trip_before"),
            at_open.filter(~same).with_columns(q=pl.col("units").abs()),
        ]
    ).select(
        "symbol", "time", "trip",
        fees=pl.col("q") * (0.0005 * pl.col("bn") + costs.TAKER * pl.col("hl")),
        slippage=pl.col("q") * pl.col("slip") * unit_cost,
        turnover=pl.col("q") * unit_cost,
    )  # fmt: skip
    trades = trades.filter(pl.col("turnover") > 0)
    path = (
        hours.sort("symbol", "time")
        .with_columns(
            day=day_of("time"),
            d_bn=pl.col("bn").diff().over("symbol"),
            d_hl=pl.col("hl").diff().over("symbol"),
        )
        .join(
            held.filter(pl.col("units") != 0).select("symbol", "units", "trip", day="time"),
            on=["symbol", "day"],
        )
        .group_by("symbol", "trip", time="day")
        .agg(
            gap=(pl.col("units") * (pl.col("d_bn") - pl.col("d_hl"))).sum(),
            funding=(
                pl.col("units")
                * (pl.col("hl_rate") * pl.col("hl") - pl.col("bn_rate") * pl.col("bn"))
            ).sum(),
            leg=(pl.col("units") * pl.col("d_bn")).sum(),
        )
    )
    keys = ["symbol", "time", "trip"]
    return (
        pl.concat([path, trades], how="diagonal")
        .group_by(keys)
        .agg(pl.col("gap", "funding", "leg", "fees", "slippage", "turnover").sum())
        .sort("time", "symbol", "trip")
    )


def daily(flows: pl.DataFrame, start: datetime, end: datetime, bill: pl.DataFrame) -> pl.DataFrame:
    """The book per day over the whole capital, idle or not, and `net` in excess of the bill."""
    days = pl.DataFrame({"time": pl.datetime_range(start, end, DAY, time_unit="ms", eager=True)})
    value = ["gap", "funding", "leg", "fees", "slippage", "turnover"]
    return (
        days.join(flows.group_by("time").agg(pl.col(value).sum()), on="time", how="left")
        .with_columns(pl.col(value).fill_null(0.0))
        .with_columns(date=pl.col("time").dt.date())
        .sort("date")
        .join_asof(bill, on="date", strategy="backward", allow_exact_matches=False)
        .with_columns(transfer=TRANSFER * pl.col("leg").abs())
        .with_columns(
            gross=pl.col("gap") + pl.col("funding"),
            costs=pl.col("fees") + pl.col("slippage") + pl.col("transfer"),
        )
        .with_columns(net=pl.col("gross") - pl.col("costs") - pl.col("bill"))
        .sort("time")
    )


def equity(extremes: pl.DataFrame, hours: pl.DataFrame, held: pl.DataFrame) -> pl.DataFrame:
    """Per hour, the lower of the two venues' equity over its notional, if every coin sat at its
    worst price of the hour at once. Each venue starts the day with half of the capital."""
    opens = hours.select("symbol", day="time", p0="bn")
    e = (
        extremes.with_columns(day=day_of("time"))
        .join(
            held.filter(pl.col("units") != 0).select("symbol", "units", day="time"),
            on=["symbol", "day"],
        )
        .join(opens, on=["symbol", "day"])
    )
    up, down = (
        pl.col("units") * (pl.col("high") - pl.col("p0")),
        pl.col("units") * (pl.col("low") - pl.col("p0")),
    )
    return (
        e.group_by("time")
        .agg(
            binance=0.5 + pl.min_horizontal(up, down).sum(),
            hyperliquid=0.5 - pl.max_horizontal(up, down).sum(),
            notional=(pl.col("units").abs() * pl.col("high")).sum(),
        )
        .select("time", worst=pl.min_horizontal("binance", "hyperliquid") / pl.col("notional"))
        .sort("time")
    )


def bills() -> pl.DataFrame:
    """The 3-month Treasury bill per calendar day, from its discount rate; used from the day after
    its date."""
    d = pl.col("value") / 100
    return _read("DTB3").drop_nulls().select("date", bill=d / (360 - 91 * d)).sort("date")


def load(start: datetime, end: datetime):
    """Hourly prices and rates, signals, hourly extremes, Hyperliquid's hours and the mapping."""
    universe = pl.read_parquet(UNIVERSE).filter(pl.col("month").is_between(start - 31 * DAY, end))
    mapping = pl.read_parquet(costs.MAPPING).filter(
        pl.col("symbol").is_in(universe["symbol"].unique().implode())
    )
    symbols, first, time = mapping["symbol"].to_list(), start - WEEK - DAY, pl.col("time")
    window = time.is_between(first, end)
    minutes = pl.concat(
        scan("klines/1m", [s])
        .filter(window, time.dt.minute() == 59)
        .select("symbol", time=time + timedelta(minutes=1), bn="close", volume="volume")
        .collect()
        for s in symbols
    )
    funding = scan("fundingRate", symbols).filter(window).collect()
    window = window & (time < HOLDOUT_START)
    hl = pl.scan_parquet(HL / "ctx_hourly" / "*.parquet").filter(window).collect()
    last = pl.scan_parquet(HL / "ctx_minute" / "*.parquet").filter(window, time.dt.minute() == 59)
    last = last.select("coin", time.dt.truncate("1h"), exact=pl.lit(True)).collect()
    exact = hl.join(last, on=["coin", "time"], how="left").with_columns(
        mid=pl.when("exact").then("mid")
    )
    hours = hourly(minutes, funding, exact, mapping)
    extremes = scan("bars/1h", symbols).filter(window).select("symbol", "time", "high", "low")
    return hours, signals(hours, universe), extremes.collect(), hl, mapping


def slippage(held: pl.DataFrame, hl: pl.DataFrame, mapping: pl.DataFrame) -> pl.Series:
    """Hyperliquid's slippage at the minute of each row (PROTOCOL §6), charged on both venues."""
    fills = held.select("symbol", "time")
    return costs.slippage(fills, hl, mapping, costs.at_minute(fills, mapping))


def run(data: tuple, start: datetime, end: datetime, keep: pl.Expr | None = None, slots=SLOTS):
    hours, sig, _, hl, mapping = data
    sig = sig if keep is None else sig.filter(keep)
    held = positions(sig, start, end, slots)
    flows = ledger(hours, held, slippage(held, hl, mapping))
    return held, flows, daily(flows, start, end, bills())


def months(r: pl.DataFrame) -> pl.Series:
    return r["time"].dt.strftime("%Y-%m")


DRAWS = {  # how the random sides are shared; the first one decides the validation
    "coin_month": ["symbol", "month"],
    "trip": ["trip"],
    "month": ["month"],
}


def random_books(flows: pl.DataFrame, r: pl.DataFrame, by: list[str], books: int, seed: int):
    """Gross daily returns (books x days) of the strategy's positions with sides drawn at random,
    one draw per group of `by`."""
    f = flows.with_columns(month=pl.col("time").dt.truncate("1mo"))
    f = f.with_columns(g=pl.col("gap") + pl.col("funding"), k=pl.struct(by).rank("dense") - 1)
    matrix = np.zeros((int(f["k"].max()) + 1, r.height))
    day = f.join(r.with_row_index("i").select("i", "time"), on="time", maintain_order="left")["i"]
    np.add.at(matrix, (f["k"].to_numpy(), day.to_numpy()), f["g"].to_numpy())
    return np.random.default_rng(seed).choice([-1.0, 1.0], size=(books, len(matrix))) @ matrix


def accepted(t: dict) -> tuple[bool, bool]:
    """Whether both tests pass, before and after deflating for the trial count."""
    boot = t["bootstrap_p"] < 0.05
    return t["psr"] > 0.95 and boot, t["dsr"] > 0.95 and boot


def validate(flows: pl.DataFrame, r: pl.DataFrame, books: int = BOOKS) -> dict:
    """Books with random sides must earn nothing gross, and the two tests together may accept at
    most MAX_REJECTED of them before any deflation."""
    out, label = {}, months(r)
    for k, (name, by) in enumerate(DRAWS.items()):
        g = random_books(flows, r, by, books, 190 + k)
        with ThreadPoolExecutor(4) as ex:
            tests = list(
                ex.map(lambda x, seed: criteria(x, label, seed, TRIAL), g, count(19_000_000))
            )
        mean, (plain, deflated) = g.mean(axis=1), np.mean([accepted(t) for t in tests], axis=0)
        out[name] = {
            "gross_mean": float(mean.mean()),
            "gross_se": float(mean.std(ddof=1) / math.sqrt(books)),
            "volatility": float(g.std(axis=1).mean() * math.sqrt(365)),
            "variance_ratio_28d": float(np.mean([t["variance_ratio_28d"] for t in tests])),
            "accepted": float(plain),
            "accepted_deflated": float(deflated),
        }
    first = out[next(iter(DRAWS))]
    centred = abs(first["gross_mean"]) <= 2 * first["gross_se"]
    return out | {"passed": centred and first["accepted"] <= MAX_REJECTED}


def evaluate(data: tuple, start: datetime, end: datetime, trial: int, min_trips: int) -> dict:
    """The strategy over one period: tests, hard constraints, stability and descriptions. The
    quarters and the liquidity halves decide only in the research period (`trial` above 1)."""
    hours, sig, extremes, *_ = data
    held, flows, r = run(data, start, end)
    net, label = r["net"].to_numpy(), months(r)

    def mean_net(keep: pl.Expr, slots: int = SLOTS) -> float:
        return float(run(data, start, end, keep, slots)[2]["net"].mean() * 365)

    t = criteria(net, label, trial=trial)
    quarter = r.group_by(quarter=pl.col("time").dt.truncate("1q")).agg(
        net=pl.col("net").sum(), days=pl.len()
    )
    quarter = quarter.filter(pl.col("days") >= 89).sort("quarter")  # complete ones
    without = {s: mean_net(pl.col("symbol") != s) for s in held["symbol"].unique().sort()}
    halves = {
        "1-5": mean_net(pl.col("rank") <= SLOTS // 2, SLOTS // 2),
        "6-10": mean_net(pl.col("rank") > SLOTS // 2, SLOTS // 2),
    }
    worst = equity(extremes, hours, held)["worst"].min()
    trips, drawdown = held["trip"].max(), max_drawdown(net)
    checks = {
        "sharpe": t["dsr"] > 0.95,
        "bootstrap": t["bootstrap_p"] < 0.05,
        "trips": trips >= min_trips,
        "drawdown": drawdown <= MAX_DRAWDOWN,
        "margin": worst >= MAINTENANCE,
        "without_one": min(without.values()) > 0,
    }
    if trial > 1:
        checks["quarters"] = float((quarter["net"] > 0).mean()) >= 2 / 3
        checks["halves"] = min(halves.values()) > 0
    parts = ["gap", "funding", "gross", "fees", "slippage", "transfer", "bill", "net", "turnover"]
    by_month = r.group_by(month=label).agg(pl.col("net").sum()).sort("month")
    gain = pl.col("gap") + pl.col("funding") - pl.col("fees") - pl.col("slippage")
    coins = flows.group_by("symbol").agg(net=gain.sum()).sort("net")
    least = min(without, key=without.get)
    ci = bootstrap_test(net, label, "greater")
    return {
        "passed": all(checks.values()), "checks": checks, "tests": t, "days": r.height,
        "sharpe": sharpe(net), "volatility": float(net.std(ddof=1) * math.sqrt(365)),
        "net_ci": [ci["ci_low"] * 365, ci["ci_high"] * 365],
        "annual": {c: float(r[c].mean() * 365) for c in parts},
        "trips": trips, "open": held.filter(pl.col("units") != 0).height / r.height,
        "max_drawdown": drawdown, "worst_equity": worst,
        "quarters": quarter.select("quarter", "net").to_dicts(), "halves": halves,
        "without_least": [least, without[least]], "months": by_month.to_dicts(),
        "coins": coins.head(3).to_dicts() + coins.tail(5).to_dicts(),
        "net_free_binance_slippage": float((r["net"] + r["slippage"] / 2).mean() * 365),
    }  # fmt: skip


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("run", choices=["random", "H19", "confirm"])
    command = ap.parse_args().run
    done = {r["hypothesis"]: r["results"] for r in registry.records()}
    needs = {"H19": "H19.random_sides", "confirm": "H19"}.get(command)
    if needs and not done.get(needs, {}).get("passed"):
        raise SystemExit(f"{needs} has not passed")
    period = CONFIRMATION if command == "confirm" else RESEARCH
    config = {
        "period": period, "universe": "top 10 listed on both", "decision": "08:00 UTC",
        "window": WINDOW, "horizon": HORIZON, "slots": SLOTS, "fees": FEES, "transfer": TRANSFER,
        "maintenance": MAINTENANCE, "strategy_trial": TRIAL, "reps": 2000,
    }  # fmt: skip
    data = load(*period)
    if command == "random":
        _, flows, r = run(data, *period)
        results = validate(flows, r)
        registry.log("validation", "H19.random_sides", config | {"books": BOOKS}, results)
    elif command == "H19":
        results = evaluate(data, *period, trial=TRIAL, min_trips=MIN_TRIPS)
        registry.log("trial", "H19", config, results)
    else:
        results = evaluate(data, *period, trial=1, min_trips=MIN_TRIPS // 2)
        registry.log("trial", "H19.confirmation", config, results)
    print(json.dumps(results, indent=1, default=str))


if __name__ == "__main__":
    main()
