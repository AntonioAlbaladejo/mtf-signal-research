"""Currencies, equity indices, metals and oil from HistData: 1-minute bid bars, with their own
sealed hold-out and costs (DATA §8).

    uv run python -m src.markets download    # one zip a year (a month in 2026), as published
    uv run python -m src.markets build       # UTC bars indexed by close
    uv run python -m src.markets quality     # structure, identity, official prices; no returns
    uv run python -m src.markets spreads     # quoted spreads in two sampled months of ticks
    uv run python -m src.markets fixes       # spreads at the hours of the currency fixings
    uv run python -m src.markets closes      # spreads of the indices around their closing hour

Output under data/markets/: raw/<MARKET>/<period>.zip with one line per file in sources.jsonl, and
klines/1m/<MARKET>/<year>.parquet. Raw files are never replaced, and none may be redistributed.
"""

import hashlib
import io
import json
import re
import sys
import threading
import time
import urllib.parse
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import polars as pl

from src.binance import get, write
from src.data import DATA
from src.registry import unseal

ROOT = DATA / "markets"
SITE = "https://www.histdata.com"
PAGE = SITE + "/download-free-forex-historical-data/?/ascii/{}/{}/{}"
M1, TICKS = "1-minute-bar-quotes", "tick-data-quotes"

# Sealed on 2026-12-25, before any return was read, on the same dates for every market because they
# move together. From 20 February to 28 July 2023 the source lost a quarter of the minutes, whole
# hours at a time: those months are served to nobody and separate research from the hold-out, which
# runs to the end of May 2026.
RESEARCH_END = datetime(2023, 2, 18, tzinfo=UTC)
HOLDOUT_START = datetime(2023, 8, 1, tzinfo=UTC)

# First year used of each market: the source starts in November 2010 for indices and oil. Currencies
# go back to 2001, but 2001 and 2002 miss whole weeks and one bar in four.
CURRENCIES = ["EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD", "USDCHF", "NZDUSD"]
FIRST = dict.fromkeys(CURRENCIES, 2003) | {"NZDUSD": 2006, "XAUUSD": 2010, "XAGUSD": 2010}
FIRST |= dict.fromkeys(["SPXUSD", "NSXUSD", "GRXEUR", "UKXGBP", "JPXJPY", "WTIUSD", "BCOUSD"], 2011)
FIRST |= dict.fromkeys(["FRXEUR", "ETXEUR", "HKXHKD", "AUXAUD"], 2011)
# Checked and rejected (DATA §8): oil jumps from one expiry to the next without saying when, and the
# file of the Euro Stoxx 50 holds the Ibex 35 from 17 December 2018 and ends on 1 February 2019
REJECTED = {"WTIUSD", "BCOUSD", "ETXEUR"}
RESEARCH = [m for m in FIRST if m not in REJECTED]
# Minutes in which a series holds another market, from the first to before the second: the source
# publishes the Euro Stoxx 50 as the DAX. The limits fall in the weekends in which it changed.
WITHHELD = {"GRXEUR": (datetime(2020, 6, 13, tzinfo=UTC), datetime(2023, 12, 2, tzinfo=UTC))}
# The files after 28 June 2026 repeat minutes with different prices, so the data ends in May
PERIODS = [str(y) for y in range(2003, 2026)] + [f"2026/{m}" for m in range(1, 6)]
MAX_BYTES = 2_000_000_000  # a year of minutes takes about 25 MB, a busy month of ticks 200 MB
BARS = ["open", "high", "low", "close"]

YEARS = (2013, 2023)  # of the spread samples
# The last year of the DAX in October, and the last one before the hold-out of later additions
LATE = {"GRXEUR": 2019, "ETXEUR": 2018, "FRXEUR": 2022, "HKXHKD": 2022, "AUXAUD": 2022}

