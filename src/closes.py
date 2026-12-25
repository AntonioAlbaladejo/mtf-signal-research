"""Buying stock indices that close near the low of their session: the rule, its costs and its power
(DATA §15, PROTOCOL §13).

    uv run python -m src.closes quality    # counts, costs, volatility and leverage
    uv run python -m src.closes power      # chance of meeting every criterion
    uv run python -m src.closes capital    # error of whole contracts by size of the account

None says what follows a low close: `power` removes the mean of each index and gives every date a
random sign before using a return, and the other two read no return except in the volatility.
"""

import sys
from datetime import date, timedelta
from functools import partial
from multiprocessing import get_context

import numpy as np
import polars as pl

from src import markets
from src.markets import COMMISSION_BP, FINANCING, HOURS, LUNCH, ROOT
from src.stats import N, bootstrap_test, expected_max, max_drawdown, psr_z

GROUPS = {"SPXUSD": "US", "NSXUSD": "US", "GRXEUR": "Europe", "UKXGBP": "Europe",
          "FRXEUR": "Europe", "JPXJPY": "Japan", "HKXHKD": "Hong Kong",
          "AUXAUD": "Australia"}  # fmt: skip
MARKETS = list(GROUPS)
THRESHOLD = 0.20
LEAD, FILL = 5, 4  # minutes before the close: last bar of the signal, first price of the trade
COVERAGE = 0.6  # of the minutes of the session up to the signal
NIGHTS, MIN_NIGHTS = 20, 15
SIZE, VOL, CAP = 0.4, 0.01, 1.5  # a group holds SIZE of the capital at a daily volatility of VOL
TRIAL, RECENT, YEARS = 10, 2016, range(2011, 2023)
MARGIN = 1.5  # on the spread only
# False steps end in 2018. Nominal day of expiry: months, weekday (Monday is 0) and its order
STEPS_END = 2018
QUARTERS, EVERY = (3, 6, 9, 12), tuple(range(1, 13))
EXPIRY = {"SPXUSD": (QUARTERS, 4, 3), "NSXUSD": (QUARTERS, 4, 3), "GRXEUR": (QUARTERS, 4, 3),
          "UKXGBP": (QUARTERS, 4, 3), "JPXJPY": (QUARTERS, 4, 2), "AUXAUD": (QUARTERS, 3, 3),
          "FRXEUR": (EVERY, 4, 3)}  # fmt: skip
# Smallest contract listed at each date, among those with a known date of listing: first day, value
# of a point, tick in points and fees of one side, in the currency of the index (DATA §15)
START = date(2010, 1, 1)
CONTRACTS = {
    "SPXUSD": [(START, 50, 0.25, 2.24), (date(2019, 5, 6), 5, 0.25, 0.62)],
    "NSXUSD": [(START, 20, 0.25, 2.24), (date(2019, 5, 6), 2, 0.25, 0.62)],
    "GRXEUR": [(START, 25, 0.5, 2.16), (date(2015, 10, 28), 5, 1.0, 0.75)],
    "UKXGBP": [(START, 10, 0.5, 1.70)],
    "FRXEUR": [(START, 10, 0.5, 1.20)],
    "JPXJPY": [(START, 100, 5.0, 51.0)],
    "HKXHKD": [(START, 10, 1.0, 17.0)],
    "AUXAUD": [(START, 25, 1.0, 6.40), (date(2015, 10, 12), 5, 1.0, 1.28)],
}
# Dollars per point of the smallest contract listed today, at the exchange rates of February 2023
TODAY = {"SPXUSD": 5, "NSXUSD": 2, "GRXEUR": 1.07, "UKXGBP": 1.20, "FRXEUR": 1.07,
         "JPXJPY": 10 / 134, "HKXHKD": 10 / 7.84, "AUXAUD": 5 * 0.69}  # fmt: skip


def sessions(m1: pl.LazyFrame, market: str) -> pl.DataFrame:
    """One row per session with a signal and a price to trade at: `low`, the position of the price
    in the range of the session LEAD minutes before the close, and `fill`, the first price quoted
    from FILL minutes before the close. Another session, such as a half day, makes no decision and
    trades nothing, so a position waits for the next one."""
    zone, start, end = HOURS[market]
    opening, close = (60 * h + m for h, m in (start, end))
    wall = pl.col("open_time").dt.convert_time_zone(zone)
    minute = wall.dt.hour().cast(pl.Int32) * 60 + wall.dt.minute()
    seen = pl.col("minute") < close - LEAD
    pause = LUNCH.get(market, (0, 0))
    expected = close - LEAD - opening - (pause[1] - pause[0])
    high, low = (pl.col("high").filter(seen).max(), pl.col("low").filter(seen).min())
    return (
        m1.with_columns(day=wall.dt.date(), minute=minute)
        .filter(pl.col("minute").is_between(opening, close, closed="left"))
        .sort("open_time")
        .group_by("symbol", "day")
        .agg(
            low=(pl.col("close").filter(seen).last() - low) / (high - low),
            bars=seen.sum(),
            last=pl.col("minute").filter(seen).max(),
            fill=pl.col("open").filter(pl.col("minute") >= close - FILL).first(),
        )
        .filter(
            pl.col("bars") >= COVERAGE * expected,
            pl.col("last") >= close - 2 * LEAD,
            pl.col("fill").is_not_null(),
            pl.col("low").is_finite(),
        )
        .drop("bars", "last")
        .sort("day")
        .collect()
    )


