"""H6.b, cross-sectional funding carry (HYPOTHESES.md): the signal, the book and its test runs.
The validation, the tests and the descriptions are shared with the other weekly books (H7).

uv run python -m src.carry random    # validation on random books, logged; before H6.b
uv run python -m src.carry H6.b      # tests and logs H6.b (run on a clean, committed tree)
"""

import argparse
import math
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import numpy as np
import polars as pl

from src import costs, registry
from src.backtest import book
from src.data import HOLDOUT_START, scan
from src.indicators import atr
from src.stats import (
    N,
    bootstrap_test,
    calmar,
    expected_max,
    max_drawdown,
    psr_z,
    sharpe,
    sortino,
    variance_ratio,
)
from src.universe import UNIVERSE30

START = datetime(2020, 7, 1, tzinfo=UTC)  # the first month with 30 universe members
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)  # a Thursday
WEEK, DAY, MS = timedelta(days=7), timedelta(days=1), timedelta(milliseconds=1)
BOOKS, MAX_REJECTED = 2000, 0.06  # validation: random books, share at p < 0.05
HL_COSTS = datetime(2023, 5, 20, tzinfo=UTC)  # Hyperliquid costs measured from here on
COMPONENTS = ["gross", "long", "funding", "fees", "slippage", "net", "traded"]


def rebalances(start: datetime, end: datetime) -> pl.Series:
    """Every 7 days at 00:00 UTC counted from the Unix epoch, in [start, end)."""
    first = EPOCH + WEEK * math.ceil((start - EPOCH) / WEEK)
    return pl.datetime_range(first, end, WEEK, closed="left", time_unit="ms", eager=True)


def carry(funding: pl.DataFrame, times: pl.Series) -> pl.DataFrame:
    """Per symbol and rebalance time t, the sum of the Binance rates settled from t − 7 days up to,
    but not including, the settlement at t, and how many there were. Settlements are stamped up
    to 47 ms after their hour, so looking up to 1 ms before t and before t − 7 days counts
    exactly those."""
    grid = funding.select(pl.col("symbol").unique()).join(
        pl.DataFrame({"open_time": times}), how="cross"
    )
    grid = grid.with_columns(now=pl.col("open_time") - MS, then=pl.col("open_time") - WEEK - MS)
    rates = costs.cumulative(funding.select("symbol", "time", rate="funding_rate"))
    count = costs.cumulative(funding.select("symbol", "time", rate=pl.lit(1.0)))
    return grid.select("symbol", "open_time").with_columns(
        signal=costs.cum_at(rates, grid, "now") - costs.cum_at(rates, grid, "then"),
        settlements=costs.cum_at(count, grid, "now") - costs.cum_at(count, grid, "then"),
    )


def candidates(
    daily: pl.DataFrame, funding: pl.DataFrame, universe: pl.DataFrame, times: pl.Series
) -> pl.DataFrame:
    """Eligible members per rebalance: in the month's universe, with ATR(14) on the daily bar
    closing at t and at least one settlement in the signal's window."""
    vol = daily.sort("symbol", "time").select(
        "symbol", open_time="time", atr_pct=atr(14).over("symbol") / pl.col("close")
    )
    return (
        carry(funding, times)
        .with_columns(month=pl.col("open_time").dt.truncate("1mo"))
        .join(universe.select("month", "symbol", "rank"), on=["month", "symbol"])
        .join(vol, on=["symbol", "open_time"])
        .filter(pl.col("atr_pct").is_not_null(), pl.col("settlements") > 0)
        .drop("month")
    )


def listed(cands: pl.DataFrame, mapping: pl.DataFrame) -> pl.DataFrame:
    """The candidates from HL_COSTS on whose symbol is listed on Hyperliquid at the rebalance."""
    return (
        cands.join(mapping.select("symbol", "first_hl", "last_hl"), on="symbol")
        .filter(
            pl.col("open_time") >= HL_COSTS,
            pl.col("open_time").is_between(pl.col("first_hl"), pl.col("last_hl")),
        )
        .drop("first_hl", "last_hl")
    )


