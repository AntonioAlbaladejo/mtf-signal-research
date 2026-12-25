"""Data and costs of the portfolio of small published effects: VIX futures, the 10-year Treasury
yield and US stocks, sealed together (DATA §10, INDICES §10).

    uv run python -m src.flows download    # a dated snapshot of the Cboe and FRED files
    uv run python -m src.flows quality     # structure and agreement; no mean or cumulative return

Output: data/flows/<YYYY-MM-DD>/, the files as published plus manifest.json. The terms of Cboe allow
one copy for personal, non-commercial use: nothing derived from its files is stored or published
beyond aggregate statistics.
"""

import hashlib
import json
import sys
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta

import numpy as np
import polars as pl

from src import indices, markets
from src.binance import get
from src.data import DATA

ROOT = DATA / "flows"
FROZEN = ("2026-12-25", "dab9dd963db4276745a16b215796161797b00b6934042d14eb146598c314c38e")
HOLDOUT_END = date(2026, 5, 31)  # inclusive, as in src.markets: later dates are served to nobody

CBOE = "https://cdn.cboe.com"
OLD = CBOE + "/resources/futures/archive/volume-and-price/CFE_{}{:02d}_VX.csv"  # to 2013
NEW = CBOE + "/data/us/futures/market_statistics/historical_data/VX/VX_{}.csv"  # from 2013
VIX = CBOE + "/api/global/us_indices/daily_prices/VIX_History.csv"
FIRST, LAST = 2006, 2026  # expiry years: 2004 and 2005 lack eight contracts
# Until this date futures were quoted at ten times the index
RESCALED = date(2007, 3, 26)
VX_COLUMNS = {
    "Open": "open", "High": "high", "Low": "low", "Close": "close", "Settle": "settle",
    "Total Volume": "volume", "Open Interest": "open_interest",
}  # fmt: skip

# One-way costs (DATA §10): half of the quoted spread, plus a commission of about 2.3 USD a lot.
# Stocks: one tick of the E-mini at the lowest index level of each period, from the year given.
STOCK_BP = {1997: 2.5, 2013: 1.2}
BOND_BP = 1.5  # of the notional of the 10-year par bond, in the note or in its future
VIX_POINTS = {2006: 0.0525, 2012: 0.0275}  # index points; one VIX futures point is 1,000 USD
ROLLS = 4  # a year, for the stock and the bond future: each closes one contract and opens the next


def one_way(table: dict[int, float], day: date) -> float:
    """The cost in force on a date. Before the first year of the table there is none."""
    return table[max(y for y in table if y <= day.year)]