NY, TOKYO = "America/New_York", "Asia/Tokyo"
# Hours at which each market must have prices, in its own time zone: those of its exchange, and
# from the London opening to the New York close for the currencies
HOURS = {
    "SPXUSD": (NY, (9, 30), (16, 0)), "NSXUSD": (NY, (9, 30), (16, 0)),
    "GRXEUR": ("Europe/Berlin", (9, 0), (17, 30)), "UKXGBP": ("Europe/London", (8, 0), (16, 30)),
    "JPXJPY": (TOKYO, (9, 0), (15, 0)), "XAUUSD": (NY, (8, 20), (13, 30)),
    "XAGUSD": (NY, (8, 20), (13, 30)), "WTIUSD": (NY, (9, 0), (14, 30)),
    "BCOUSD": (NY, (9, 0), (14, 30)), "FRXEUR": ("Europe/Paris", (9, 0), (17, 30)),
    "ETXEUR": ("Europe/Paris", (9, 0), (17, 30)), "AUXAUD": ("Australia/Sydney", (10, 0), (16, 0)),
    "HKXHKD": ("Asia/Hong_Kong", (9, 30), (16, 0)),
}  # fmt: skip
# Minutes of the day without prices. Hong Kong reopened at 14:30 until 4 March 2011, at 13:30 until
# 2 March 2012 and at 13:00 since; the longest break of the last two is left out in every year.
LUNCH = {"HKXHKD": (12 * 60, 13 * 60 + 30)}
# Limits no true price of each market has crossed since its first year, set from public knowledge of
# their history and wide on purpose: they tell one market from another, not a good price from a bad
LEVELS = {
    "EURUSD": (0.9, 1.7), "GBPUSD": (1.0, 2.2), "USDJPY": (70, 180), "AUDUSD": (0.5, 1.2),
    "USDCAD": (0.85, 1.6), "USDCHF": (0.65, 1.45), "NZDUSD": (0.45, 0.95),
    "XAUUSD": (1000, 7000), "XAGUSD": (10, 150), "SPXUSD": (1000, 9000), "NSXUSD": (1900, 35000),
    "GRXEUR": (4900, 30000), "UKXGBP": (4700, 12000), "JPXJPY": (7500, 75000),
    "WTIUSD": (5, 135), "BCOUSD": (15, 145), "FRXEUR": (2600, 10000), "ETXEUR": (1900, 7000),
    "HKXHKD": (14000, 36000), "AUXAUD": (3700, 11000),
}  # fmt: skip
JUMP = 0.15  # a daily change to explain one by one; a change of market can be smaller
# official daily series: the Federal Reserve's, or the EIA's for oil, with the local time of each
OFFICIAL = {
    "EURUSD": ("DEXUSEU", NY, (12, 0)), "GBPUSD": ("DEXUSUK", NY, (12, 0)),
    "USDJPY": ("DEXJPUS", NY, (12, 0)), "AUDUSD": ("DEXUSAL", NY, (12, 0)),
    "USDCAD": ("DEXCAUS", NY, (12, 0)), "USDCHF": ("DEXSZUS", NY, (12, 0)),
    "NZDUSD": ("DEXUSNZ", NY, (12, 0)), "WTIUSD": ("RWTC", NY, (14, 30)),
    "BCOUSD": ("RBRTE", NY, (14, 30)),
}  # fmt: skip


def raw_path(market: str, period: str) -> Path:
    return ROOT / "raw" / market / f"{period.replace('/', '-')}.zip"


def round_trip(market: str) -> float:
    """Cost of a trade as a fraction of its notional: two commissions and one full spread.

    Bars are bid prices, so a long pays the spread at its entry and a short at its exit. Slippage
    beyond the quote, at the open or through a stop, and FINANCING are not included.
    """
    return (2 * COMMISSION_BP[market] + SPREAD_BP[market]) / 1e4


def read_csv(raw: bytes, separator: str, columns: list[str]) -> pl.DataFrame:
    """The only csv of a published zip, as text. The other member is a report, never read."""
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        (info,) = [i for i in z.infolist() if i.filename.endswith(".csv")]
        if info.file_size > MAX_BYTES:
            raise ValueError(f"{info.filename} is {info.file_size} bytes")
        text = z.read(info)
    schema = dict.fromkeys(columns, pl.String)
    return pl.read_csv(text, separator=separator, has_header=False, schema=schema)