def sides(cands: pl.DataFrame, score: str = "signal") -> pl.DataFrame:
    """Target weights: per rebalance, short the ⌊n/2⌋ highest `score` and long the ⌊n/2⌋ lowest,
    ties broken by symbol, with weights ∝ 1/(ATR/close) and a gross notional of 1."""
    i, n = pl.int_range(pl.len()).over("open_time"), pl.len().over("open_time")
    side = pl.when(i < n // 2).then(1.0).when(i >= n - n // 2).then(-1.0).otherwise(0.0)
    inv = 1 / pl.col("atr_pct")
    return (
        cands.sort("open_time", score, "symbol")
        .with_columns(side=side)
        .filter(pl.col("side") != 0)
        .select("symbol", "open_time", weight=pl.col("side") * inv / inv.sum().over("open_time"))
    )


def ar_scores(cands: pl.DataFrame, rho: float, rng: np.random.Generator) -> pl.DataFrame:
    """`cands` with a random `score`: per symbol, an AR(1) N(0, 1) process across the consecutive
    rebalances at which it is eligible, drawn afresh whenever it enters."""
    k = cands["open_time"].rank("dense").cast(pl.Int64).to_numpy() - 1
    j = cands["symbol"].rank("dense").cast(pl.Int64).to_numpy() - 1
    eligible = np.zeros((k.max() + 1, j.max() + 1), dtype=bool)
    eligible[k, j] = True
    s = rng.standard_normal(eligible.shape)
    for t in range(1, len(s)):
        s[t] = np.where(eligible[t - 1], rho * s[t - 1] + math.sqrt(1 - rho**2) * s[t], s[t])
    return cands.with_columns(score=s[k, j])


def flips(targets: pl.DataFrame) -> float:
    """Share of the positions held at two consecutive rebalances whose side changed."""
    t = targets.sort("symbol", "open_time").with_columns(
        prev=pl.col("weight").shift(1).over("symbol"),
        gap=pl.col("open_time").diff().over("symbol"),
    )
    held = t.filter(pl.col("gap") == WEEK)
    return float((held["weight"].sign() != held["prev"].sign()).mean())


def calibrate(cands: pl.DataFrame, target: float, seed: int = 0) -> float:
    """The AR(1) coefficient at which random books change side as often as `target`, by bisection
    with the same draws at every step."""
    lo, hi = 0.0, 1.0
    for _ in range(30):
        rho = (lo + hi) / 2
        f = flips(sides(ar_scores(cands, rho, np.random.default_rng(seed)), "score"))
        lo, hi = (rho, hi) if f > target else (lo, rho)
    return (lo + hi) / 2


def days(daily: pl.DataFrame, cands: pl.DataFrame, times: pl.Series) -> pl.DataFrame:
    """The book's daily bars: every symbol ever eligible, from the first rebalance, with its week
    and whether it is its `last` before it stops trading. A delisted contract stays in the archive
    as flat zero-volume bars, so a symbol's bars end at its last traded one."""
    traded = pl.col("open_time").filter(pl.col("volume") > 0).max().over("symbol")
    return (
        daily.filter(pl.col("symbol").is_in(cands["symbol"].unique().implode()))
        .filter(pl.col("open_time") >= times[0], pl.col("open_time") <= traded)
        .sort("open_time")
        .join_asof(pl.DataFrame({"week": times}), left_on="open_time", right_on="week")
        .sort("symbol", "open_time")
        .select(
            "symbol", "open_time", "open", "close", "week",
            tradable=pl.col("volume") > 0,
            last=(pl.col("open_time") == pl.col("open_time").max().over("symbol"))
            & (pl.col("open_time") < pl.col("open_time").max()),
        )
    )  # fmt: skip


def panel(
    daily: pl.DataFrame,
    cands: pl.DataFrame,
    times: pl.Series,
    mapping: pl.DataFrame | None = None,
    forward: bool = False,
    hl: pl.DataFrame | None = None,
) -> pl.DataFrame:
    """The book's daily bars with their costs (PROTOCOL §6): the rate a long pays each day, from
    Hyperliquid while the coin is listed there for the whole week, and slippage at each
    rebalance's open and at the last close of a symbol that stops trading. The research period and
    its mapping by default; `forward` reads the costs after the hold-out, and `hl` replaces
    Hyperliquid's hours on disk."""
    d = days(daily, cands, times)
    hl = costs.hourly(forward) if hl is None else hl
    mapping = pl.read_parquet(costs.MAPPING) if mapping is None else mapping
    binance = (
        scan("fundingRate", forward=forward).select("symbol", "time", "funding_rate").collect()
    )
    held = d.select(
        "symbol",
        direction=pl.lit(1),
        entry_time="open_time",
        exit_time=pl.col("open_time") + DAY,
        week_start="week",
        week_end=pl.col("week") + WEEK,
    )
    rate = costs.funding(held, hl, mapping, binance, span=("week_start", "week_end"))
    opens = d.filter(pl.col("open_time").is_in(times.implode())).select("symbol", time="open_time")
    exits = d.filter("last").select("symbol", time=pl.col("open_time") + DAY)
    minute = costs.at_minute(pl.concat([opens, exits]), mapping, forward)
    slip_open = opens.select(
        "symbol", open_time="time", slip_open=costs.slippage(opens, hl, mapping, minute)
    )
    slip_exit = exits.select(
        "symbol",
        open_time=pl.col("time") - DAY,
        slip_exit=costs.slippage(exits, hl, mapping, minute),
    )
    return (
        d.with_columns(funding=rate)
        .join(slip_open, on=["symbol", "open_time"], how="left")
        .join(slip_exit, on=["symbol", "open_time"], how="left")
        .drop("week", "last")
    )


def load() -> tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame]:
    """Candidates, the book's panel, and the daily bars, before the hold-out."""
    universe = pl.read_parquet(UNIVERSE30)
    symbols = universe["symbol"].unique().to_list()
    columns = ["symbol", "open_time", "time", "open", "high", "low", "close", "volume"]
    daily = scan("klines/1d", symbols).select(columns).collect()
    funding = scan("fundingRate", symbols).select("symbol", "time", "funding_rate").collect()
    times = rebalances(START, HOLDOUT_START)
    cands = candidates(daily, funding, universe, times)
    return cands, panel(daily, cands, times), daily