def scheduled(year: int, month: int) -> date:
    """Settlement date of a monthly contract: 30 days before the third Friday of the next month."""
    first = date(year + month // 12, month % 12 + 1, 1)
    return first + timedelta((4 - first.weekday()) % 7 + 14 - 30)


def parse(name: str, raw: bytes) -> pl.DataFrame:
    """A published file -> date and values. Futures in index points; zeros, no price, are null."""
    if name == "DGS10":
        return indices.parse_fred(raw)
    lines = raw.decode("utf-8-sig").splitlines()
    start = next(i for i, x in enumerate(lines) if x.startswith(("Trade Date,", "DATE,")))
    head = lines[start].split(",")
    # some rows carry a trailing comma
    rows = [dict(zip(head, x.split(","), strict=False)) for x in lines[start + 1 :] if x.strip()]
    df = pl.DataFrame(rows, schema=dict.fromkeys(head, pl.String))
    day = pl.col(head[0])
    df = df.with_columns(
        date=pl.coalesce(day.str.to_date(f, strict=False) for f in ("%m/%d/%Y", "%Y-%m-%d"))
    )
    if df["date"].null_count():
        raise ValueError(f"{name}: a row has no date")
    if name == "VIX":
        return df.select("date", vix=pl.col("CLOSE").cast(pl.Float64))
    value = [pl.col(k).cast(pl.Float64).alias(v) for k, v in VX_COLUMNS.items()]
    scale = pl.when(pl.col("date") < RESCALED).then(10.0).otherwise(1.0)
    prices = ["open", "high", "low", "close", "settle"]
    return (
        df.select("date", *value)
        .with_columns((pl.col(prices) / scale).replace(0.0, None))
        .with_columns(expiry=pl.lit(datetime.strptime(name[3:], "%Y-%m").date()))
    )


def fetch_contract(year: int, month: int) -> tuple[str, bytes]:
    """The file of one contract. The settlement date moves by a day around some holidays."""
    urls = [NEW.format(scheduled(year, month) + timedelta(k)) for k in (0, -1, 1)]
    if year <= 2013:
        urls = [OLD.format("FGHJKMNQUVXZ"[month - 1], year % 100), *urls]
    for url in urls:
        try:
            return url, get(url)
        except urllib.error.HTTPError as e:
            if e.code not in (403, 404):  # the bucket answers 403 for a file it does not have
                raise
    raise FileNotFoundError(f"no file for the contract of {year}-{month:02d}")


def download() -> None:
    out = ROOT / datetime.now(UTC).date().isoformat()
    if out.exists():
        raise FileExistsError(f"{out} exists, and snapshots are never overwritten")
    sources = {"DGS10": indices.FRED.format("DGS10"), "VIX": VIX}
    raws = {name: get(url) for name, url in sources.items()}
    contracts = [(y, m) for y in range(FIRST, LAST + 1) for m in range(1, 13)]
    with ThreadPoolExecutor(4) as pool:
        for (y, m), (url, raw) in zip(
            contracts, pool.map(lambda c: fetch_contract(*c), contracts), strict=True
        ):
            sources[f"VX_{y}-{m:02d}"], raws[f"VX_{y}-{m:02d}"] = url, raw
    indices.store(out, sources, raws, parse)
    print(out, "manifest", hashlib.sha256((out / "manifest.json").read_bytes()).hexdigest())


def _load() -> dict[str, pl.DataFrame]:
    """The daily series, every date. Unguarded: only load() and quality() call it.

    `vx` has one row per contract and session. `expiry` is the last date of the contract's file,
    its final settlement: the calendar is published before a contract is listed.
    """
    raws = indices.verified(ROOT / FROZEN[0], FROZEN[1])
    parts = [parse(n, r) for n, r in raws.items() if n.startswith("VX_")]
    vx = pl.concat(p.with_columns(expiry=pl.lit(p["date"].max())) for p in parts)
    return {
        "us": indices._read(indices.US),
        "dgs10": parse("DGS10", raws["DGS10"]).rename({"value": "yield"}),
        "vix": parse("VIX", raws["VIX"]),
        "vx": vx.sort("date", "expiry"),
    }


def load(unseal_for: str | None = None) -> dict[str, pl.DataFrame | pl.LazyFrame]:
    """Every series of the portfolio up to 17 February 2023: the only read for research.

    `spx` holds the minutes of the S&P 500 since 2011, to check fills around the close.
    `unseal_for` adds August 2023 to May 2026 to all of them in one access, the one that
    src.markets logs and refuses to repeat.
    """
    spx = markets.scan(["SPXUSD"], unseal_for)  # logs or refuses before anything else is read
    day = pl.col("date")
    served = day < markets.RESEARCH_END.date()
    if unseal_for is not None:
        served |= day.is_between(markets.HOLDOUT_START.date(), HOLDOUT_END)
    return {k: v.filter(served) for k, v in _load().items()} | {"spx": spx}


def undone(df: pl.DataFrame, column: str, size: float) -> int:
    """Moves over `size`, as a fraction, that the next session takes back: likely misprints."""
    move = pl.col(column).log().diff()
    return df.filter(move.abs() > size, (move + move.shift(-1)).abs() < move.abs() / 5).height


def quality() -> dict:
    """Structure on every date, sealed ones included (PROTOCOL §3). Counts, never returns."""
    data = _load()
    sessions = data["us"].select("date")
    end = min(HOLDOUT_END, sessions["date"].max())
    sessions = sessions.filter(pl.col("date") <= end)
    vx = data["vx"].filter(pl.col("date") <= end)
    since = sessions.filter(pl.col("date") >= date(FIRST, 1, 1))
    left = np.busday_count(vx["date"].to_numpy(), vx["expiry"].to_numpy())
    # the contract the published strategy trades: the first with ten business days to go
    front = (
        vx.with_columns(left=pl.Series(left))
        .filter(pl.col("left") >= 10, pl.col("date") >= date(FIRST, 1, 1))
        .group_by("date", maintain_order=True)
        .first()
    )
    traded = front.filter(pl.col("volume") >= 100)
    outside = pl.max_horizontal(pl.col("settle") / pl.col("high"), pl.col("low") / pl.col("settle"))
    year = pl.col("date").dt.year().alias("year")
    bonds = data["dgs10"].drop_nulls().filter(pl.col("date").is_between(date(1997, 1, 1), end))
    stocks = sessions.filter(pl.col("date") >= date(1997, 1, 1))
    return {
        "vx": {
            "contracts": data["vx"]["expiry"].n_unique(),
            "rows": vx.height,
            "duplicates": vx.height - vx.select("date", "expiry").n_unique(),
            "sessions": since.height,
            "sessions_absent": since.join(vx, on="date", how="anti").height,
            "days_without_us_session": vx.join(sessions, on="date", how="anti")["date"].unique(),
            "rows_without_settlement": vx["settle"].null_count(),
            "front_sessions": front.height,
            "front_without_settlement": front["settle"].null_count(),
            "front_days_without_volume": front.filter(pl.col("volume") == 0).height,
            "front_settled_outside_range": traded.filter(outside > 1 + 1e-9).height,
            "front_settled_1pct_outside": traded.filter(outside > 1.01).height,
            "front_median_volume": dict(front.group_by(year).agg(pl.col("volume").median())
                                        .sort("year").rows()),
            "undone_over_10pct": sum(undone(c, "settle", 0.1) for _, c in vx.group_by("expiry")),
        },
        "vix": {
            "sessions_absent": since.join(data["vix"], on="date", how="anti").height,
            "undone_over_30pct": undone(data["vix"].join(since, on="date"), "vix", 0.3),
        },
        "dgs10": {
            "sessions_since_1997": stocks.height,
            "sessions_without_yield": stocks.join(bonds, on="date", how="anti").height,
            "yields_without_session": bonds.join(sessions, on="date", how="anti").height,
            "undone_over_5pct": undone(bonds, "yield", 0.05),
        },
    }  # fmt: skip


def main() -> None:
    if sys.argv[1:] == ["download"]:
        download()
    elif sys.argv[1:] == ["quality"]:
        print(json.dumps(quality(), indent=1, default=str))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
