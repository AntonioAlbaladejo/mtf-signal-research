"""Currencies, equity indices, metals and oil from HistData: 1-minute bid bars, with their own
sealed hold-out and costs (DATA §8).

    uv run python -m src.markets download    # one zip a year (a month in 2026), as published
    uv run python -m src.markets build       # UTC bars indexed by close
    uv run python -m src.markets quality     # structure, and agreement with FRED; no returns
    uv run python -m src.markets spreads     # quoted spreads in two sampled months of ticks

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

import polars as pl

from src.binance import get, write
from src.data import DATA
from src.indices import FRED, parse_fred
from src.registry import unseal

ROOT = DATA / "markets"
SITE = "https://www.histdata.com"
PAGE = SITE + "/download-free-forex-historical-data/?/ascii/{}/{}/{}"
M1, TICKS = "1-minute-bar-quotes", "tick-data-quotes"

# Downloaded up to 2026-10 on 2026-12-25. Sealed before any return was read, on the same date for
# every market because they move together: 34 months, against 13 to 23 years of research.
HOLDOUT_START = datetime(2024, 1, 1, tzinfo=UTC)

# First year used of each market: the source starts in November 2010 for indices and oil. Currencies
# go back to 2001, but 2001 and 2002 miss whole weeks and one bar in four.
CURRENCIES = ["EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD", "USDCHF", "NZDUSD"]
FIRST = dict.fromkeys(CURRENCIES, 2003) | {"NZDUSD": 2006, "XAUUSD": 2010, "XAGUSD": 2010}
FIRST |= dict.fromkeys(["SPXUSD", "NSXUSD", "GRXEUR", "UKXGBP", "JPXJPY", "WTIUSD", "BCOUSD"], 2011)
# Checked and rejected: the series jumps from one expiry to the next without saying when (DATA §8)
REJECTED = {"WTIUSD", "BCOUSD"}
RESEARCH = [m for m in FIRST if m not in REJECTED]
PERIODS = [str(y) for y in range(2003, 2026)] + [f"2026/{m}" for m in range(1, 11)]
MAX_BYTES = 2_000_000_000  # a year of minutes takes about 25 MB, a busy month of ticks 200 MB
BARS = ["open", "high", "low", "close"]

YEARS = (2013, 2023)  # of the spread samples

NY, TOKYO = "America/New_York", "Asia/Tokyo"
# The minute at which each market is known to wake up, in its own time zone; 08:30 New York, when US
# figures are published, for the currencies, and
# the US opening for the DAX, whose quotes start just one hour before the exchange
OPENING = {
    "SPXUSD": (NY, (9, 30)), "NSXUSD": (NY, (9, 30)), "GRXEUR": ("Europe/Berlin", (15, 30)),
    "UKXGBP": ("Europe/London", (8, 0)), "JPXJPY": (TOKYO, (9, 0)), "WTIUSD": (NY, (9, 0)),
    "BCOUSD": (NY, (9, 0)), "XAUUSD": (NY, (8, 20)), "XAGUSD": (NY, (8, 20)),
}  # fmt: skip
# FRED daily series, with the local time each one is taken at
OFFICIAL = {
    "EURUSD": ("DEXUSEU", NY, (12, 0)), "GBPUSD": ("DEXUSUK", NY, (12, 0)),
    "USDJPY": ("DEXJPUS", NY, (12, 0)), "AUDUSD": ("DEXUSAL", NY, (12, 0)),
    "USDCAD": ("DEXCAUS", NY, (12, 0)), "USDCHF": ("DEXSZUS", NY, (12, 0)),
    "NZDUSD": ("DEXUSNZ", NY, (12, 0)), "SPXUSD": ("SP500", NY, (16, 0)),
    "NSXUSD": ("NASDAQ100", NY, (16, 0)), "JPXJPY": ("NIKKEI225", TOKYO, (15, 0)),
    "WTIUSD": ("DCOILWTICO", NY, (14, 30)), "BCOUSD": ("DCOILBRENTEU", NY, (14, 30)),
}  # fmt: skip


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
        path = ROOT / "raw" / market / f"{period.replace('/', '-')}.zip"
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


def to_utc(bars: pl.DataFrame) -> pl.DataFrame:
    """Stamps -> open_time and time (the close) in UTC.

    The source documents fixed Eastern Standard Time. Measured, the stamps are New York local time,
    daylight saving included (DATA §8). An impossible or ambiguous local minute raises.
    """
    opened = pl.col("stamp").dt.replace_time_zone(NY).dt.convert_time_zone("UTC")
    return bars.select(opened.alias("open_time"), opened.dt.offset_by("1m").alias("time"), *BARS)


def build() -> None:
    for market in FIRST:
        raws = sorted((ROOT / "raw" / market).glob("*.zip"))
        raws = [p for p in raws if int(p.stem[:4]) >= FIRST[market]]
        bars = pl.concat([parse(p.read_bytes()) for p in raws]).unique(maintain_order=True)
        bars = to_utc(bars.sort("stamp")).with_columns(symbol=pl.lit(market))
        if bars["open_time"].is_duplicated().any():
            raise ValueError(f"{market}: a minute has two different bars")
        for (year,), df in bars.group_by(pl.col("time").dt.year(), maintain_order=True):
            write(ROOT / "klines" / "1m" / market / f"{year}.parquet", df)


def _scan(markets: list[str] | None = None) -> pl.LazyFrame:
    """Unguarded: only scan() and the structural checks call it."""
    root = ROOT / "klines" / "1m"
    return pl.scan_parquet(sorted(p for m in markets or ["*"] for p in root.glob(f"{m}/*.parquet")))


def scan(markets: list[str] | None = None, unseal_for: str | None = None) -> pl.LazyFrame:
    """1-minute bid bars without the hold-out, like src.data.scan(): the only read for research.

    `unseal_for` opens it for a hypothesis, once per family and for all the markets it names in
    that call. The access is logged and counted apart from the crypto and index hold-outs.
    """
    markets = markets or RESEARCH
    if unknown := set(markets) - set(RESEARCH):
        raise ValueError(f"not research markets: {sorted(unknown)}")
    lf = _scan(markets)
    if unseal_for is None:
        return lf.filter(pl.col("time") < HOLDOUT_START)
    unseal(unseal_for, f"scan {' '.join(markets)}", sample="markets")
    return lf


# One side, in basis points of the notional: Interactive Brokers' published CFD tariff for the
# smallest tier (read on 2026-12-25). Minimum tickets of about 2 USD come on top for small sizes.
COMMISSION_BP = dict.fromkeys(CURRENCIES, 0.2) | {
    "XAUUSD": 1.5, "XAGUSD": 3.0, "SPXUSD": 0.5, "NSXUSD": 1.0, "GRXEUR": 0.5, "UKXGBP": 0.5,
    "JPXJPY": 1.0,
}  # fmt: skip
# Annual charge on either side for a position held overnight, over the benchmark rate, or over the
# difference between the two in a currency pair. The benchmark itself is not modelled here: a long
# index or metal pays it and a short receives it, so a test that holds for days must add it.
FINANCING = dict.fromkeys(RESEARCH, 0.015) | dict.fromkeys(CURRENCIES, 0.010)


def session(col: str) -> pl.Expr:
    """The trading date a UTC time belongs to: days end at 17:00 New York, as in currencies."""
    local = pl.col(col).dt.convert_time_zone(NY).dt.replace_time_zone(None)
    return local.dt.offset_by("7h").dt.date()


def structure(bars: pl.DataFrame) -> pl.DataFrame:
    """Per year: coverage, suspicious bars and whether the clock is right. Never a return."""
    symbol = bars["symbol"][0]
    zone, clock = OPENING.get(symbol, (NY, (8, 30)))
    size = pl.col("close").log().diff()
    b = bars.sort("time").with_columns(
        day=session("open_time"),
        local=pl.col("open_time").dt.convert_time_zone(zone),
        range=pl.col("high") / pl.col("low") - 1,
        # a misprint shows as a jump that the next minute takes back
        undone=(size.abs() > 0.005) & ((size + size.shift(-1)).abs() < size.abs() / 5),
        still=(pl.col("high") == pl.col("low")) & (pl.col("close") == pl.col("close").shift(1)),
        bad=(pl.col("high") < pl.max_horizontal("open", "close"))
        | (pl.col("low") > pl.min_horizontal("open", "close"))
        | (pl.col("low") <= 0),
    )
    b = b.with_columns(run=(~pl.col("still")).cum_sum(), year=pl.col("day").dt.year())
    frozen = b.group_by("run").agg(pl.col("year").first(), n=pl.len()).filter(pl.col("n") > 60)
    days = b.group_by("year", "day").agg(n=pl.len()).filter(pl.col("day").dt.weekday() < 6)
    typical = pl.col("n").median().over("year")
    per_day = (
        days.with_columns(thin=pl.col("n") < typical / 2)
        .group_by("year")
        .agg(sessions=pl.len(), minutes=pl.col("n").median(), thin=pl.col("thin").sum())
    )
    # the busiest known minute of the day must stand out from the same minute an hour either side,
    # in the summer and in the winter
    minute = pl.col("local").dt.hour().cast(pl.Int32) * 60 + pl.col("local").dt.minute()
    at = clock[0] * 60 + clock[1]
    season = b.with_columns(
        summer=pl.col("day").dt.month().is_between(5, 9),
        winter=pl.col("day").dt.month().is_in([12, 1, 2]), minute=minute,
    ).filter(pl.col("summer") | pl.col("winter"))  # fmt: skip
    means = season.group_by("year", "summer").agg(
        ok=pl.col("range").filter(pl.col("minute") == at).median()
        > pl.max_horizontal(
            pl.col("range").filter(pl.col("minute") == at + k).median() for k in (-60, 60)
        )
    )
    return (
        b.group_by("year")
        .agg(bars=pl.len(), bad=pl.col("bad").sum(), undone=pl.col("undone").sum())
        .join(per_day, on="year")
        .join(frozen.group_by("year").agg(frozen=pl.len()), on="year", how="left")
        .join(means.group_by("year").agg(clock=pl.col("ok").all()), on="year", how="left")
        .select(pl.lit(symbol).alias("market"), pl.all().fill_null(0))
        .sort("year")
    )


def against_fred(bars: pl.DataFrame, fred: pl.DataFrame, zone: str, clock: tuple) -> dict:
    """Levels against an official daily series at its hour, in basis points."""
    local = pl.col("time").dt.convert_time_zone(zone)
    at = local.dt.date().alias("date")
    before = local.dt.time() <= pl.time(*clock)
    recent = local.dt.time() > pl.time(clock[0] - 1, clock[1])
    last = bars.sort("time").filter(before & recent).group_by(at).agg(pl.col("close").last())
    j = last.join(fred.drop_nulls(), on="date").sort("date")
    gap = (j["close"] / j["value"] - 1).abs() * 1e4
    return {
        "from": j["date"].min(),
        "days": j.height,
        "median_bp": round(gap.median(), 1),
        "p99_bp": round(gap.quantile(0.99), 1),
        "over_1pct": int((gap > 100).sum()),
    }


def quality() -> None:
    """Structure reads the sealed dates too (PROTOCOL §3); prices are compared before them only."""
    tables, checks = [], []
    for market in FIRST:
        tables.append(structure(_scan([market]).collect()))
        if market in OFFICIAL:
            series, zone, clock = OFFICIAL[market]
            fred = parse_fred(get(FRED.format(series)))
            bars = _scan([market]).filter(pl.col("time") < HOLDOUT_START).collect()
            row = against_fred(bars, fred, zone, clock)
            checks.append({"market": market, "series": series} | row)
    table = pl.concat(tables)
    write(ROOT / "quality.parquet", table)
    with pl.Config(tbl_rows=-1, tbl_cols=-1, tbl_width_chars=140):
        print(table)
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
    """October 2013 and October 2023, both in research. The ticks are measured and not stored."""

    def one(job: tuple[str, str]) -> dict:
        market, period = job
        time.sleep(1)
        ticks = read_csv(fetch(market, period, TICKS), ",", ["stamp", "bid", "ask", "volume"])
        return {"market": market, "period": period} | spread(ticks)

    with ThreadPoolExecutor(2) as pool:
        table = pl.DataFrame(list(pool.map(one, [(m, f"{y}/10") for m in FIRST for y in YEARS])))
    write(ROOT / "spreads.parquet", table)
    with pl.Config(tbl_rows=-1):
        print(table)


def main() -> None:
    commands = {"download": download, "build": build, "quality": quality, "spreads": spreads}
    if len(sys.argv) == 2 and sys.argv[1] in commands:
        commands[sys.argv[1]]()
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