def parse(raw: bytes) -> pl.DataFrame:
    """A year or month of minutes -> stamp (bar open, as printed, without a zone) and bid prices."""
    return read_csv(
        raw, ";", ["stamp", *BARS, "volume"]
    ).select(  # the source removes volume: that column is always zero
        pl.col("stamp").str.to_datetime("%Y%m%d %H%M%S"),
        pl.col(BARS).str.strip_chars().cast(pl.Float64),  # some early files pad their prices
    )


def fetch(market: str, period: str, kind: str = M1) -> bytes:
    """One file through the site's own free download form."""
    page = PAGE.format(kind, market.lower(), period)
    html = get(page).decode("utf-8", "replace")
    form = html[html.index('id="file_down"') :]
    fields = re.findall(r'name="(\w+)" id="\w+" value="([^"]*)"', form[: form.index("</form>")])
    request = urllib.request.Request(
        SITE + "/get.php", urllib.parse.urlencode(fields).encode(), {"Referer": page}
    )
    with urllib.request.urlopen(request, timeout=120) as r:
        return r.read()


def download() -> None:
    lock = threading.Lock()

    def one(job: tuple[str, str]) -> None:
        market, period = job
        path = raw_path(market, period)
        if path.exists():
            return
        for attempt in range(4):
            time.sleep(1 + 10 * attempt)  # the site is free and asks heavy users to pay for traffic
            try:
                raw = fetch(market, period)
                df = parse(raw)  # an error page fails here, before anything is written
                break
            except (OSError, ValueError, zipfile.BadZipFile, pl.exceptions.PolarsError) as e:
                error = e
        else:
            print(f"failed {market} {period}: {error}", flush=True)
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        line = {"market": market, "period": period, "rows": df.height,
                "at": datetime.now(UTC).isoformat(timespec="seconds"),
                "sha256": hashlib.sha256(raw).hexdigest()}  # fmt: skip
        with lock:
            tmp = path.with_suffix(".tmp")
            tmp.write_bytes(raw)
            tmp.rename(path)
            with open(ROOT / "sources.jsonl", "a") as f:
                f.write(json.dumps(line) + "\n")

    jobs = [(m, p) for p in PERIODS for m, first in FIRST.items() if int(p[:4]) >= first]
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(one, jobs))
    print(f"{len(list(ROOT.glob('raw/*/*.zip')))} files of {len(jobs)}")


def utc(stamp: pl.Expr) -> pl.Expr:
    """The source's stamps, without a zone, in UTC.

    The source documents fixed Eastern Standard Time. Measured, the stamps are New York local time
    until 2018, and London local time minus five hours from 2019 (DATA §8). Both agree except in the
    three or four weeks a year when only one of them has changed its clock. An impossible or
    ambiguous local minute raises.
    """
    return (
        pl.when(stamp.dt.year() < 2019)
        .then(stamp.dt.replace_time_zone(NY).dt.convert_time_zone("UTC"))
        .otherwise(
            stamp.dt.offset_by("5h")
            .dt.replace_time_zone("Europe/London")
            .dt.convert_time_zone("UTC")
        )
    )


def to_utc(bars: pl.DataFrame) -> pl.DataFrame:
    """Stamps -> open_time and time (the close) in UTC."""
    opened = utc(pl.col("stamp"))
    return bars.select(opened.alias("open_time"), opened.dt.offset_by("1m").alias("time"), *BARS)


def misprint() -> pl.Expr:
    """A minute whose high or low is over 3 % beyond those of both the minute before and the one
    after. The nine found before the hold-out are 4.5 % away or more; the largest real one, 2.4 %.
    """
    high, low = pl.col("high"), pl.col("low")
    above = [high > 1.03 * high.shift(n) for n in (1, -1)]
    below = [1.03 * low < low.shift(n) for n in (1, -1)]
    return ((above[0] & above[1]) | (below[0] & below[1])).fill_null(False)


