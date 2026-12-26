"""Japanese payment days in USDJPY: calendar, sealed reader, costs and power of the map (DATA §17).

    uv run python -m src.paydays download    # official Japanese holidays, a dated copy
    uv run python -m src.paydays spreads     # USDJPY spreads at the four hours, 32 sampled months
    uv run python -m src.paydays quality     # days of each kind and missing prices, no returns
    uv run python -m src.paydays costs       # cost per payment day, and by size of the order
    uv run python -m src.paydays power       # chance that the map finds the effect

Importers buy dollars on days 5, 10, 15, 20, 25 and 30 at the rate their bank fixes at 9:55 in
Tokyo. The dollar would rise before that minute and fall after it. No command here reads what the
price did on a payment day: load() leaves those cells empty until a test asks for them.
"""

import hashlib
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from itertools import pairwise

import numpy as np
import polars as pl

from src import indices, markets
from src.binance import get, write
from src.data import DATA
from src.markets import TOKYO
from src.registry import unseal

ROOT = DATA / "paydays"
FROZEN = ("2026-12-25", "acd048f2c828cbac2f76ba7cdf5e5b42c2bb71004d5e23c6379883e770779b2e")
SOURCES = {"holidays": "https://www8.cao.go.jp/chosei/shukujitsu/syukujitsu.csv"}

NOMINAL = (5, 10, 15, 20, 25, 30)
# Tokyo clock. The market is closed at 3:00 on a Monday, so that day starts at 8:00
START, MONDAY, FIX, END = (3, 0), (8, 0), (9, 55), (12, 0)
HOURS = {"start": START, "monday": MONDAY, "fix": FIX, "end": END}
MAX_WAIT = 5  # minutes after each hour in which the first price must appear

# First and last day of each stretch: one to measure, one to test the strategy, one sealed
STRETCHES = {
    "map": (date(2003, 1, 1), date(2014, 12, 31)),
    "strategy": (date(2015, 1, 1), date(2023, 2, 17)),
    "holdout": (markets.HOLDOUT_START.date() + timedelta(1), date(2026, 5, 30)),
}
SAMPLE = [f"{y}/{m}" for y in range(2015, 2023) for m in (1, 4, 7, 10)]

# Fixed before any figure of this module was computed. The published effect is deduced from the
# profit factors of a study of 2018-2020 (arXiv 2301.13204), half before the fixing, half after.
PUBLISHED_BP = 7.4
ASSUMED = 2 / 3  # share of it that decides
Z = 2.5  # of the map, two-sided
MIN_POWER = 0.80
MIN_YEARS = 2 / 3  # with the expected sign: published, but it does not decide here
TICKET_USD = 2.0  # minimum commission of an order
RETAIL_MARKUP = 0.010  # added to markets.FINANCING for retail clients under MiFID
MARGIN = 1 / 30  # of the notional, major currency pairs, retail clients in the EU


def parse(name: str, raw: bytes) -> pl.DataFrame:
    """The official list -> one row a holiday. Its header and names are in Japanese (cp932)."""
    rows = [line.split(",") for line in raw.decode("cp932").splitlines()[1:] if line.strip(",")]
    return pl.DataFrame(
        {"date": [date(*map(int, day.split("/"))) for day, _ in rows]}, schema={"date": pl.Date}
    )


def download() -> None:
    out = ROOT / datetime.now(UTC).date().isoformat()
    if out.exists():
        raise FileExistsError(f"{out} exists, and snapshots are never overwritten")
    indices.store(out, SOURCES, {n: get(url) for n, url in SOURCES.items()}, parse)
    print(out, "manifest", hashlib.sha256((out / "manifest.json").read_bytes()).hexdigest())


def holidays() -> set[date]:
    raws = indices.verified(ROOT / FROZEN[0], FROZEN[1])
    return set(parse("holidays", raws["holidays"])["date"])


def business(day: date, closed: set[date]) -> bool:
    """Whether Japanese banks open: not at weekends, on holidays or from 31 December to 3 January"""
    new_year = (day.month, day.day) in {(12, 31), (1, 1), (1, 2), (1, 3)}
    return day.weekday() < 5 and day not in closed and not new_year