def returns(rows: pl.DataFrame) -> pl.DataFrame:
    """The book's daily components, summed over symbols."""
    return rows.group_by("open_time").agg(pl.col(COMPONENTS).sum()).sort("open_time")


def criteria(daily: np.ndarray, months: pl.Series, seed: int = 0, trial: int = 1) -> dict:
    """Criteria 1 and 2: the PSR against zero with its standard error widened by the 28-day
    variance ratio, its deflation for strategy trial number `trial` (the same for the first), and
    the one-sided calendar-month block bootstrap of the mean."""
    ratio = variance_ratio(daily)
    z = psr_z(daily) / math.sqrt(max(1.0, ratio))
    p = bootstrap_test(daily, months, "greater", seed=seed)["p"]
    return {"z": z, "variance_ratio_28d": ratio, "psr": N.cdf(z),
            "dsr": N.cdf(z - expected_max(trial)), "bootstrap_p": p}  # fmt: skip


def validate(
    draw: Callable[[], pl.DataFrame], p: pl.DataFrame, seed: int, books: int = BOOKS
) -> dict:
    """Validation: the random books whose targets `draw` returns must earn nothing gross, and each
    test may reject at 5 % in at most MAX_REJECTED of them. Book i's bootstrap uses seed + i."""
    rows = []
    for i in range(books):
        r = returns(book(p, draw()))
        gross = r["gross"].to_numpy()
        t = criteria(gross, r["open_time"].dt.strftime("%Y-%m"), seed=seed + i)
        cost = (r["fees"] + r["slippage"] + r["funding"]).mean()
        rows.append({"gross": gross.mean(), "costs": cost, "p_psr": 1 - t["psr"],
                     "p_bootstrap": t["bootstrap_p"],
                     "ratio": t["variance_ratio_28d"]})  # fmt: skip
    b = pl.DataFrame(rows)
    se = b["gross"].std() / math.sqrt(books)
    rejected = {k: float((b[k] < 0.05).mean()) for k in ("p_psr", "p_bootstrap")}
    return {
        "gross_mean": b["gross"].mean(), "gross_se": se,
        "costs_mean": b["costs"].mean(), "variance_ratio_28d": b["ratio"].mean(),
        "rejected": rejected,
        "passed": abs(b["gross"].mean()) <= 2 * se and max(rejected.values()) <= MAX_REJECTED,
    }  # fmt: skip