def build() -> None:
    for market in FIRST:
        raws = [raw_path(market, p) for p in PERIODS if int(p[:4]) >= FIRST[market]]
        bars = pl.concat([parse(p.read_bytes()) for p in raws if p.exists()]).unique()
        bars = to_utc(bars.sort("stamp")).with_columns(symbol=pl.lit(market))
        if bars["open_time"].is_duplicated().any():
            raise ValueError(f"{market}: a minute has two different bars")
        wrong = bars.select(misprint()).to_series()
        print(f"{market}: {wrong.sum()} misprinted minutes dropped")  # never their prices
        bars = bars.filter(~wrong)
        for (year,), df in bars.group_by(pl.col("time").dt.year(), maintain_order=True):
            write(ROOT / "klines" / "1m" / market / f"{year}.parquet", df)


def _scan(markets: list[str] | None = None) -> pl.LazyFrame:
    """Everything but WITHHELD. Without a seal: only scan() and the structural checks call it."""
    root = ROOT / "klines" / "1m"
    lf = pl.scan_parquet(sorted(p for m in markets or ["*"] for p in root.glob(f"{m}/*.parquet")))
    for market, (start, end) in WITHHELD.items():
        if markets is None or market in markets:
            held = pl.col("open_time").is_between(start, end, closed="left")
            lf = lf.filter((pl.col("symbol") != market) | ~held)
    return lf


def scan(markets: list[str] | None = None, unseal_for: str | None = None) -> pl.LazyFrame:
    """1-minute bid bars up to RESEARCH_END, like src.data.scan(): the only read for research.

    `unseal_for` opens it for a hypothesis, once per family and for all the markets it names in
    that call. The access is logged and counted apart from the crypto and index hold-outs.
    """
    markets = markets or RESEARCH
    if unknown := set(markets) - set(RESEARCH):
        raise ValueError(f"not research markets: {sorted(unknown)}")
    lf = _scan(markets)
    if unseal_for is None:
        return lf.filter(pl.col("time") < RESEARCH_END)
    unseal(unseal_for, f"scan {' '.join(markets)}", sample="markets")
    # earlier bars are needed to warm indicators up; the damaged months are not served here either
    return lf.filter((pl.col("time") < RESEARCH_END) | (pl.col("time") > HOLDOUT_START))


def bars(m1: pl.LazyFrame) -> tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame]:
    """1h, 4h and daily bars of one market from its minutes, indexed by close.

    A trading day ends at 17:00 in New York, and its name is the date on which it ends. The 4h bars
    count from that hour and the 1h bars from each hour of UTC. `time` is the hour at which a bar
    has to close, even when its last minutes have no price. The 1h bars carry the `day` and the
    `week` (its Monday) they belong to and the local `hour` of their opening.
    """
    opened = pl.col("open_time")
    wall = opened.dt.convert_time_zone(NY).dt.replace_time_zone(None).dt.offset_by("7h")
    ohlc = [pl.col("open").first(), pl.col("high").max(), pl.col("low").min(),
            pl.col("close").last()]  # fmt: skip
    h1 = (
        m1.with_columns(minute="open_time")
        .set_sorted("open_time")  # as stored; checked below, since sorting takes a gigabyte
        .group_by_dynamic("open_time", every="1h")
        .agg(pl.col("symbol").first(), *ohlc, ordered=pl.col("minute").is_sorted())
        .with_columns(time=opened.dt.offset_by("1h"), wall=wall)
        .collect()
    )
    if not (h1["ordered"].all() and h1["open_time"].is_sorted()):
        raise ValueError("the minutes are not in order")

    def longer(every: str) -> pl.DataFrame:
        close = pl.col("start").dt.offset_by(every).dt.offset_by("-7h")
        return (
            h1.group_by("symbol", start=pl.col("wall").dt.truncate(every), maintain_order=True)
            .agg(opened.first(), *ohlc)
            .with_columns(
                time=close.dt.replace_time_zone(NY, ambiguous="latest")
                .dt.convert_time_zone("UTC")
                .cast(h1.schema["time"])
            )
            .drop("start")
        )

    day = pl.col("wall").dt.date()
    h1 = h1.with_columns(
        day=day, week=day.dt.truncate("1w"), hour=pl.col("wall").dt.offset_by("-7h").dt.hour()
    )
    return h1.drop("wall", "ordered"), longer("4h"), longer("1d")


