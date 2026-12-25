"""Order-book depth and positioning of the universe, from Binance's daily archives.

    uv run python -m src.liquidity metrics       # open interest and long/short ratios, 5 minutes
    uv run python -m src.liquidity bookDepth     # resting volume within 0.2-5 % of price, 30 s
    uv run python -m src.liquidity quality       # usable share of bars and clock checks; no returns

Output: data/binance/um/<kind>/<SYMBOL>/<YYYY-MM>.parquet, for every month a symbol is in the top 10
and the month before it. Research reads it with `load`, on the guarded scan, and joins it to bars
with `attach`. Nothing from the hold-out onwards is downloaded.
"""

import argparse
import hashlib
import http.client
import io
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import polars as pl

from src.bars import asof
from src.binance import OUT, write
from src.data import HOLDOUT_START, files, scan
from src.quality import OUT as QUALITY
from src.universe import UNIVERSE

DAILY = "data/futures/um/daily/{0}/{1}/{1}-{0}-{2}.zip"
# First day in the archive. Bitcoin's metrics start earlier than every other coin's.
FIRST = {"metrics": date(2021, 12, 1), "bookDepth": date(2023, 1, 1)}
FIRST_BTC = {"metrics": date(2020, 9, 1), "bookDepth": date(2023, 1, 1)}
# Archive name -> ours. The taker ratio covers the 5 minutes that end at the archive's timestamp.
METRICS = {
    "sum_open_interest": "open_interest",
    "sum_open_interest_value": "open_interest_value",
    "count_toptrader_long_short_ratio": "top_accounts_ratio",
    "sum_toptrader_long_short_ratio": "top_positions_ratio",
    "count_long_short_ratio": "accounts_ratio",
    "sum_taker_long_short_vol_ratio": "taker_ratio",
}
BANDS = [0.2, 1.0, 2.0, 3.0, 4.0, 5.0]  # percent from price; 0.2 only exists in recent files
DEPTH = [f"{side}_{b:g}" for side in ("bid", "ask") for b in BANDS]
COLUMNS = {"metrics": list(METRICS.values()), "bookDepth": [*DEPTH, "price"]}
# How old a row may be and still describe a bar's close. Older means an outage, hence null.
MAX_AGE = {"metrics": "10m", "bookDepth": "2m"}
# A depth snapshot priced further than this from the last closed minute is a broken book.
MAX_GAP = 0.01
# Snapshots in a row with the same volume within 1 % on one side that mark it as frozen: 5 minutes.
FROZEN = 10

CONNECTION = threading.local()


def download(path: str, attempts: int = 4) -> bytes | None:
    """An archive file, or None if the archive lacks it, over one kept connection per thread.

    There are tens of thousands of small files and each request waits on a distant server, so the
    integrity check uses the MD5 that S3 sends with the file (its ETag) instead of a second request
    for the published SHA-256. On a sample of 224 files the ETag always matched.
    """
    for i in range(attempts):
        try:
            if getattr(CONNECTION, "http", None) is None:
                CONNECTION.http = http.client.HTTPSConnection("data.binance.vision", timeout=60)
            CONNECTION.http.request("GET", f"/{path}")
            r = CONNECTION.http.getresponse()
            raw = r.read()
            if r.status == 404:
                return None
            if r.status == 200 and hashlib.md5(raw).hexdigest() == r.headers["ETag"].strip('"'):
                return raw
            error = f"status {r.status}, or its MD5 does not match"
        except (http.client.HTTPException, OSError) as e:
            CONNECTION.http = None
            error = repr(e)
        time.sleep(2**i)
    raise OSError(f"{path}: {error}")