def expiries(market: str, days: list[date]) -> set[date]:
    """Sessions in which the contract expired: the nominal day, or the session before if closed."""
    out = set()
    for year, month in {(d.year, d.month) for d in days if d.year <= STEPS_END}:
        first = date(year, month, 1)
        if market == "HKXHKD":  # the last session but one of the month
            in_month = [d for d in days if (d.year, d.month) == (year, month)]
            out |= set(in_month[-2:-1])
        elif month in EXPIRY[market][0]:
            _, weekday, nth = EXPIRY[market]
            nominal = first + timedelta((weekday - first.weekday()) % 7 + 7 * (nth - 1))
            out |= set([d for d in days if d <= nominal][-1:])
    return out


def nights(rows: pl.DataFrame) -> pl.DataFrame:
    """Adds to the sessions of one market the return `r` until the next one, null in the nights
    around an expiry (`blocked`), and the volatility `vol` known at the signal: the last night in
    it ends at the previous session, because tonight's trade comes after the signal."""
    market, days = rows["symbol"][0], rows["day"].to_list()
    steps = expiries(market, days)
    following = [*days[1:], days[-1]]
    blocked = [a in steps or b in steps for a, b in zip(days, following, strict=True)]
    return (
        rows.with_columns(
            blocked=pl.Series(blocked, dtype=pl.Boolean),
            calendar=pl.Series([(b - a).days for a, b in zip(days, following, strict=True)]),
        )
        .with_columns(
            r=pl.when(~pl.col("blocked")).then(pl.col("fill").shift(-1) / pl.col("fill") - 1)
        )
        .with_columns(vol=pl.col("r").shift(2).rolling_std(NIGHTS, min_samples=MIN_NIGHTS))
    )


def positions(rows: pl.DataFrame) -> pl.DataFrame:
    """Adds `weight`, a fraction of the capital: one bet per group, shared by the indices of the
    group that give a signal on that date."""
    buy = (pl.col("low") < THRESHOLD) & ~pl.col("blocked") & (pl.col("vol") > 0)
    rows = rows.with_columns(
        buy=buy.fill_null(False), group=pl.col("symbol").replace_strict(GROUPS)
    )
    size = (
        SIZE
        * (VOL / pl.col("vol")).clip(upper_bound=CAP)
        / pl.col("buy").sum().over("group", "day")
    )
    return rows.with_columns(weight=pl.when("buy").then(size).otherwise(0.0)).sort("day", "symbol")


def quoted() -> pl.DataFrame:
    """Mean spread in the five minutes before the close, by market and years of the samples."""
    table = pl.read_parquet(ROOT / "closes.parquet").filter(pl.col("side") == "before")
    return (
        table.with_columns(era=era(pl.col("period").str.slice(0, 4).cast(pl.Int32)))
        .group_by(symbol="market", era="era")
        .agg(spread=pl.col("mean_bp").mean())
    )


def era(year: pl.Expr) -> pl.Expr:
    return (year >= 2015).cast(pl.Int32) + (year >= 2019).cast(pl.Int32)


def costed(rows: pl.DataFrame, quotes: pl.DataFrame) -> pl.DataFrame:
    """Adds the cost of one side, as a fraction of the notional, with futures and with contracts for
    difference, and the charge for holding the second ones until the next session."""
    contracts = pl.DataFrame(
        [(m, *c) for m, cs in CONTRACTS.items() for c in cs],
        schema=["symbol", "day", "point", "tick", "fee"], orient="row",
    ).with_columns(pl.col("point", "tick", "fee").cast(pl.Float64)).sort("day")  # fmt: skip
    rows = rows.with_columns(era=era(pl.col("day").dt.year())).join(
        quotes, on=["symbol", "era"], how="left"
    )
    if rows["spread"].null_count():
        raise ValueError("a session has no measured spread")
    half = MARGIN * pl.col("spread") / 2e4
    tick = MARGIN * pl.col("tick") / pl.col("fill") / 2
    return (
        rows.sort("day")
        .join_asof(contracts, on="day", by="symbol", check_sortedness=False)
        .with_columns(
            futures=pl.max_horizontal(half, tick)
            + pl.col("fee") / (pl.col("point") * pl.col("fill")),
            cfd=half + pl.col("symbol").replace_strict(COMMISSION_BP) / 1e4,
            holding=pl.col("symbol").replace_strict(FINANCING) * pl.col("calendar") / 365,
        )
        .sort("day", "symbol")
    )