# One side, in basis points of the notional: Interactive Brokers' published CFD tariff for the
# smallest tier (read on 2026-12-25). Minimum tickets of about 2 USD come on top for small sizes.
COMMISSION_BP = dict.fromkeys(CURRENCIES, 0.2) | {
    "XAUUSD": 1.5, "XAGUSD": 3.0, "SPXUSD": 0.5, "NSXUSD": 1.0, "GRXEUR": 0.5, "UKXGBP": 0.5,
    "JPXJPY": 1.0, "FRXEUR": 1.0, "HKXHKD": 1.0, "AUXAUD": 1.0,
}  # fmt: skip
# Quoted spread: the larger of the medians of October 2013 and October 2023, or LATE (`spreads`)
SPREAD_BP = {
    "EURUSD": 1.25, "GBPUSD": 1.86, "USDJPY": 2.04, "AUDUSD": 2.11, "USDCAD": 2.90, "USDCHF": 3.32,
    "NZDUSD": 3.61, "XAUUSD": 3.87, "XAGUSD": 20.52, "SPXUSD": 1.47, "NSXUSD": 2.28,
    "GRXEUR": 1.72, "UKXGBP": 1.95, "JPXJPY": 6.96, "FRXEUR": 1.68, "HKXHKD": 6.66, "AUXAUD": 6.08,
}  # fmt: skip
# Annual charge on either side for a position held overnight, over the benchmark rate, or over the
# difference between the two in a currency pair. The benchmark itself is not modelled here: a long
# index or metal pays it and a short receives it, so a test that holds for days must add it.
FINANCING = dict.fromkeys(RESEARCH, 0.015) | dict.fromkeys(CURRENCIES, 0.010)


def structure(bars: pl.DataFrame) -> pl.DataFrame:
    """Per year: coverage, suspicious bars and whether the clock is right. Never a return."""
    symbol = bars["symbol"][0]
    zone, start, end = HOURS.get(symbol, (NY, (3, 0), (17, 0)))
    size = pl.col("close").log().diff()
    b = bars.sort("time").with_columns(
        local=pl.col("open_time").dt.convert_time_zone(zone).dt.replace_time_zone(None),
        year=pl.col("open_time").dt.year(),
        # a misprint shows as a jump that the next minute takes back
        undone=(size.abs() > 0.005) & ((size + size.shift(-1)).abs() < size.abs() / 5),
        bad=(pl.col("high") < pl.max_horizontal("open", "close"))
        | (pl.col("low") > pl.min_horizontal("open", "close"))
        | (pl.col("low") <= 0),
    )
    # a session has a hole when its hours miss more than 30 minutes in a row, edges included
    day, clock = pl.col("local").dt.date(), pl.col("local").dt.time()
    hours = b.filter(clock >= pl.time(*start), clock < pl.time(*end), day.dt.weekday() < 6)
    minute = pl.col("local").dt.hour().cast(pl.Int32) * 60 + pl.col("local").dt.minute()
    first, last = start[0] * 60 + start[1], end[0] * 60 + end[1]
    if symbol in LUNCH:  # joins both halves of the session
        lunch, back = LUNCH[symbol]
        hours = hours.filter(~minute.is_between(lunch, back, closed="left"))
        minute = minute - pl.when(minute >= back).then(back - lunch).otherwise(0)
        last -= back - lunch
    sessions = (
        hours.group_by("year", day=day)
        .agg(
            hole=pl.max_horizontal(
                minute.min() - first, last - 1 - minute.max(), minute.diff().max() - 1
            )
        )
        .group_by("year")
        .agg(sessions=pl.len(), holes=(pl.col("hole") > 30).sum())
    )
    # the week must open at one hour of New York: 17:00 currencies, 18:00 futures and metals
    opened = pl.col("open_time").dt.convert_time_zone(NY)
    weeks = b.filter(
        pl.col("open_time").diff() > pl.duration(hours=25), opened.dt.weekday() == 7
    ).group_by("year")
    at = weeks.agg(weeks=pl.len(), at_17h=(opened.dt.hour() == 17).sum(),
                   at_18h=(opened.dt.hour() == 18).sum())  # fmt: skip
    return (
        b.group_by("year")
        .agg(bars=pl.len(), bad=pl.col("bad").sum(), undone=pl.col("undone").sum())
        .join(sessions, on="year", how="left")
        .join(at, on="year", how="left")
        .select(pl.lit(symbol).alias("market"), pl.all().fill_null(0))
        .sort("year")
    )