def parse(kind: str, symbol: str, raw: bytes) -> pl.DataFrame:
    """One daily zip to a typed frame, sorted, with `time` as the moment a row can be used."""
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        csv = z.read(z.namelist()[0])
    if kind == "metrics":
        # The archive does not say when a row was published, so it is served one interval later.
        stamp = pl.col("create_time").str.to_datetime(time_unit="ms", time_zone="UTC")
        df = pl.read_csv(csv, schema_overrides=dict.fromkeys(METRICS, pl.Float64)).select(
            stamp.dt.offset_by("5m").alias("time"),
            *(pl.col(a).alias(b) for a, b in METRICS.items()),
        )
    else:
        f = pl.Float64
        long = pl.read_csv(csv, schema_overrides={"percentage": f, "depth": f, "notional": f})
        p, value = pl.col("percentage"), pl.col("notional")
        bands = [
            (sign * b, f"{side}_{b:g}") for side, sign in (("bid", -1), ("ask", 1)) for b in BANDS
        ]
        # Average price of the volume within 1 %, both sides: the price the snapshot was taken at.
        price = (value / pl.col("depth")).filter(p.abs() == 1).mean()
        df = (
            long.with_columns(
                time=pl.col("timestamp").str.to_datetime(time_unit="ms", time_zone="UTC")
            )
            .group_by("time")
            .agg(*(value.filter(p == x).first().alias(name) for x, name in bands), price=price)
        )
    return df.unique("time", keep="first").sort("time").with_columns(symbol=pl.lit(symbol))


def research_days(kind: str, symbol: str, month: date) -> list[date]:
    """The days of `month` that the archive can have and that research may read."""
    end = min((month + timedelta(days=32)).replace(day=1), HOLDOUT_START.date())
    start = max(month, (FIRST_BTC if symbol == "BTCUSDT" else FIRST)[kind])
    return [start + timedelta(days=i) for i in range((end - start).days)]


def fetch(kind: str, symbol: str, month: date) -> None:
    """Download one symbol-month. Days the archive lacks are left out."""
    out = OUT / kind / symbol / f"{month:%Y-%m}.parquet"
    if out.exists():
        return
    days = []
    for d in research_days(kind, symbol, month):
        raw = download(DAILY.format(kind, symbol, d))
        if raw is not None:
            days.append(parse(kind, symbol, raw))
    if days:
        write(out, pl.concat(days).unique("time", keep="first").sort("time"))


def member_months(kind: str) -> list[tuple[str, date]]:
    """(symbol, month) of the top 10, then the month before each entry, as warm-up for features."""
    month = pl.col("month").dt.date()
    top = pl.read_parquet(UNIVERSE).select("symbol", month)
    before = top.with_columns(pl.col("month").dt.offset_by("-1mo"))
    wanted = pl.concat([top, before]).unique(maintain_order=True)
    return [(s, m) for s, m in wanted.rows() if research_days(kind, s, m)]


def sound(depth: pl.DataFrame, minutes: pl.DataFrame) -> pl.DataFrame:
    """Drop one symbol's snapshots taken from a broken book, or with no price to check them against.

    The archive's own copy of the book sometimes loses updates. One or both sides then stay frozen
    for hours or weeks while price moves away, as from 16 April to 19 May 2025 and in the crash of
    10 October 2025, so the imbalance is false. The price alone does not show it, because the market
    can come back to where the book froze. Only earlier snapshots and closed minutes are used.
    """
    close = pl.col("close_minutes")
    near = (pl.col("price") / close - 1).abs() <= MAX_GAP
    frozen = pl.any_horizontal(
        pl.col(c).rolling_max(FROZEN) == pl.col(c).rolling_min(FROZEN) for c in ("bid_1", "ask_1")
    ).fill_null(False)
    return (
        asof(depth, minutes, ["close"], "minutes", tolerance="5m").filter(near, ~frozen).drop(close)
    )


def load(kind: str, symbol: str) -> pl.DataFrame:
    """The research rows of one symbol, sorted by `time`, without the archive's known defects."""
    rows = scan(kind, [symbol]).sort("time").collect()
    if kind == "metrics":
        # Failed readings are archived as zeros, which would look like a total liquidation.
        return rows.with_columns(
            pl.when(pl.col(c) > 0).then(pl.col(c)).alias(c) for c in COLUMNS[kind]
        )
    minutes = scan("klines/1m", [symbol]).select("symbol", "time", "close").collect()
    return sound(rows, minutes)


def attach(bars: pl.DataFrame, rows: pl.DataFrame, kind: str) -> pl.DataFrame:
    """Give each bar the last row of `kind` known at its close, or nulls if that row is too old."""
    return asof(bars, rows, COLUMNS[kind], kind, tolerance=MAX_AGE[kind])