def arrays(rows: pl.DataFrame) -> tuple[list, dict[str, np.ndarray]]:
    """Dates by markets. Costs fall on the change of position, on the date it is traded."""
    rows = rows.with_columns(
        traded=(
            pl.col("weight")
            - pl.col("weight").shift(1, fill_value=0).over("symbol", order_by="day")
        ).abs()
    )
    days = rows["day"].unique().sort()
    grid = pl.DataFrame({"day": days}).join(pl.DataFrame({"symbol": MARKETS}), how="cross")
    full = grid.join(rows, on=["day", "symbol"], how="left", maintain_order="left")

    def square(c: str) -> np.ndarray:
        return full[c].cast(pl.Float64).to_numpy().reshape(len(days), len(MARKETS))

    a = {c: np.nan_to_num(square(c)) for c in ("weight", "vol", "traded", "holding")}
    a["r"] = square("r").copy()
    a["futures"] = a["traded"] * np.nan_to_num(square("futures"))
    a["cfd"] = a["traded"] * np.nan_to_num(square("cfd")) + a["weight"] * a["holding"]
    # the last session of a market has no night, and its position is never opened
    a["weight"] = np.where(np.isfinite(a["r"]), a["weight"], 0.0)
    return days.to_list(), a


def results(a: dict[str, np.ndarray], r: np.ndarray, cost: np.ndarray) -> tuple:
    """Net return by date and market, and the same over holding: the mean of every night of the
    same index, which is what an entry on a random night earns."""
    held = a["weight"] * np.nan_to_num(r)
    return held - cost, held - cost - a["weight"] * np.nanmean(r, axis=0)


def criteria(net: np.ndarray, excess: np.ndarray, days: list, seed: int = 0) -> dict[str, bool]:
    x, over = net.sum(axis=1), excess.sum(axis=1)
    year = np.array([d.year for d in days])
    month = [12 * d.year + d.month for d in days]
    by_month = np.bincount(np.array(month) - month[0], x)
    needed = expected_max(TRIAL)
    return {
        "deflated": N.cdf(psr_z(x) - needed) > 0.95,
        "deflated_excess": N.cdf(psr_z(over) - needed) > 0.95,
        "bootstrap": bootstrap_test(x, month, seed=seed)["p"] < 0.05,
        "bootstrap_excess": bootstrap_test(over, month, seed=seed)["p"] < 0.05,
        "years": sum(x[year == y].sum() > 0 for y in YEARS) >= len(YEARS) * 2 / 3,
        "indices": min((x[:, None] - net).mean(axis=0)) > 0,
        "recent": x[year >= RECENT].mean() > 0,
        "best": np.sort(by_month)[:-3].sum() > 0,
        "drawdown": max_drawdown(x) <= x.std(ddof=1) * len(x) ** 0.5,
    }


def simulated(
    a: dict, edge: float, hold: float, rng: np.random.Generator, scaled=True
) -> np.ndarray:
    """The real nights without the mean of their index and with one random sign per date, plus
    `hold` on average every night and `edge` more than that after a signal. If `scaled`, the
    edge is proportional to the volatility known beforehand; `edge` is its mean over the trades."""
    noise = (a["r"] - np.nanmean(a["r"], axis=0)) * rng.choice([-1, 1], (len(a["r"]), 1))
    buy = a["weight"] > 0
    extra = np.where(buy, edge * (a["vol"] / a["vol"][buy].mean() if scaled else 1.0), 0.0)
    extra = np.where(np.isfinite(a["r"]), extra, np.nan)
    share = np.where(buy, 0.0, np.nansum(extra, 0) / (np.isfinite(a["r"]) & ~buy).sum(0))
    return noise + hold + extra - share


def research() -> pl.DataFrame:
    rows = [nights(sessions(markets.scan([m]), m)) for m in MARKETS]
    return costed(positions(pl.concat(rows)), quoted())