def random_books() -> None:
    """H6.b's validation: random books whose sides change as often as the strategy's."""
    cands, p, _ = load()
    target = flips(sides(cands))
    rho, rng = calibrate(cands, target, seed=20), np.random.default_rng(21)
    results = {"rho": rho, "flips": target} | validate(
        lambda: sides(ar_scores(cands, rho, rng), "score"), p, seed=2_100_000
    )
    config = {"books": BOOKS, "max_rejected": MAX_REJECTED, "start": START, "reps": 2000,
              "seeds": "calibration 20, scores 21, bootstrap = 2100000 + book index"}  # fmt: skip
    registry.log("validation", "H6.b.random_books", config, results)
    print(results)


def evaluate(
    weigh: Callable[[pl.DataFrame], pl.DataFrame],
    cands: pl.DataFrame,
    p: pl.DataFrame,
    daily: pl.DataFrame,
    trial: int,
) -> dict:
    """A strategy on the research period: the tests, the hard constraints, the stability checks and
    the descriptions. `weigh` turns candidates into target weights."""

    def mean_net(subset: pl.DataFrame) -> float:
        return float(returns(book(p, weigh(subset)))["net"].mean())

    targets = weigh(cands)
    rows = book(p, targets)
    r = returns(rows)
    net, months = r["net"].to_numpy(), r["open_time"].dt.strftime("%Y-%m")
    vol, mdd = float(net.std(ddof=1) * math.sqrt(365)), max_drawdown(net)
    changes = rows.filter(
        (pl.col("units").sign() != pl.col("prev").sign())
        | (pl.col("slip_exit").is_not_null() & (pl.col("units") != 0))
    ).height
    by_year = (
        r.group_by(year=pl.col("open_time").dt.year())
        .agg(net=pl.col("net").mean(), months=pl.col("open_time").dt.month().n_unique())
        .sort("year")
    )
    positive = by_year.filter(pl.col("months") == 12)["net"] > 0  # complete years only
    without = {s: mean_net(cands.filter(pl.col("symbol") != s))
               for s in cands["symbol"].unique().sort()}  # fmt: skip
    halves = {"1-15": mean_net(cands.filter(pl.col("rank") <= 15)),
              "16-30": mean_net(cands.filter(pl.col("rank") > 15))}  # fmt: skip
    t = criteria(net, months, trial=trial)
    worst = min(without, key=without.get)
    stability = {
        "years": by_year.to_dicts(), "years_positive": float(positive.mean()),
        "without_one_min": without[worst], "without_one_worst": worst,
        "without_one_negative": sorted(s for s, m in without.items() if m <= 0), "halves": halves,
    }  # fmt: skip
    confirmed = (
        t["dsr"] > 0.95
        and t["bootstrap_p"] < 0.05
        and changes >= 100
        and mdd <= 2 * vol
        and stability["years_positive"] >= 2 / 3
        and min(without.values()) > 0
        and min(halves.values()) > 0
    )
    results = {
        "days": len(net), "tests": t, "position_changes": changes, "max_drawdown": mdd,
        "volatility": vol, "stability": stability, "confirmed": confirmed,
    } | describe(rows, r, targets, daily)  # fmt: skip
    tradable = listed(cands, pl.read_parquet(costs.MAPPING))
    first = tradable["open_time"].min()
    t_rows = returns(book(p.filter(pl.col("open_time") >= first), weigh(tradable)))
    results["tradable_only"] = annual(t_rows) | {
        "from": first, "members": tradable.height / tradable["open_time"].n_unique(),
        "best_months": best_months(t_rows),
    }  # fmt: skip
    return results