def usable(kind: str, symbol: str) -> pl.DataFrame:
    """15m bars per month in the downloaded months, and how many get a value for each column."""
    months = [p.stem for p in files(kind, [symbol])]
    bars = (
        scan("bars/15m", [symbol])
        .select("symbol", "time", month=pl.col("open_time").dt.strftime("%Y-%m"))
        .filter(pl.col("month").is_in(months), pl.col("time") > FIRST_BTC[kind])
        .collect()
    )
    values = pl.col(f"^.*_{kind}$")
    return (
        attach(bars, load(kind, symbol), kind)
        .group_by("symbol", "month")
        .agg(pl.len().alias("bars"), values.is_not_null().sum())
        .sort("month")
    )


def clocks(symbol: str) -> dict:
    """Open interest and taker ratio against the 1m klines, to confirm what each one is dated by.

    `time` is the archive's stamp plus 5 minutes. The mark price implied by the open interest should
    be the close at the stamp, and the taker ratio the one of the 5 minutes before it.
    """
    rows = (
        load("metrics", symbol)
        .lazy()
        .with_columns(
            stamp=pl.col("time").dt.offset_by("-5m"),
            mark=pl.col("open_interest_value") / pl.col("open_interest"),
        )
    )
    bought, volume = pl.col("taker_buy_volume").sum(), pl.col("volume").sum()
    five = (
        scan("klines/1m", [symbol])
        .sort("open_time")
        .group_by_dynamic("open_time", every="5m")
        .agg(pl.col("close").last(), ratio=bought / (volume - bought))
        .with_columns(stamp=pl.col("open_time").dt.offset_by("5m"))
    )
    price = (pl.col("mark") / pl.col("close") - 1).abs()
    ratio = (pl.col("taker_ratio") / pl.col("ratio") - 1).abs()
    same = pl.col("open_interest")
    return (
        rows.sort("time")
        .with_columns(frozen=same.rolling_max(12) == same.rolling_min(12))
        .join(five, on="stamp")
        .select(
            symbol=pl.lit(symbol),
            rows=pl.len(),
            missing=pl.col("open_interest").null_count() / pl.len(),
            mark_gap_bps=price.median() * 1e4,
            mark_off_1pct=(price > 0.01).mean(),
            taker_gap=ratio.median(),
            taker_off_10pct=(ratio > 0.1).mean(),
            frozen_hour=pl.col("frozen").mean(),
        )
        .collect()
        .row(0, named=True)
    )


def quality() -> None:
    for kind in FIRST:
        names = sorted({p.parent.name for p in files(kind)})
        share = pl.concat([usable(kind, s) for s in names])
        share.write_csv(QUALITY / f"{kind}.csv")
        total = pl.exclude("symbol", "month", "bars").sum() / pl.col("bars").sum()
        year = pl.col("month").str.head(4).alias("year")
        with pl.Config(tbl_rows=-1, tbl_cols=-1, float_precision=3):
            print(kind, share.group_by(year).agg(pl.col("bars").sum(), total).sort("year"))
            print(share.group_by("symbol").agg(pl.col("bars").sum(), total).sort("symbol"))
    report = pl.DataFrame([clocks(s) for s in sorted({p.parent.name for p in files("metrics")})])
    report.write_csv(QUALITY / "metrics_clocks.csv")
    with pl.Config(tbl_rows=-1, tbl_cols=-1):
        print(report)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("kind", choices=[*FIRST, "quality"])
    a = ap.parse_args()
    if a.kind == "quality":
        return quality()
    tasks = member_months(a.kind)
    print(f"{a.kind}: {len(tasks)} symbol-months", flush=True)

    def safe(task: tuple[str, date]) -> str | None:
        try:
            fetch(a.kind, *task)
        except Exception as e:  # collected and reported, so one bad file doesn't stop the run
            return f"{task}: {e!r}"
        return None

    errors = []
    with ThreadPoolExecutor(4) as ex:
        for i, err in enumerate(ex.map(safe, tasks), 1):
            if err:
                errors.append(err)
                print("ERROR", err, flush=True)
            if i % 50 == 0 or i == len(tasks):
                print(f"  {i}/{len(tasks)} done, {len(errors)} errors", flush=True)
    raise SystemExit(1 if errors else 0)


if __name__ == "__main__":
    main()