def identity(bars: pl.DataFrame) -> dict:
    """Whether a series is the market it claims to be: days with a price outside its LEVELS, in all
    the dates, and daily changes over JUMP, before RESEARCH_END only."""
    symbol = bars["symbol"][0]
    low, high = LEVELS[symbol]
    days = (
        bars.sort("time")
        .group_by(day=pl.col("open_time").dt.date(), maintain_order=True)
        .agg(pl.col("low").min(), pl.col("high").max(), pl.col("close").last())
    )
    outside = days.filter((pl.col("low") < low) | (pl.col("high") > high))
    change = pl.col("close").log().diff().abs()
    jumps = days.filter(pl.col("day") < RESEARCH_END.date()).filter(change > JUMP)
    return {"market": symbol, "days": days.height, "outside": outside.height,
            "first_outside": outside["day"].min(), "jumps": jumps.height,
            "jump_days": ", ".join(map(str, jumps["day"][:5]))}  # fmt: skip


def against_official(bars: pl.DataFrame, official: pl.DataFrame, zone: str, clock: tuple) -> dict:
    """Levels against an official daily series at its hour, in basis points."""
    local = pl.col("time").dt.convert_time_zone(zone)
    at = local.dt.date().alias("date")
    before = local.dt.time() <= pl.time(*clock)
    recent = local.dt.time() > pl.time(clock[0] - 1, clock[1])
    last = bars.sort("time").filter(before & recent).group_by(at).agg(pl.col("close").last())
    j = last.join(official.drop_nulls(), on="date").sort("date")
    gap = (j["close"] / j["value"] - 1).abs() * 1e4
    return {
        "from": j["date"].min(),
        "days": j.height,
        "median_bp": round(gap.median(), 1),
        "p99_bp": round(gap.quantile(0.99), 1),
        "over_1pct": int((gap > 100).sum()),
    }


def quality() -> None:
    from src import official, premia  # both read this module

    """Structure reads the sealed dates too (PROTOCOL §3); prices are compared before them only."""
    tables, checks, names = [], [], []
    for market in FIRST:
        whole = _scan([market]).collect()
        tables.append(structure(whole))
        names.append(identity(whole))
        if market in OFFICIAL:
            series, zone, clock = OFFICIAL[market]
            if series.startswith("DEX"):
                daily = official._read(series)
            else:
                daily = premia.parse(series, get(premia.EIA.format("pet", series)))
            bars = _scan([market]).filter(pl.col("time") < RESEARCH_END).collect()
            row = against_official(bars, daily, zone, clock)
            checks.append({"market": market, "series": series} | row)
    table = pl.concat(tables)
    write(ROOT / "quality.parquet", table)
    with pl.Config(tbl_rows=-1, tbl_cols=-1, tbl_width_chars=140):
        print(table)
        print(pl.DataFrame(names, infer_schema_length=None))
        print(pl.DataFrame(checks))