def calendar(start: date, end: date, closed: set[date]) -> pl.DataFrame:
    """Every business day from start to end, and its kind: "pay", "month_end" or "other".

    A payment day that falls on a closed day moves to the business day before. February has no day
    30 and uses its last day. Day 31 is not a payment day of the study, but companies also settle at
    the end of the month: when the last business day is not a payment day it is "month_end", which
    belongs neither to the payment days nor to the days they are compared with.
    """
    if end.year > max(closed).year:
        raise ValueError(f"the list of holidays ends in {max(closed).year}")
    pay, last = set(), set()
    # one month more: the payment of 5 January can move to December
    firsts = pl.date_range(start.replace(day=1), end + timedelta(62), "1mo", eager=True)
    for first, following in pairwise(firsts):
        final = following - timedelta(1)
        nominal = {first.replace(day=min(n, final.day)) for n in NOMINAL}
        for day in nominal | {final}:
            moved = day
            while not business(moved, closed):
                moved -= timedelta(1)
            (pay if day in nominal else last).add(moved)
    days = [d for d in pl.date_range(start, end, eager=True) if business(d, closed)]
    kind = ["pay" if d in pay else "month_end" if d in last else "other" for d in days]
    return pl.DataFrame({"day": days, "kind": kind}, schema={"day": pl.Date, "kind": pl.String})


def prices(m1: pl.LazyFrame, delay: int = 0) -> pl.DataFrame:
    """Per Tokyo day, the first price quoted from each hour on, up to MAX_WAIT minutes later.

    With a delay, every hour comes that many minutes later.

    The hours are known in advance, so the open of the minute that starts at the hour is tradable.
    """
    local = pl.col("open_time").dt.convert_time_zone(TOKYO)
    past = {n: local.dt.hour().cast(pl.Int32) * 60 + local.dt.minute() - h * 60 - m - delay
            for n, (h, m) in HOURS.items()}  # fmt: skip
    near = {n: p.is_between(0, MAX_WAIT - 1) for n, p in past.items()}
    return (
        m1.filter(pl.any_horizontal(near.values()))
        .group_by(day=local.dt.date())
        .agg(pl.col("open").filter(w).sort_by(pl.col("open_time").filter(w)).first().alias(n)
             for n, w in near.items())
        .sort("day")
        .collect()
    )  # fmt: skip


def legs(quotes: pl.DataFrame, days: pl.DataFrame) -> pl.DataFrame:
    """Per business day, the rise to the fixing and the rise after it, in basis points, no costs.

    Null when a price is missing. Bars are bid prices: the change of the spread between two hours,
    about 0.1 bp, stays in both kinds of day.
    """
    start = pl.when(pl.col("day").dt.weekday() == 1).then("monday").otherwise("start")
    return days.join(quotes, on="day", how="left", maintain_order="left").select(
        "day",
        "kind",
        before=(pl.col("fix") / start).log() * 1e4,
        after=(pl.col("end") / pl.col("fix")).log() * 1e4,
    )


def load(stretch: str, unseal_for: str | None = None) -> pl.DataFrame:
    """Business days of a stretch with `before` and `after`: the only read for research.

    Those of the payment days are null unless `unseal_for` names the hypothesis that tests them.
    The map only has to be named. The other two open once for each family and are logged; the
    hold-out is served to nobody without a name, not even its other days.
    """
    start, end = STRETCHES[stretch]
    if stretch == "holdout" and unseal_for is None:
        raise PermissionError("the hold-out needs the hypothesis that opens it")
    if stretch == "strategy" and unseal_for is not None:
        unseal(unseal_for, "payment days of 2015-2023", sample="paydays")
    m1 = markets.scan(["USDJPY"], unseal_for if stretch == "holdout" else None)
    out = legs(prices(m1), calendar(start, end, holidays()))
    if unseal_for is None:
        shown = pl.col("kind") != "pay"
        out = out.with_columns(pl.when(shown).then(c).alias(c) for c in ("before", "after"))
    return out


def spreads() -> None:
    """Four months a year of the strategy's stretch. The ticks are measured and not stored."""
    hours = {n: (TOKYO, clock) for n, clock in HOURS.items()}

    def one(period: str) -> pl.DataFrame:
        return markets.spread_days(markets.tick_file("USDJPY", period), hours)

    with ThreadPoolExecutor(2) as pool:
        write(ROOT / "spreads.parquet", pl.concat(pool.map(one, SAMPLE)))


def nights(day: pl.Expr) -> pl.Expr:
    """Nights of financing between the entry and the fixing.

    The day of the currency market ends at 17:00 in New York, between 6:00 and 7:00 in Tokyo. A
    position opened at 3:00 crosses it, and the one of a Monday does not. That of Thursday in Tokyo
    is Wednesday in New York, which charges the weekend too.
    """
    weekday = day.dt.weekday()
    return pl.when(weekday == 1).then(0).when(weekday == 4).then(3).otherwise(1)