def report(results: dict) -> None:
    with pl.Config(tbl_rows=-1, tbl_cols=-1):
        print(pl.DataFrame(results["stability"]["years"]))
    print({k: v for k, v in results.items() if k != "stability"}, results["stability"]["halves"])


def h6b() -> None:
    results = evaluate(sides, *load(), trial=1)
    config = {"start": START, "universe": "top 30", "rebalance": "7 days from the epoch",
              "reps": 2000, "seed": 0, "strategy_trial": 1}  # fmt: skip
    registry.log("trial", "H6.b", config, results)
    report(results)


def best_months(r: pl.DataFrame, n: int = 3) -> dict:
    """The net return's `n` best calendar months: their sum, and the total with and without."""
    m = r.group_by(month=pl.col("open_time").dt.strftime("%Y-%m")).agg(pl.col("net").sum())
    best, total = m.top_k(n, by="net").sort("net", descending=True), float(m["net"].sum())
    top = float(best["net"].sum())
    return {"months": best.to_dicts(), "sum": top, "total": total, "without": total - top}


def annual(r: pl.DataFrame) -> dict:
    """The book's components per year, the short leg's price return, and the net Sharpe ratio."""
    means = r.select(pl.col(COMPONENTS).mean() * 365).row(0, named=True)
    return means | {"short": means["gross"] - means["long"], "sharpe": sharpe(r["net"].to_numpy())}


def periods(r: pl.DataFrame) -> list[dict]:
    """Annual net return and Sharpe ratio by calendar year, in three equal parts of the period, and
    before and after HL_COSTS."""
    day, third = pl.col("open_time"), pl.int_range(pl.len()) * 3 // pl.len()
    labels = {
        "year": day.dt.year().cast(pl.String),
        "third": third.cast(pl.String),
        "costs": pl.when(day < HL_COSTS).then(pl.lit("proxy")).otherwise(pl.lit("measured")),
    }
    return [
        {"by": by, "part": part, "from": g["open_time"][0], "days": g.height,
         "net": float(g["net"].mean() * 365), "sharpe": sharpe(g["net"].to_numpy())}
        for by, label in labels.items()
        for (part,), g in r.sort("open_time").group_by(label.alias("part"), maintain_order=True)
    ]  # fmt: skip


def describe(
    rows: pl.DataFrame, r: pl.DataFrame, targets: pl.DataFrame, daily: pl.DataFrame
) -> dict:
    """What a weekly book reports without deciding anything: components, the Hyperliquid period,
    turnover, net notional, correlation with Bitcoin, other ratios, the largest contributions, the
    parts of the period and how much of the return the three best months make."""
    btc = daily.filter(pl.col("symbol") == "BTCUSDT").sort("open_time")
    btc = btc.select("open_time", btc=pl.col("close").pct_change())
    net = r["net"].to_numpy()
    by_symbol = rows.group_by("symbol").agg(pl.col("net").sum()).sort("net")
    return {
        "annual": annual(r),
        "annual_from_2023_05_20": annual(r.filter(pl.col("open_time") >= HL_COSTS)),
        "net_notional": targets.group_by("open_time").agg(pl.col("weight").sum())["weight"].mean(),
        "btc_correlation": r.join(btc, on="open_time").select(pl.corr("net", "btc")).item(),
        "sortino": sortino(net),
        "calmar": calmar(net),
        "best_months": best_months(r),
        "periods": periods(r),
        "largest": by_symbol.head(5).to_dicts() + by_symbol.tail(5).to_dicts(),
        "btc_eth": by_symbol.filter(pl.col("symbol").is_in(["BTCUSDT", "ETHUSDT"])).to_dicts(),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("run", choices=["random", "H6.b"])
    {"random": random_books, "H6.b": h6b}[ap.parse_args().run]()


if __name__ == "__main__":
    main()
