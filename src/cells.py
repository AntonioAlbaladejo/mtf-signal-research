"""The cells of the map of effects (PROTOCOL §16): their data, assumed effect and power (DATA §19).

    uv run python -m src.cells power    # counts, errors and power of every cell, 20 s
    uv run python -m src.cells figures  # events a figure needs in each group; no data read

No mean return is computed. A return enters only through the size of its square, summed by date over
the markets that share it, or in the reaction of random levels (src.level_map). Where the dates of
the effect are known beforehand, the size is that of other dates.
"""

import math
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, date, datetime
from multiprocessing import get_context

import polars as pl

from src import closes, gaps, indices, level_map, markets, premia, price_action
from src.data import scan
from src.indicators import atr
from src.level_map import MAP_END
from src.markets import HOURS, NY
from src.stats import N

DAILY_END, STOCKS_END = date(1998, 1, 1), date(1975, 1, 1)
CRYPTO_END = datetime(2023, 1, 1, tzinfo=UTC)
LEVEL = {"prices": 0.05 / 40, "dates": 0.05 / 12}  # strictest level of each entry, two-sided
MIN_POWER = 0.80
R = 0.2  # assumed effect of setups, figures and plays, in R
GROUPS = {
    "currencies": markets.CURRENCIES,
    "indices": closes.MARKETS,
    "metals": ["XAUUSD", "XAGUSD"],
}
YEARS = {"currencies": 12, "indices": 4, "metals": 5, "crypto": 3}
# New York minutes: against the currency from the first to the second, for it until the third, or
# until the first of the next day. Published effect of both parts, bp a day.
CLOCK = {"EURUSD": (120, 480, 960, 7.3), "GBPUSD": (120, 480, 960, 6.5),
         "USDCHF": (120, 480, 960, 7.3), "XAUUSD": (120, 660, None, 8.9)}  # fmt: skip
ROUND_TRIP = {m: markets.round_trip(m) for ms in GROUPS.values() for m in ms}
HALF_HOUR = {"currencies": 0.87, "indices": 1.73, "metals": 1.42}  # published Sharpe ratios


def chance(effect: float, error: float, level: float) -> float:
    """Power of a two-sided normal test; the wrong side is ignored."""
    return N.cdf(effect / error - N.inv_cdf(1 - level / 2))


def row(entry: str, name: str, n: int, years: float, effect: float, error: float, unit: str):
    """One cell: its power and the years of the same data that would give MIN_POWER."""
    need = (N.inv_cdf(1 - LEVEL[entry] / 2) + N.inv_cdf(MIN_POWER)) * error / effect
    return {"entry": entry, "cell": name, "events": n, "years": round(years, 1), "unit": unit,
            "assumed": effect, "error": error, "smallest": need * effect,
            "power": chance(effect, error, LEVEL[entry]),
            "years_needed": years * need**2}  # fmt: skip


def error(values, dates) -> float:
    """Standard error of the mean if each date had a random sign, common to all its events."""
    g = pl.DataFrame({"v": values, "d": dates}).group_by("d").agg(pl.col("v").sum())
    return math.sqrt((g["v"] ** 2).sum()) / len(values)


def by_sharpe(entry: str, name: str, sharpe: float, years: float) -> dict:
    """A position always held: only its Sharpe ratio and the years matter."""
    return row(entry, name, round(12 * years), years, sharpe, 1 / math.sqrt(years), "Sharpe ratio")


def monthly(df: pl.DataFrame) -> pl.DataFrame:
    """12-month trend of one daily series of excess returns: `side`, known at the last session of
    a month, and `r`, what the market earns from the next session's close until a session after the
    end of the next month, in units of the volatility of the last 63 sessions."""
    e = pl.col("excess")
    df = df.sort("date").with_columns(
        side=(1 + e).log().rolling_sum(252).sign(),
        vol=e.rolling_std(63) * math.sqrt(21),
        level=(1 + e).log().cum_sum(),
        month=pl.col("date").dt.truncate("1mo"),
    )
    df = df.with_columns(traded=pl.col("level").shift(-1))
    last = df.group_by("month", maintain_order=True).last().sort("month")
    return last.select(
        "month", "side", r=(pl.col("traded").shift(-1) - pl.col("traded")) / pl.col("vol")
    ).drop_nulls()


