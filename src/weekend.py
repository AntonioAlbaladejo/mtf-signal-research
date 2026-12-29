"""US stock perpetuals while the stock market is closed: ingestion, seal, rule, costs (DATA §13).

    uv run python -m src.weekend download    # a dated snapshot of Binance and Hyperliquid, 25 min
    uv run python -m src.weekend quality     # counts, prices of both venues; no gain is read
    uv run python -m src.weekend book        # one sample of Hyperliquid's order books, appended
    uv run python -m src.weekend reservoir   # its order books at 41 closures, a dated copy, 5 min
    uv run python -m src.weekend costs       # what an order paid on them at each closure, 5 s

Output: data/weekend/<YYYY-MM-DD>/ with 5-minute bars of traded and mark prices and funding from
Binance, Hyperliquid's listings and hourly candles, and manifest.json with a hash of each file. The
order books are a second copy: Hydromancer Reservoir (hydromancer.xyz), CC BY 4.0.
"""

import hashlib
import json
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from functools import partial
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import polars as pl

from src import binance
from src.data import DATA
from src.registry import unseal

ROOT = DATA / "weekend"
FROZEN = ("2026-12-25", "95ddb5038d1a0dcb3dc98080ad68ecaa1524699f9cdf8f7b9b2df87893b68d8f")
BOOKS = ("2026-12-29", "a51a80dc7776f5257c0f33c337f9e50db9b433fc508b668e55fd1d00116f30df")
RESERVOIR = "https://huggingface.co/{}datasets/Hydromancer/hyperliquid-reservoir/{}/main/{}"
NY = ZoneInfo("America/New_York")
INFO = "https://fapi.binance.com/fapi/v1/exchangeInfo"
HYPERLIQUID = "https://api.hyperliquid.xyz/info"
BARS, MARK, FUNDING = "klines/5m", "markPriceKlines/5m", "fundingRate"

# Sealed from the first close of the weekend of 2 October 2026 (PROTOCOL §11)
HOLDOUT_START = datetime(2026, 10, 2, 20, tzinfo=NY).astimezone(UTC)
SNAPSHOT_END = date(2026, 11, 30)  # the last monthly archive

# Weekdays on which US stocks do not trade, from the exchange's calendar
HOLIDAYS = {
    date(2025, 12, 25), date(2026, 1, 1), date(2026, 1, 19),
    date(2026, 2, 16), date(2026, 4, 3), date(2026, 5, 25), date(2026, 6, 19), date(2026, 7, 3),
    date(2026, 9, 7), date(2026, 11, 26), date(2026, 12, 25), date(2027, 1, 1),
}  # fmt: skip
EARLY = {
    date(2025, 12, 24),
    date(2026, 11, 27),
    date(2026, 12, 24),
}  # after-hours trading ends at 17:00

# First session of stocks whose contract is older than the stock: before it there is no real price
IPO = {
    "CBRS": date(2026, 5, 14), "SPCX": date(2026, 6, 12), "SKHY": date(2026, 7, 10),
    "ANT": date(2026, 11, 19),
}  # fmt: skip
# Contracts whose real price does not return on Sunday at 20:05: from 21:15, or on Monday at 4:00
LATE = set("USAR KORU SOXL SOXS URNM DKNG BX ZM EBAY BOT SHAZ LYTE TWST MELI".split())

CAP, MIN_NAMES = 0.05, 10