# Assumed before any figure (PROTOCOL §13), in basis points: what a random night earns, and the
# excess of a trade over it. MAIN decides.
HOLD, MAIN = 3.0, 10.0
# excess, kind of cost, factor on the costs, whether the edge follows the volatility
CASES = [(MAIN, "futures", 1.0, True), (17.0, "futures", 1.0, True), (13.0, "futures", 1.0, True),
         (7.0, "futures", 1.0, True), (0.0, "futures", 1.0, True), (0.0, "futures", 0.0, True),
         (MAIN, "futures", 1.0, False), (MAIN, "futures", 2.0, True), (MAIN, "futures", 0.0, True),
         (MAIN, "cfd", 1.0, True), (13.0, "cfd", 1.0, True), (17.0, "cfd", 1.0, True)]  # fmt: skip


def chance(days: list, a: dict, job: tuple[float, str, float, bool], reps: int = 3000) -> dict:
    edge, kind, factor, scaled = job
    rng, met, means = np.random.default_rng(0), [], []
    for i in range(reps):
        r = simulated(a, edge / 1e4, HOLD / 1e4, rng, scaled)
        net, excess = results(a, r, a[kind] * factor)
        met.append(criteria(net, excess, days, seed=i))
        x = net.sum(axis=1)
        means.append((x.mean() / x.std() * (len(x) / 12.0) ** 0.5, x.mean() * len(x) / 12.0))
    met = pl.DataFrame(met)
    sharpe, year = np.mean(means, axis=0)
    return (
        {"excess": edge, "cost": kind, "times": factor, "scaled": scaled}
        | {"all": met.select(pl.all_horizontal(pl.all()).mean()).item()}
        | {"sharpe": float(sharpe), "year_pct": 100 * float(year)}
        | {c: met[c].mean() for c in met.columns}
    )


def power() -> None:
    with get_context("spawn").Pool(4) as pool:
        table = pl.DataFrame(pool.map(partial(chance, *arrays(research())), CASES, chunksize=1))
    show(table)


def show(table: pl.DataFrame) -> None:
    with pl.Config(tbl_rows=-1, tbl_cols=-1, tbl_width_chars=220, float_precision=3):
        print(table)


def quality() -> None:
    rows = research()
    held = pl.col("weight") > 0
    entry = held & ~held.shift(1, fill_value=False).over("symbol", order_by="day")
    figures = [
        pl.len().alias("sessions"), pl.col("blocked").sum(), held.sum().alias("held"),
        entry.sum().alias("entries"), (pl.col("vol").median() * 1e4).alias("vol_bp"),
        (pl.col("weight").filter(held).mean()).alias("weight"),
        (2e4 * pl.col("futures").filter(held).mean()).alias("round_futures"),
        (2e4 * pl.col("cfd").filter(held).mean()).alias("round_cfd"),
        (1e4 * pl.col("holding").filter(held).mean()).alias("holding_cfd"),
    ]  # fmt: skip
    show(rows.group_by("symbol").agg(figures).sort("symbol"))
    show(rows.group_by("symbol", "era").agg(figures).sort("symbol", "era"))
    show(rows.group_by(year=pl.col("day").dt.year()).agg(figures).sort("year"))
    _, a = arrays(rows)
    book = a["weight"].sum(axis=1)
    paid = {k: 1e4 * a[k].sum() / a["weight"].sum() for k in ("futures", "cfd")}
    print("dates", len(book), "with a position", int((book > 0).sum()),
          "mean book", book.mean().round(3), "max", book.max().round(2),
          "cost per night held, bp", {k: round(float(v), 2) for k, v in paid.items()})  # fmt: skip


def capital() -> None:
    """Whole contracts of today at the last prices and with the positions held since 2019."""
    rows = research()
    last = rows.group_by("symbol").agg(pl.col("fill").last())
    value = {s: p * TODAY[s] for s, p in last.iter_rows()}
    print({k: round(v) for k, v in value.items()})
    days, a = arrays(rows)
    keep = np.array([d.year >= 2019 for d in days])
    w, price = a["weight"][keep], np.array([value[m] for m in MARKETS])
    r = a["r"] - np.nanmean(a["r"], axis=0)
    r = np.nan_to_num(r[keep]) * np.random.default_rng(0).choice([-1, 1], (keep.sum(), 1))
    for size in (10_000, 25_000, 50_000, 100_000, 250_000, 500_000, 1_000_000):
        whole = np.round(w * size / price) * price / size
        error = ((whole - w) * r).sum(1).std() / (w * r).sum(1).std()
        lost = 1 - (whole[w > 0] > 0).mean()
        print(f"{size:>9,} USD: error {error:.0%} of the volatility, {lost:.0%} positions lost")


def main() -> None:
    commands = {"quality": quality, "power": power, "capital": capital}
    if len(sys.argv) == 2 and sys.argv[1] in commands:
        commands[sys.argv[1]]()
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