def trend() -> list[dict]:
    data = {k: d.filter(pl.col("date") < DAILY_END) for k, d in premia.load().items()}
    parts = [
        monthly(d).with_columns(k=pl.lit(premia.CLASS[m])) for m, d in data.items() if d.height
    ]
    us = indices.research().filter(pl.col("date") < STOCKS_END).select("date", excess="mkt_rf")
    rows, x = [], pl.concat(parts)
    cells = [("all", x), *((k, x.filter(pl.col("k") == k)) for k in x["k"].unique().sort())]
    for name, d in [*cells, ("US stocks since 1926", monthly(us.drop_nulls()))]:
        years = d["month"].n_unique() / 12
        se = error(d["side"] * d["r"], d["month"])
        rows.append(row("prices", f"trend, {name}", len(d), years, 0.4 * 2 / 3 / 12**0.5, se, "σ"))
    return rows


def windows(df: pl.DataFrame, first: int, size: int) -> pl.DataFrame:
    """Return of `size` sessions from the `first` of each month on, over its known volatility."""
    e = pl.col("excess")
    return (
        df.sort("date")
        .with_columns(vol=e.rolling_std(63).shift(1), month=pl.col("date").dt.truncate("1mo"))
        .with_columns(k=pl.int_range(pl.len()).over("month"))
        .filter(pl.col("k").is_between(first, first + size - 1))
        .group_by("month")
        .agg(r=e.sum() / pl.col("vol").first() / size**0.5, vol=pl.col("vol").first() * size**0.5)
        .drop_nulls()
        .sort("month")
    )


def months() -> list[dict]:
    """Cells about months. Noise from the middle of the month, away from both effects."""
    us = indices.research().filter(pl.col("date") < STOCKS_END).drop_nulls()
    d = windows(us.select("date", excess="mkt_rf"), 8, 4)
    se = error(d["r"], d["month"]) * math.sqrt(1 + 4 / 17)  # the other days have an error too
    out = [row("dates", "turn", len(d), len(d) / 12, 27e-4 / d["vol"].mean(), se, "σ")]
    data = premia.load()
    parts = [windows(data[f"{c}10"].filter(pl.col("date") < DAILY_END), 8, 3) for c in premia.BONDS]
    d = pl.concat(parts)
    se = error(d["r"], d["month"])
    years = d["month"].n_unique() / 12
    out.append(row("dates", "month_end_bonds", len(d), years, 0.59 / 12**0.5, se, "σ"))
    # a season is six months: the year runs from November to October
    winter = (pl.col("date").dt.month() + 1) % 12 < 6
    y = (
        us.group_by(year=pl.col("date").dt.offset_by("2mo").dt.year())
        .agg(gap=pl.col("mkt_rf").filter(winter).sum() - pl.col("mkt_rf").filter(~winter).sum())
        .sort("year")[1:-1]
    )
    se = y["gap"].std() / len(y) ** 0.5
    return [*out, row("dates", "summer", len(y), len(y), 0.073, se, "return")]


def quotes(market: str, zone: str, at: dict[str, int], end: datetime = MAP_END) -> pl.DataFrame:
    """First price quoted in the five minutes from each minute of the local day, by date."""
    wall = pl.col("open_time").dt.convert_time_zone(zone)
    minute = wall.dt.hour().cast(pl.Int32) * 60 + wall.dt.minute()
    if market == "BTCUSDT":
        lf = scan("klines/1m", [market])
    else:
        lf = markets.scan([market])
    inside = {k: pl.col("minute").is_between(m, m + 4) for k, m in at.items()}
    return (
        lf.filter(pl.col("open_time") < end)
        .select("open_time", "open", minute=minute, day=wall.dt.date())
        .filter(pl.any_horizontal(inside.values()))
        .sort("open_time")
        .group_by("day")
        .agg(pl.col("open").cast(pl.Float64).filter(w).first().alias(k) for k, w in inside.items())
        .sort("day")
        .collect()
    )