def ask(body: dict) -> list | dict:
    """Hyperliquid's public API, waiting when its rate limit answers."""
    request = urllib.request.Request(
        HYPERLIQUID, json.dumps(body).encode(), {"Content-Type": "application/json"}
    )
    for i in range(8):
        try:
            with urllib.request.urlopen(request, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code != 429 or i == 7:
                raise
        time.sleep(10)
    raise AssertionError("unreachable")


def candles(coin: str, interval: str) -> pl.DataFrame:
    """The last 5,000 candles of a coin; `time` is the close."""
    span = {"startTime": 0, "endTime": int(time.time() * 1000)}
    rows = ask({"type": "candleSnapshot", "req": {"coin": coin, "interval": interval, **span}})
    return pl.DataFrame(
        [(r["t"], float(r["c"]), float(r["v"])) for r in rows],
        {"t": pl.Int64, "close": pl.Float64, "volume": pl.Float64},
        orient="row",
    ).select(
        "close",
        "volume",
        time=binance.to_utc("t").dt.offset_by(interval),
        symbol=pl.lit(coin.removeprefix("xyz:")),
    )


def fetch(out: Path, dataset: str, symbol: str, month: str) -> None:
    path = out / dataset / symbol / f"{month}.parquet"
    if not path.exists():
        directory, tag = binance.remote(dataset, symbol)
        raw = binance.verified(f"{directory}{symbol}-{tag}-{month}.zip")
        binance.write(path, binance.parse(dataset, symbol, raw))


def download() -> None:
    """An interrupted download resumes on the same day; a finished one is never touched."""
    out = ROOT / datetime.now(UTC).date().isoformat()
    if (out / "manifest.json").exists():
        raise FileExistsError(f"{out} is complete, and snapshots are never overwritten")
    out.mkdir(parents=True, exist_ok=True)
    info = json.loads(binance.get(INFO))["symbols"]
    stocks = [
        s
        for s in info
        if (s["contractType"], s["underlyingType"], s["quoteAsset"])
        == ("TRADIFI_PERPETUAL", "EQUITY", "USDT")
    ]
    # settled contracts keep their archive but would leave this list: none has so far
    known = {s["symbol"] for s in info}
    archived = [p.split("/")[-2] for p in binance.list_s3(binance.PREFIX + "klines/", "/")]
    (out / "binance.json").write_text(
        json.dumps({"stocks": stocks, "unlisted": sorted(set(archived) - known)})
    )
    names = [s["symbol"] for s in stocks if s["symbol"] in archived]
    meta, _ = ask({"type": "metaAndAssetCtxs", "dex": "xyz"})
    bases = {s["baseAsset"] for s in stocks}
    traded = [n for a in meta["universe"] if (n := a["name"].removeprefix("xyz:")) in bases]
    with ThreadPoolExecutor(4) as ex:
        for dataset in (BARS, FUNDING, MARK):
            if dataset == MARK:  # only checks the prices of what can be held
                names = [n for n in names if n.removesuffix("USDT") in traded]
            listed = list(ex.map(partial(binance.months, dataset), names))
            tasks = [(s, m) for s, ms in zip(names, listed, strict=True) for m in ms]
            print(dataset, len(tasks), "files", flush=True)
            list(ex.map(lambda t, d=dataset: fetch(out, d, *t), tasks))
    first, hourly = {}, []
    for name in traded:
        first[name] = candles(f"xyz:{name}", "1d")["time"].min() - timedelta(days=1)
        hourly.append(candles(f"xyz:{name}", "1h"))
    binance.write(out / "hyperliquid.parquet", pl.concat(hourly))
    listing = {"meta": meta, "first": first}
    (out / "hyperliquid.json").write_text(json.dumps(listing, default=str))
    freeze(out)


def freeze(out: Path) -> None:
    files = sorted(p for p in out.rglob("*") if p.is_file())
    hashes = {str(p.relative_to(out)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    (out / "manifest.json").write_text(json.dumps(hashes, indent=1))
    print(out, "manifest", hashlib.sha256((out / "manifest.json").read_bytes()).hexdigest())


def frozen(out: Path, digest: str) -> Path:
    if hashlib.sha256((out / "manifest.json").read_bytes()).hexdigest() != digest:
        raise ValueError(f"{out} is not the frozen snapshot")
    return out


SIZES = (1_000, 5_000, 20_000)  # USD


def fill(levels: list[dict], mid: float, size: float) -> float | None:
    """Average distance from the mid paid by a market order, in basis points; null if too thin."""
    left, paid = size, 0.0
    for q in levels:
        part = min(left, float(q["px"]) * float(q["sz"]))
        paid += part * abs(float(q["px"]) / mid - 1)
        left -= part
        if left <= 0:
            return 1e4 * paid / size
    return None


def book() -> None:
    """Append what a market order pays now in each stock perpetual, the mean of both sides."""
    known = json.loads((ROOT / FROZEN[0] / "hyperliquid.json").read_text())["first"]
    with open(ROOT / "books.jsonl", "a") as f:
        for name in known:
            b = ask({"type": "l2Book", "coin": f"xyz:{name}"})
            bids, asks = b["levels"]
            if not bids or not asks:
                continue
            mid = (float(bids[0]["px"]) + float(asks[0]["px"])) / 2
            cost = {}
            for size in SIZES:
                sides = [fill(side, mid, size) for side in (bids, asks)]
                cost[str(size)] = None if None in sides else sum(sides) / 2
            f.write(json.dumps({"time": b["time"], "name": name, "mid": mid, **cost}) + "\n")
            time.sleep(0.15)


def closures(first: date, last: date) -> list[dict[str, datetime]]:
    """The four instants of each closure of three days or more whose last session is in the range.

    `ref`: the last real price, at 20:00 in New York. The real price returns at 20:05 on the eve of
    the next session, a Sunday unless Monday is a holiday. On that day: `signal`, `entry`, `exit`.
    """

    def trades(d: date) -> bool:
        return d.weekday() < 5 and d not in HOLIDAYS

    def at(d: date, hour: int) -> datetime:
        return datetime(d.year, d.month, d.day, hour, tzinfo=NY).astimezone(UTC)

    out = []
    days = (first + timedelta(days=i) for i in range((last - first).days + 1))
    for d in filter(trades, days):
        after = d + timedelta(days=1)
        while not trades(after):
            after += timedelta(days=1)
        if (after - d).days >= 3:
            eve = after - timedelta(days=1)
            out.append(
                {"ref": at(d, 17 if d in EARLY else 20)}
                | {"signal": at(eve, 16), "entry": at(eve, 17), "exit": at(eve, 21)}
            )
    return out


def windows(c: dict[str, datetime]) -> dict[str, datetime]:
    """Where each five minutes of order books begin: the four prices of a closure, and the spread
    just before and after the hour at which the real price returns."""
    five = timedelta(minutes=5)
    back = c["entry"] + timedelta(hours=3)
    return {
        "ref": c["ref"] - five,
        "signal": c["signal"] - five,
        "entry": c["entry"],
        "exit": c["exit"],
        "closed": back - five,
        "open": back + 2 * five,
    }


def published(folder: str) -> dict[date, str]:
    """The hash of each daily file of a folder of the public archive."""
    listing = json.loads(binance.get(RESERVOIR.format("api/", "tree", folder)))
    return {date.fromisoformat(f["path"][-18:-8]): f["lfs"]["oid"] for f in listing}


def daily(folder: str, d: date, digest: str) -> bytes:
    raw = binance.get(f"{RESERVOIR.format('', 'resolve', folder)}/{folder}_{d}.parquet")
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f"{folder} {d}: not the published file")
    return raw


def reservoir() -> None:
    """Keep the five-minute windows of each closure from the daily files, 55 MB each.

    Interrupted, it resumes on the same day. Nothing of the sealed period is asked for.
    """
    out = ROOT / datetime.now(UTC).date().isoformat()
    if (out / "manifest.json").exists():
        raise FileExistsError(f"{out} is complete, and snapshots are never overwritten")
    out.mkdir(parents=True, exist_ok=True)
    names = json.loads((ROOT / FROZEN[0] / "hyperliquid.json").read_text())["first"]
    starts: dict[date, list[datetime]] = {}
    for c in closures(date(2025, 12, 19), date(2026, 9, 25)):
        for t in windows(c).values():
            starts.setdefault(t.date(), []).append(t)
    assert max(starts) < HOLDOUT_START.date()
    digests = published("orderbooks_perps")
    (out / "source.json").write_text(json.dumps({f"{d}": digests[d] for d in starts}))

    def day(d: date) -> None:
        path = out / f"{d}.parquet"
        if path.exists():
            return
        raw = daily("orderbooks_perps", d, digests[d])
        inside = pl.any_horizontal(
            pl.col("time").is_between(t, t + timedelta(minutes=5), "left") for t in starts[d]
        )
        coins = [f"xyz:{n}" for n in names]
        b = (
            pl.scan_parquet(raw)
            .filter(pl.col("coin").is_in(coins))
            .select("time", "bids", "asks", symbol=pl.col("coin").str.strip_prefix("xyz:"))
            .with_columns(pl.col("time").dt.replace_time_zone("UTC").dt.cast_time_unit("ms"))
            .filter(inside)
            .collect(engine="streaming")
        )
        binance.write(path, b.sort("symbol", "time"))
        print(d, b.height, flush=True)

    with ThreadPoolExecutor(3) as ex:
        list(ex.map(day, sorted(starts)))
    freeze(out)


def _load(served: pl.Expr) -> dict[str, pl.LazyFrame]:
    """Unguarded: only load() and quality() call it."""
    out = frozen(ROOT / FROZEN[0], FROZEN[1])
    paths = {"bars": BARS, "mark": MARK, "funding": FUNDING}
    lf = {k: pl.scan_parquet(sorted((out / p).glob("*/*.parquet"))) for k, p in paths.items()}
    lf["hyperliquid"] = pl.scan_parquet(out / "hyperliquid.parquet")
    # the archive joins contracts that shared a ticker: some were coins, years before the stock
    stocks = json.loads((out / "binance.json").read_text())["stocks"]
    listed = pl.LazyFrame(
        [(s["symbol"], s["onboardDate"]) for s in stocks],
        {"symbol": pl.String, "onboard": pl.Int64},
        orient="row",
    ).with_columns(onboard=binance.to_utc("onboard"))
    for k in paths:
        lf[k] = lf[k].join(listed, on="symbol").filter(pl.col("time") > pl.col("onboard"))
        lf[k] = lf[k].drop("onboard")
    symbol = pl.col("symbol").str.strip_suffix("USDT")
    return {k: v.with_columns(symbol=symbol).filter(served) for k, v in lf.items()}


def load(unseal_for: str | None = None) -> dict[str, pl.LazyFrame]:
    """Bars, mark prices, funding and Hyperliquid's hourly candles: the only read for research.

    Up to 2 October 2026 at 20:00 in New York. `unseal_for` adds what follows, once per family.
    """
    if unseal_for is None:
        return _load(pl.col("time") < HOLDOUT_START)
    unseal(unseal_for, "stock perpetuals at weekends", sample="weekend")
    return _load(pl.lit(True))


def pictures(books: pl.DataFrame, size: float = SIZES[1]) -> pl.DataFrame:
    """The middle price of each order book, and what a market order of `size` USD pays on it in
    basis points, the mean of both sides; null if it does not fit."""
    rows = []
    for name, at, bids, asks in books.select("symbol", "time", "bids", "asks").iter_rows():
        if not bids or not asks:
            continue
        mid = (float(bids[0]["px"]) + float(asks[0]["px"])) / 2
        sides = [fill(side, mid, size) for side in (bids, asks)]
        spread = 1e4 * (float(asks[0]["px"]) - float(bids[0]["px"])) / mid
        rows.append((name, at, mid, spread, None if None in sides else sum(sides) / 2))
    schema = {"symbol": pl.String, "time": pl.Datetime("ms", "UTC"), "mid": pl.Float64}
    return pl.DataFrame(rows, schema | {"spread": pl.Float64, "cost": pl.Float64}, orient="row")


def books() -> pl.DataFrame:
    """The pictures of the order books kept at the 41 closures of the research period."""
    lf = pl.scan_parquet(sorted(frozen(ROOT / BOOKS[0], BOOKS[1]).glob("*.parquet")))
    return pictures(lf.filter(pl.col("time") < HOLDOUT_START).collect())


def middles(p: pl.DataFrame) -> pl.LazyFrame:
    """The mean of the pictures of five minutes in the shape of a bar, for panel()."""
    five = timedelta(minutes=5)
    g = p.group_by("symbol", time=pl.col("time").dt.truncate("5m") + five)
    return g.agg(quote_volume=pl.col("mid").mean(), volume=pl.lit(1.0)).lazy()


def slippage(p: pl.DataFrame, weekends: list[dict]) -> pl.DataFrame:
    """One-way cost of an order in each stock and closure: the mean of its entry and its exit. An
    order that does not fit pays the highest cost measured in that closure, in any stock."""
    out = []
    for c in weekends:
        at = [pl.col("time").is_between(c[k], c[k] + timedelta(minutes=5), "left")
              for k in ("entry", "exit")]  # fmt: skip
        own = p.with_columns(at=pl.when(at[0]).then(0).when(at[1]).then(1)).drop_nulls("at")
        own = own.with_columns(pl.col("cost").fill_null(pl.col("cost").max()))
        by = own.group_by("symbol", "at").agg(pl.col("cost").mean())
        by = by.group_by("symbol").agg(pl.col("cost").mean())
        out.append(by.with_columns(ref=pl.lit(c["ref"]).cast(pl.Datetime("ms", "UTC"))))
    return pl.concat(out).sort("ref", "symbol")


def eligible() -> pl.DataFrame:
    """Stocks that can be traded on Hyperliquid at the reduced fee, and the first `ref` allowed.

    Listed there for a full day, with a real price before the closure and again by 20:05.
    """
    listing = json.loads((ROOT / FROZEN[0] / "hyperliquid.json").read_text())
    rows = []
    for a in listing["meta"]["universe"]:
        name = a["name"].removeprefix("xyz:")
        if name in listing["first"] and a.get("growthMode") == "enabled" and name not in LATE:
            start = datetime.fromisoformat(listing["first"][name]) + timedelta(days=1)
            if name in IPO:
                ipo = datetime.combine(IPO[name], datetime.min.time(), UTC)
                start = max(start, ipo)
            rows.append((name, start))
    return pl.DataFrame(
        rows, {"symbol": pl.String, "since": pl.Datetime("ms", "UTC")}, orient="row"
    )


def panel(bars: pl.LazyFrame, names: pl.DataFrame, weekends: list[dict]) -> pl.DataFrame:
    """One row per closure and stock with its four prices.

    Each price is the average traded in five minutes, which mixes buys and sells: the five that end
    at `ref` and at `signal`, and the five that begin at `entry` and at `exit`. A stock without
    trades in one of the first two is not held. An order waits for the first five minutes that have
    trades, and its price is null if there are none: dropping the stock would use later data.
    """
    w = pl.DataFrame(weekends, schema=dict.fromkeys(weekends[0], pl.Datetime("ms", "UTC")))
    span = pl.any_horizontal(
        pl.col("time").is_between(r["ref"], r["exit"] + timedelta(hours=12)) for r in weekends
    )
    b = (
        bars.filter(span, pl.col("volume") > 0, pl.col("symbol").is_in(names["symbol"].to_list()))
        .select("symbol", "time", p=pl.col("quote_volume") / pl.col("volume"))
        .collect()
        .sort("time")
    )
    out = w.join(names, how="cross").filter(pl.col("since") <= pl.col("ref")).drop("since")
    for k in ("ref", "signal"):
        out = out.join(b.rename({"time": k, "p": f"p_{k}"}), on=["symbol", k])
    for k in ("entry", "exit"):
        at = b.select("symbol", (pl.col("time") - timedelta(minutes=5)).alias(k), p="p")
        out = out.sort(k).join_asof(
            at.rename({"p": f"p_{k}"}),
            on=k,
            by="symbol",
            strategy="forward",
            tolerance="12h",
            check_sortedness=False,
        )
    return out.sort("ref", "symbol")


def positions(ref: np.ndarray, signal: np.ndarray) -> np.ndarray:
    """Weights against each move relative to the median, capped; longs equal shorts, they add to 1.

    All zero when fewer than MIN_NAMES stocks have a price.
    """
    if len(ref) < MIN_NAMES:
        return np.zeros(len(ref))
    move = np.log(signal / ref)
    move = np.clip(move - np.median(move), -CAP, CAP)
    move -= move.mean()
    return -move / np.abs(move).sum()


def bounce(rows: pl.DataFrame, mark: pl.DataFrame) -> float:
    """Gain in basis points per closure that the entry price could fake, if all its distance from
    the mark price were an error undone by the exit. Nothing after the entry is read."""
    at = mark.select("symbol", entry=pl.col("time") - timedelta(minutes=5), m="mid")
    held = rows.join(at, on=["symbol", "entry"])
    gains = []
    for _, g in held.group_by("ref"):
        w = positions(g["p_ref"].to_numpy(), g["p_signal"].to_numpy())
        if w.any():
            gains.append(-(w * np.log(g["p_entry"].to_numpy() / g["m"].to_numpy())).sum())
    return round(1e4 * float(np.mean(gains)), 3)


def quality() -> dict:
    """Counts and prices of the research period; never what follows a move."""
    data, names = load(), eligible()
    weekends = closures(date(2026, 2, 6), date(2026, 9, 25))
    rows = panel(data["bars"], names, weekends)
    bars = data["bars"].select("symbol", "time", "volume", "close").collect().sort("symbol", "time")
    step = bars.select(pl.col("time").diff().over("symbol").dt.total_minutes()).to_series()
    counts = rows.group_by("ref", maintain_order=True).agg(
        pl.len(), late=(pl.col("p_exit").is_null()).sum()
    )
    eligible_at = [names.filter(pl.col("since") <= c["ref"]).height for c in weekends]
    listing = json.loads((ROOT / FROZEN[0] / "binance.json").read_text())
    out = {
        "stocks_on_binance": len(listing["stocks"]),
        "archived_but_not_listed": len(listing["unlisted"]),
        "listed_on_hyperliquid": data["hyperliquid"].select("symbol").unique().collect().height,
        "eligible": names.height,
        "bars": bars.height,
        "duplicates": bars.height - bars.n_unique(["symbol", "time"]),
        "gaps": int((step > 5).sum()),
        "without_trades": round((bars["volume"] == 0).mean(), 4),
        "moves_over_15pct": rows.filter((pl.col("p_signal") / pl.col("p_ref")).log().abs() > 0.15)
        .select(pl.col("ref").dt.date().cast(pl.String), "symbol")
        .rows(),
        "closures": [
            (str(r["ref"].date()), n, r["len"], r["late"])
            for r in counts.iter_rows(named=True)
            for n, c in zip(eligible_at, weekends, strict=True)
            if c["ref"] == r["ref"]
        ],
    }
    # the same moves on both venues, from the last trade of each hour
    hl = data["hyperliquid"].filter(pl.col("volume") > 0).select("symbol", "time", hl="close")
    both = bars.filter(pl.col("volume") > 0).join(hl.collect(), on=["symbol", "time"])
    w = pl.DataFrame(weekends, schema=dict.fromkeys(weekends[0], pl.Datetime("ms", "UTC")))
    held = w.join(names, how="cross").filter(pl.col("since") <= pl.col("ref"))
    for k in ("ref", "signal", "entry", "exit"):
        at = both.select(
            "symbol", pl.col("time").alias(k), b=pl.col("close").log(), h=pl.col("hl").log()
        )
        held = held.join(at.rename({"b": f"b_{k}", "h": f"h_{k}"}), on=["symbol", k])
    out["both_venues_rows"] = held.height
    for a, b in (("ref", "signal"), ("entry", "exit")):
        d = held.select(
            x=pl.col(f"b_{b}") - pl.col(f"b_{a}"), y=pl.col(f"h_{b}") - pl.col(f"h_{a}")
        )
        gap = 1e4 * (d["x"] - d["y"])
        out[f"{a}_to_{b}"] = {
            "correlation": round(d.select(pl.corr("x", "y")).item(), 3),
            "median_abs_move_bp": round(1e4 * d["x"].abs().median(), 1),
            "median_abs_gap_bp": round(gap.abs().median(), 1),
            "p95_abs_gap_bp": round(gap.abs().quantile(0.95), 1),
        }
    held = held.with_columns(gap=1e4 * (pl.col("b_signal") - pl.col("h_signal")))
    level = held["gap"]
    out["level_gap_at_signal_bp"] = (round(level.median(), 1), round(level.abs().quantile(0.95), 1))
    by_stock = held.group_by("symbol").agg(pl.col("gap").median())["gap"].abs()
    out["level_gap_worst_stock_bp"] = round(by_stock.max(), 1)
    mark = data["mark"].select("symbol", "time", mid=(pl.col("open") + pl.col("close")) / 2)
    mark = mark.collect()
    out["bounce_bp_five_minute_average"] = bounce(rows, mark)
    last = bars.filter(pl.col("volume") > 0).select("symbol", "time", p="close")
    single = rows.drop("p_signal", "p_entry")
    for k, shift in (("signal", 0), ("entry", 5)):
        at = last.select("symbol", (pl.col("time") - timedelta(minutes=shift)).alias(k), "p")
        single = single.join(at.rename({"p": f"p_{k}"}), on=["symbol", k])
    out["bounce_bp_last_trade"] = bounce(single, mark)
    return out


def costs() -> pl.DataFrame:
    """What an order paid in the books of each closure, at its entry and its exit."""
    raw = pl.scan_parquet(sorted(frozen(ROOT / BOOKS[0], BOOKS[1]).glob("*.parquet"))).collect()
    names = eligible()
    sizes = {size: pictures(raw, size) for size in SIZES[:2]}
    rows = []
    for c in closures(date(2025, 12, 19), date(2026, 9, 25)):
        listed = names.filter(pl.col("since") <= c["ref"])["symbol"].to_list()
        row = {"closure": str(c["ref"].date()), "stocks": len(listed)}
        for size, p in sizes.items():
            at = pl.any_horizontal(
                pl.col("time").is_between(c[k], c[k] + timedelta(minutes=5), "left")
                for k in ("entry", "exit")
            )
            cost = p.filter(at, pl.col("symbol").is_in(listed))["cost"]
            row[f"median_bp_{size}"] = cost.median()
            row[f"does_not_fit_{size}"] = cost.is_null().mean()
        rows.append(row)
    return pl.DataFrame(rows)


def main() -> None:
    if sys.argv[1:] == ["download"]:
        download()
    elif sys.argv[1:] == ["quality"]:
        print(json.dumps(quality(), indent=1, default=str))
    elif sys.argv[1:] == ["book"]:
        book()
    elif sys.argv[1:] == ["reservoir"]:
        reservoir()
    elif sys.argv[1:] == ["costs"]:
        with pl.Config(tbl_rows=-1, tbl_cols=-1, float_precision=2):
            print(costs())
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