def day_costs(gaps: pl.DataFrame, days: pl.DataFrame) -> pl.DataFrame:
    """Per day sampled, what the strategy would pay, in basis points of the position.

    Buy one unit at the start, sell two at the fixing, buy one at the end: half a spread, a whole
    one, and half. The quotes are those of the five minutes after each hour. Interest earned or paid
    on the difference between dollar and yen rates is left out, only the broker's markup counts.
    """
    wide = gaps.filter(pl.col("side") == "after").pivot("fix", index="day", values="gap")
    start = pl.when(pl.col("day").dt.weekday() == 1).then("monday").otherwise("start")
    markup = (markets.FINANCING["USDJPY"] + RETAIL_MARKUP) / 360 * 1e4
    return (
        days.join(wide, on="day")
        .select(
            "day",
            "kind",
            spread=(start + pl.col("end")) / 2 + pl.col("fix"),
            commission=pl.lit(4 * markets.COMMISSION_BP["USDJPY"]),
            financing=nights(pl.col("day")) * markup,
        )
        .drop_nulls()
        .with_columns(total=pl.sum_horizontal("spread", "commission", "financing"))
        .sort("day")
    )


def tickets(notional: float) -> float:
    """Commission of the three orders of a day, in basis points of the position, with the minimum"""
    rate = markets.COMMISSION_BP["USDJPY"] / 1e4
    return sum(max(TICKET_USD, k * notional * rate) for k in (1, 2, 1)) / notional * 1e4


def costs() -> dict:
    gaps = pl.read_parquet(ROOT / "spreads.parquet")
    days = calendar(*STRETCHES["strategy"], holidays())
    paid = day_costs(gaps, days)
    year = pl.col("day").dt.year().alias("year")
    parts = ("spread", "commission", "financing", "total")
    table = paid.group_by("kind", year).agg(pl.len(), *(pl.col(c).mean().round(2) for c in parts))
    by_hour = (
        gaps.join(days, on="day")
        .filter(((pl.col("fix") == "monday") == (pl.col("day").dt.weekday() == 1))
                | pl.col("fix").is_in(["fix", "end"]))
        .group_by("fix", "side", "kind")
        .agg(pl.len(), mean=pl.col("gap").mean().round(2), median=pl.col("gap").median().round(2),
             p95=pl.col("gap").quantile(0.95).round(2), swapped=pl.col("swapped").max())
        .sort("fix", "side", "kind")
    )  # fmt: skip
    mean = paid.group_by("kind").agg(pl.len(), *(pl.col(c).mean().round(2) for c in parts))
    # financing depends on the weekday, so it uses every payment day and not only those sampled
    pay = days.filter(pl.col("kind") == "pay")
    markup = (markets.FINANCING["USDJPY"] + RETAIL_MARKUP) / 360 * 1e4
    financing = pay.select(nights(pl.col("day")).mean() * markup).item()
    spread = paid.filter(pl.col("kind") == "pay")["spread"].mean()
    other = load("strategy").filter(pl.col("kind") == "other").drop_nulls()
    noise = float(((other["before"] - other["after"]) ** 2).mean() ** 0.5)
    span = STRETCHES["strategy"]
    yearly = pay.height / ((span[1] - span[0]).days / 365.25)
    sizes = []
    for notional in (10_000, 25_000, 50_000, 100_000, 250_000):
        cost = spread + financing + tickets(notional)
        net = ASSUMED * PUBLISHED_BP - cost
        sizes.append({
            "position_usd": notional, "margin_usd": round(notional * MARGIN),
            "commission_bp": round(tickets(notional), 2), "cost_bp": round(cost, 2),
            "net_usd_year": round(net * yearly * notional / 1e4),
            "noise_usd_year": round(noise * yearly**0.5 * notional / 1e4),
            "noise_usd_day": round(noise * notional / 1e4),
        })  # fmt: skip
    with pl.Config(tbl_rows=-1, tbl_cols=-1, tbl_width_chars=140):
        print(by_hour, mean, table.sort("kind", "year"), pl.DataFrame(sizes), sep="\n")
    total = spread + financing + 4 * markets.COMMISSION_BP["USDJPY"]
    out = {"cost_bp": round(total, 2), "financing_bp": round(financing, 2),
           "assumed_effect_bp": round(ASSUMED * PUBLISHED_BP, 2),
           "payment_days_a_year": round(yearly, 1), "noise_bp": round(noise, 1),
           "passes": total < ASSUMED * PUBLISHED_BP}  # fmt: skip
    print(out)
    return out