def scaled(d: pl.DataFrame) -> pl.DataFrame:
    """Adds the volatility `vol` of the last 60 values of `r`, known before each, and `z`."""
    vol = pl.col("r").shift(1).rolling_std(60)
    return (
        d.drop_nulls("r")
        .with_columns(vol=vol)
        .with_columns(z=pl.col("r") / pl.col("vol"))
        .drop_nulls()
    )


def hours() -> list[dict]:
    parts = {}
    for m, (a, b, c, bp) in CLOCK.items():
        d = quotes(m, NY, {"a": a, "b": b} | ({"c": c} if c else {}))
        end = pl.col("c") if c else pl.col("a").shift(-1)
        side = -1 if m == "USDCHF" else 1
        r = side * (-(pl.col("b") / pl.col("a")).log() + (end / pl.col("b")).log())
        parts[m] = scaled(d.select("day", r=r)).with_columns(bp=pl.lit(bp * 2 / 3))
    fx = pl.concat([parts[m] for m in ("EURUSD", "GBPUSD", "USDCHF")])
    at = {"a": 21 * 60, "b": 23 * 60}
    btc = quotes("BTCUSDT", "UTC", at, CRYPTO_END).select(
        "day", r=(pl.col("b") / pl.col("a")).log()
    )
    btc = scaled(btc).with_columns(bp=pl.lit(6.0))
    out = []
    for name, d in [
        ("hours_currencies", fx),
        ("hours_gold", parts["XAUUSD"]),
        ("bitcoin_hours", btc),
    ]:
        effect = d["bp"].mean() / 1e4 / d["vol"].mean()
        years = (d["day"].max() - d["day"].min()).days / 365.25
        out.append(row("dates", name, len(d), years, effect, error(d["z"], d["day"]), "σ"))
    return out


def session(market: str) -> tuple[str, int, int]:
    """Zone, opening and close. Currencies: the pit hours of their futures."""
    zone, start, end = HOURS.get(market, (NY, (8, 20), (15, 0)))
    return zone, start[0] * 60 + start[1], end[0] * 60 + end[1]


def sessions(market: str, group: str) -> pl.DataFrame:
    """Prices of each session: `first`, five minutes `in`, `half` an hour before the close, `out`
    just before it, and the `out` of the session `before`, null across a false step."""
    zone, opening, close = session(market)
    at = {"first": opening, "in": opening + 5, "half": close - 30, "out": close - 5}
    q = quotes(market, zone, at).with_columns(symbol=pl.lit(market), group=pl.lit(group))
    false = pl.lit(False)
    if group == "indices":  # nights that cross an expiry are false steps
        step = q["day"].is_in(list(closes.expiries(market, q["day"].to_list())))
        false = step | step.shift(1, fill_value=False)
    return q.with_columns(before=pl.when(~false).then(pl.col("out").shift(1)))


def openings(market: str, q: pl.DataFrame) -> pl.DataFrame:
    """Every session of an index with a known night: the `side` against its opening gap, 0 if the
    gap is small, and the return `r` of a long and the cost, in ATR(14, 1d) of the day before."""
    _, _, d1 = markets.bars(markets.scan([market]).filter(pl.col("time") < MAP_END))
    known = d1.sort("time").select(
        day=pl.col("time").dt.convert_time_zone(session(market)[0]).dt.date().dt.offset_by("1d"),
        unit=atr(14) / pl.col("close"),
    )
    over = (pl.col("first") / pl.col("before")).log()
    return (
        q.join_asof(known, on="day")
        .select(
            "symbol",
            "day",
            "unit",
            side=pl.when(over.abs() > pl.col("unit") / 4).then(-over.sign()).otherwise(over * 0),
            r=(pl.col("out") / pl.col("in")).log() / pl.col("unit"),
            cost=markets.round_trip(market) / pl.col("unit"),
        )
        .drop_nulls()
    )