def spread(ticks: pl.DataFrame) -> dict:
    """Quoted spread over the mid price, in basis points, one quote a minute."""
    t = ticks.select(
        pl.col("stamp").str.slice(0, 13).alias("minute"),
        bid=pl.col("bid").str.strip_chars().cast(pl.Float64),
        ask=pl.col("ask").str.strip_chars().cast(pl.Float64),
    )
    t = t.group_by("minute").last()
    bp = (t["ask"] - t["bid"]) / (t["ask"] + t["bid"]) * 2e4
    return {"minutes": t.height, "median_bp": round(bp.median(), 2),
            "p95_bp": round(bp.quantile(0.95), 2), "negative": int((bp < 0).sum())}  # fmt: skip


def spreads() -> None:
    """October 2013 and October 2023, or LATE. The ticks are measured and not stored.

    October 2023 is inside the hold-out: only the size of its spread is read, never a price.
    """

    def one(job: tuple[str, str]) -> dict:
        market, period = job
        time.sleep(1)
        ticks = read_csv(fetch(market, period, TICKS), ",", ["stamp", "bid", "ask", "volume"])
        return {"market": market, "period": period} | spread(ticks)

    with ThreadPoolExecutor(2) as pool:
        jobs = [(m, f"{y}/10") for m in FIRST for y in (YEARS[0], LATE.get(m, YEARS[1]))]
        table = pl.DataFrame(list(pool.map(one, jobs)))
    write(ROOT / "spreads.parquet", table)
    with pl.Config(tbl_rows=-1):
        print(table)


# The hours at which the fixing portfolio would trade: zone and clock
FIXES = {
    "0200 New York": (NY, (2, 0)), "1415 Frankfurt": ("Europe/Berlin", (14, 15)),
    "1600 London": ("Europe/London", (16, 0)), "1700 New York": (NY, (17, 0)),
}  # fmt: skip
FIX_PERIODS = [f"{y}/{m}" for y in range(2003, 2023) for m in (1, 4, 7, 10)]


def tick_file(market: str, period: str) -> pl.DataFrame:
    """A month of quotes as text, asked for up to three times."""
    for attempt in range(3):
        time.sleep(1 + 10 * attempt)
        try:
            raw = fetch(market, period, TICKS)
            return read_csv(raw, ",", ["stamp", "bid", "ask", "volume"])
        except (OSError, ValueError, zipfile.BadZipFile) as e:
            error = e
    raise OSError(f"{market} {period}: {error}")


def spread_days(ticks: pl.DataFrame, hours: dict[str, tuple]) -> pl.DataFrame:
    """Quoted spread in the five minutes before and after each of some hours, in basis points.

    One value a day and side, the median of the last quote of each minute. Some early files swap
    bid and ask, so only the size is read: `swapped` is the share of quotes in which the ask is the
    lower one. Never a price change.
    """
    bid, ask = (pl.col(c).str.strip_chars().cast(pl.Float64) for c in ("bid", "ask"))
    t = ticks.select(
        at=utc(pl.col("stamp").str.slice(0, 15).str.to_datetime("%Y%m%d %H%M%S")),
        gap=(ask - bid) / (ask + bid) * 2e4,
    )
    swapped = (t["gap"] < 0).mean()
    t = t.group_by(pl.col("at").dt.truncate("1m"), maintain_order=True).last()
    out = []
    for name, (zone, clock) in hours.items():
        local = pl.col("at").dt.convert_time_zone(zone)
        past = local.dt.hour().cast(pl.Int32) * 60 + local.dt.minute() - clock[0] * 60 - clock[1]
        side = pl.when(past < 0).then(pl.lit("before")).otherwise(pl.lit("after"))
        out.append(
            t.filter(past.is_between(-5, 4))
            .group_by(day=local.dt.date(), side=side)
            .agg(pl.col("gap").abs().median())
            .select(pl.lit(name).alias("fix"), pl.all(), swapped=pl.lit(swapped))
        )
    return pl.concat(out).sort("fix", "side", "day")