def quality() -> None:
    """Days of each kind and missing prices by year. Of the hold-out, the calendar only."""
    tables = []
    for stretch in STRETCHES:
        days = calendar(*STRETCHES[stretch], holidays())
        if stretch != "holdout":
            quotes = prices(markets.scan(["USDJPY"]))
            served = legs(quotes, days).drop_nulls().select("day", priced=pl.lit(True))
            days = days.join(served, on="day", how="left")
        else:
            days = days.with_columns(priced=pl.lit(None, pl.Boolean))
        monday = pl.col("day").dt.weekday() == 1
        friday = pl.col("day").dt.weekday() == 5
        pay = pl.col("kind") == "pay"
        tables.append(
            days.group_by(pl.lit(stretch).alias("stretch"), year=pl.col("day").dt.year()).agg(
                pay=pay.sum(),
                pay_monday=(pay & monday).sum(),
                pay_friday=(pay & friday).sum(),
                month_end=(pl.col("kind") == "month_end").sum(),
                other=(pl.col("kind") == "other").sum(),
                pay_priced=(pay & pl.col("priced")).sum(),
                other_priced=((pl.col("kind") == "other") & pl.col("priced")).sum(),
            )
        )
    with pl.Config(tbl_rows=-1, tbl_cols=-1, tbl_width_chars=140):
        print(pl.concat(tables).sort("year", "stretch"))


def chance(
    served: pl.DataFrame,
    columns: tuple[str, ...] = ("before", "after"),
    share: float = ASSUMED,
    monday: float = 1.0,
    noise: float = 1.0,
    n: int = 2000,
    seed: int = 0,
) -> dict:
    """Chance that payment days differ from the others of their year, with a planted effect.

    `served` is load("map"), without the payment days. Each history gives every other day a random
    sign, and draws the noise of each payment day from the others of its year and weekday. Both
    halves keep one sign, so that their dependence stays. Half of the published effect is before
    the fixing, and `monday` is the part of that half left on Mondays, which start at 8:00. The
    years are joined by their number of payment days.
    """
    rng = np.random.default_rng(seed)
    side = {"before": 1, "after": -1}
    days = served.with_columns(
        year=pl.col("day").dt.year(),
        weekday=pl.col("day").dt.weekday(),
        x=sum(side[c] * pl.col(c) for c in columns),
    )
    others = days.filter(pl.col("kind") == "other").drop_nulls("x")
    pay = days.filter(pl.col("kind") == "pay")
    gaps, weighted, variance = [], 0.0, 0.0
    for (year,), p in pay.group_by("year", maintain_order=True):
        o = others.filter(pl.col("year") == year)
        control = o["x"].to_numpy() * rng.choice([-1, 1], (n, o.height))
        drawn = []
        for (weekday,), w in p.group_by("weekday", maintain_order=True):
            pool = o.filter(pl.col("weekday") == weekday)["x"].to_numpy()
            size = (n, w.height)
            half = share * PUBLISHED_BP / 2
            effect = sum(half * (monday if weekday == 1 and c == "before" else 1) for c in columns)
            drawn.append(noise * rng.choice(pool, size) * rng.choice([-1, 1], size) + effect)
        event = np.concatenate(drawn, axis=1)
        gap = event.mean(1) - control.mean(1)
        k = p.height
        gaps.append(gap)
        weighted += k * gap
        variance += k**2 * (event.var(1, ddof=1) / k + control.var(1, ddof=1) / o.height)
    z = weighted / np.sqrt(variance)
    stable = (np.array(gaps) > 0).mean(0) >= MIN_YEARS
    return {"found": float((np.abs(z) > Z).mean() if share == 0 else (z > Z).mean()),
            "found_and_stable": float(((z > Z) & stable).mean())}  # fmt: skip


def power() -> dict:
    served = load("map")
    if served.filter(pl.col("kind") == "pay")["before"].is_not_null().any():
        raise ValueError("the payment days must not be read here")
    rows = []
    for name, columns in (("both", ("before", "after")), ("before", ("before",)),
                          ("after", ("after",))):  # fmt: skip
        for share in (1, 2 / 3, 1 / 2, 1 / 3, 0):
            rows.append({"part": name, "share": round(share, 2), "case": "main"}
                        | chance(served, columns, share))  # fmt: skip
    late = served.filter(pl.col("day").dt.year() != 2008)
    for case, options, days in (("noise 10 % larger", {"noise": 1.1}, served),
                                ("nothing before the fixing on Mondays", {"monday": 0.0}, served),
                                ("without 2008", {}, late)):  # fmt: skip
        rows.append({"part": "both", "share": round(ASSUMED, 2), "case": case}
                    | chance(days, **options))  # fmt: skip
    with pl.Config(tbl_rows=-1, fmt_str_lengths=60, tbl_width_chars=120):
        print(pl.DataFrame(rows).with_columns(pl.col("found", "found_and_stable").round(3)))
    decides = chance(served)["found"]
    out = {"power": decides, "passes": decides >= MIN_POWER}
    print(out)
    return out


def main() -> None:
    commands = {"download": download, "spreads": spreads, "quality": quality, "costs": costs,
                "power": power}  # fmt: skip
    if len(sys.argv) == 2 and sys.argv[1] in commands:
        commands[sys.argv[1]]()
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