def days() -> list[dict]:
    """Cells that follow the session of each market: `half_hour`, `night` and `opening_gap`."""
    half, night, gap = [], [], []
    for group, names in GROUPS.items():
        for m in names:
            q = sessions(m, group)
            side = (pl.col("half") / pl.col("before")).log().sign()
            r = side * (pl.col("out") / pl.col("half")).log()
            half.append(scaled(q.select("symbol", "group", "day", r=r)))
            if group != "indices":
                continue
            over = (pl.col("first") / pl.col("before")).log()
            inside = (pl.col("out") / pl.col("first")).log()
            night.append(scaled(q.select("day", r=over - inside)))
            j = openings(m, q).filter(pl.col("side") != 0)
            gap.append(j.with_columns(pl.col("r") * pl.col("side"), pl.col("cost") * 2))
    out = []
    d = pl.concat(night)
    out.append(
        row("dates", "night", len(d), 4, 2e-4 / d["vol"].mean(), error(d["z"], d["day"]), "σ")
    )
    d = pl.concat(gap)
    out.append(
        row(
            "prices", "opening_gap", len(d), 4, d["cost"].mean(), error(d["r"], d["day"]), "ATR(1d)"
        )
    )
    # one value a day for each class, the mean of its markets, as published
    d = pl.concat(half).group_by("group", "day").agg(pl.col("z").mean()).sort("group", "day")
    size = d.group_by("group").agg(s=(pl.col("z") ** 2).mean().sqrt())
    d = d.join(size, on="group").with_columns(
        e=pl.col("group").replace_strict(HALF_HOUR) * 2 / 3 / math.sqrt(252) * pl.col("s")
    )
    out.append(row("dates", "half_hour", len(d), 12, d["e"].mean(), error(d["z"], d["day"]), "σ"))
    for (g,), x in d.group_by("group", maintain_order=True):
        out.append(
            row(
                "dates",
                f"half_hour, {g} alone",
                len(x),
                YEARS[g],
                x["e"][0],
                error(x["z"], x["day"]),
                "σ",
            )
        )
    return out


def low_close() -> dict:
    x = closes.research().filter(pl.col("day") < MAP_END.date(), "buy", pl.col("r").is_not_null())
    z = x["r"] / x["vol"]
    return row("prices", "low_close", len(x), 4, 10e-4 / x["vol"].mean(), error(z, x["day"]), "σ")


def weekend_gap() -> dict:
    x = gaps.panel(markets.scan(GROUPS["metals"]).filter(pl.col("time") < MAP_END)).drop_nulls()
    x = x.with_columns(
        gap=(pl.col("signal") / pl.col("ref")).log().abs(),
        r=(pl.col("exit") / pl.col("entry")).log(),
        day="sunday",
    )
    x = pl.concat(scaled(g) for _, g in x.group_by("symbol", maintain_order=True))
    x = x.filter(pl.col("gap") > gaps.THRESHOLD)
    effect = (x["gap"] / x["vol"]).mean() / 3
    return row("prices", "weekend_gap", len(x), 5, effect, error(x["z"], x["day"]), "σ")


def bars15(m1: pl.DataFrame) -> pl.DataFrame:
    """15m bars. Without volume in the source, every quoted minute counts as one."""
    return (
        m1.set_sorted("open_time")
        .group_by_dynamic("open_time", every="15m")
        .agg(pl.col("symbol").first(), pl.col("open").first(), pl.col("high").max(),
             pl.col("low").min(), pl.col("close").last(), volume=pl.len().cast(pl.Float64))
        .with_columns(time=pl.col("open_time").dt.offset_by("15m"))
    )  # fmt: skip