def spread_at(ticks: pl.DataFrame, hours: dict[str, tuple] = FIXES) -> pl.DataFrame:
    """Mean, median and 95th percentile across days of `spread_days`."""
    return (
        spread_days(ticks, hours)
        .group_by("fix", "side")
        .agg(
            days=pl.len(),
            mean_bp=pl.col("gap").mean(),
            median_bp=pl.col("gap").median(),
            p95_bp=pl.col("gap").quantile(0.95),
            swapped=pl.col("swapped").first(),
        )
        .sort("fix", "side")
    )


def fixes() -> None:
    """Four months a year of research, EURUSD and GBPUSD. The ticks are measured and not stored."""

    def one(job: tuple[str, str]) -> pl.DataFrame:
        market, period = job
        time.sleep(1)
        ticks = read_csv(fetch(market, period, TICKS), ",", ["stamp", "bid", "ask", "volume"])
        return spread_at(ticks).with_columns(market=pl.lit(market), period=pl.lit(period))

    jobs = [(m, p) for m in ("EURUSD", "GBPUSD") for p in FIX_PERIODS]
    with ThreadPoolExecutor(2) as pool:
        table = pl.concat(pool.map(one, jobs))
    write(ROOT / "fixes.parquet", table)
    year = pl.col("period").str.slice(0, 4).cast(pl.Int32).alias("year")
    with pl.Config(tbl_rows=-1, tbl_cols=-1, tbl_width_chars=160):
        print(
            table.with_columns(cell=pl.col("fix") + " " + pl.col("side"))
            .group_by("market", year, "cell")
            .agg(pl.col("median_bp").median().round(2))
            .pivot("cell", index=["market", "year"], values="median_bp", sort_columns=True)
            .sort("market", "year")
        )


INDICES = ["SPXUSD", "NSXUSD", "GRXEUR", "UKXGBP", "JPXJPY", "FRXEUR", "ETXEUR", "HKXHKD", "AUXAUD"]
# One month a year of research, fixed before any was read: each season three times, and none of the
# months in which the futures expire
CLOSE_PERIODS = [f"{y}/{(2, 5, 8, 11)[(y - 2011) % 4]}" for y in range(2011, 2023)]


def closes() -> None:
    """Spread of each index around the end of its session. The ticks are measured, not stored."""

    def one(job: tuple[str, str]) -> pl.DataFrame:
        market, period = job
        zone, _, end = HOURS[market]
        try:
            ticks = tick_file(market, period)
        except OSError as e:
            print(f"failed {e}", flush=True)
            return pl.DataFrame()
        table = spread_at(ticks, {"close": (zone, end)})
        return table.with_columns(market=pl.lit(market), period=pl.lit(period))

    def held(market: str, period: str) -> bool:
        start, end = WITHHELD.get(market, (HOLDOUT_START, HOLDOUT_START))
        return start <= datetime.strptime(period, "%Y/%m").replace(tzinfo=UTC) < end

    jobs = [(m, p) for m in INDICES for p in CLOSE_PERIODS if not held(m, p)]
    with ThreadPoolExecutor(2) as pool:
        table = pl.concat([t for t in pool.map(one, jobs) if t.height])
    write(ROOT / "closes.parquet", table)
    with pl.Config(tbl_rows=-1, tbl_cols=-1, tbl_width_chars=160):
        for side in ("before", "after"):
            print(side)
            print(
                table.filter(pl.col("side") == side)
                .with_columns(pl.col("median_bp").round(2), pl.col("period").str.slice(0, 4))
                .pivot("period", index="market", values="median_bp")
            )


def main() -> None:
    commands = {"download": download, "build": build, "quality": quality, "spreads": spreads,
                "fixes": fixes, "closes": closes}  # fmt: skip
    if len(sys.argv) == 2 and sys.argv[1] in commands:
        commands[sys.argv[1]]()
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