def setups(market: str) -> pl.DataFrame:
    """Signals of H14 to H16 in another market. Stops closer than eight round trips are skipped,
    as in crypto, where 0.8 % is eight times 0.1 %."""
    m1 = markets.scan([market]).filter(pl.col("time") < MAP_END)
    h1, h4, d1 = markets.bars(m1)
    m15 = bars15(m1.select("symbol", "open_time", *markets.BARS).collect())
    ctx = price_action.context(m15, h1, h4, d1)
    return price_action.signals(ctx, 8 * markets.round_trip(market))


def in_r(x: pl.DataFrame, group: str, setup: str) -> dict:
    """Trades of one group on the same side and day win or lose together. Spread of a fair trade:
    the square root of its reward, or 1.12 R for the two halves of `retest`. Twelve years for all
    the groups together."""
    fair = pl.lit(1.25) if setup == "retest" else pl.col("objective") / pl.col("stop")
    x = x.with_columns(sd=fair.sqrt(), bet=pl.struct("direction", pl.col("time").dt.date()))
    out = row(
        "prices",
        f"{setup}, {group}",
        len(x),
        YEARS.get(group, 12),
        R,
        error(x["sd"], x["bet"]),
        "R",
    )
    return out | {"bets": x["bet"].n_unique(), "cost": x["cost"].median()}


def reactions(market: str) -> pl.DataFrame:
    return level_map.random_map(market, 0).filter(pl.col("type").is_in(["swing", "channel"]))


def power() -> None:
    names = [m for g in ("indices", "metals") for m in GROUPS[g]]
    group = {m: g for g, ms in GROUPS.items() for m in ms}
    with ProcessPoolExecutor(4, mp_context=get_context("spawn")) as pool:
        levels = pool.map(reactions, names)
        found = pl.concat(pool.map(setups, group))
        random = pl.concat(levels).with_columns(group=pl.col("symbol").replace_strict(group))
    rows = trend()
    for (g, kind), x in random.group_by("group", "type", maintain_order=True):
        x = x.filter(pl.col("d4").is_finite())
        se = x.group_by("map").agg(pl.col("d4").mean())["d4"].std()
        n = round(len(x) / x["map"].n_unique())
        rows.append(
            row("prices", f"level {kind}, {g}", n, YEARS[g], 2 * x["cost"].mean(), se, "ATR(1h)")
        )
    found = found.with_columns(
        group=pl.col("symbol").replace_strict(group),
        cost=pl.col("symbol").replace_strict(ROUND_TRIP) / pl.col("stop"),
    )
    for (setup, g), x in found.group_by("setup", "group", maintain_order=True):
        rows.append(in_r(x, g, setup))
    rows += [weekend_gap(), low_close(), *days(), *months(), *hours()]
    both = 2 / 3 * math.hypot(0.68, 0.52)  # the two carries, taken as independent
    rows += [by_sharpe("dates", "carry", both, 24.8), by_sharpe("dates", "positions", 0.4, 12)]
    table = pl.DataFrame(rows, infer_schema_length=None).sort("entry", "cell")
    with pl.Config(
        tbl_rows=-1, tbl_cols=-1, tbl_width_chars=220, fmt_str_lengths=50, float_precision=3
    ):
        print(table)


def needed(reward: float, places: int = 40) -> int:
    """Independent bets in which 0.2 R is found with MIN_POWER, at the strictest of `places`."""
    z = N.inv_cdf(1 - 0.05 / places / 2) + N.inv_cdf(MIN_POWER)
    return math.ceil(reward * (z / R) ** 2)


def main() -> None:
    if sys.argv[1:] == ["power"]:
        power()
    elif sys.argv[1:] == ["figures"]:
        for reward in (0.5, 1.0, 1.5, 2.0, 3.0):
            n = needed(reward)
            print(reward, n, {g: round(n / y) for g, y in YEARS.items()}, "a year")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
