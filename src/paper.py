"""Paper trading on live public prices (docs/PAPER.md), without orders: the random control book and
H8, a rejected strategy under observation only (§8).

    uv run python -m src.paper update          # one observation per UTC day; repeating is a no-op
    uv run python -m src.paper status          # the accounts so far, their gaps and drawdown limits
    uv run python -m src.paper reference       # the control's limits from random books, logged
    uv run python -m src.paper reference-h8    # H8's limits from its own returns, logged

Each portfolio's log is its only state. Each run appends one line with what it saw, and the account
is always recomputed from all of them with `backtest.book`. Unlike the rest of data/, the logs
cannot be regenerated.
"""

import argparse
import fcntl
import json
import math
import os
import sys
import time
import traceback
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode

import numpy as np
import polars as pl

from src import costs, registry
from src.backtest import book
from src.binance import get
from src.carry import (
    COMPONENTS,
    DAY,
    EPOCH,
    HL_COSTS,
    MS,
    WEEK,
    ar_scores,
    candidates,
    listed,
    load,
    rebalances,
    returns,
    sides,
)  # fmt: skip
from src.data import DATA, FORWARD
from src.stats import max_drawdown
from src.universe import crypto_only, monthly_top

LOG = DATA / "paper" / "control.jsonl"  # the other portfolios' logs are beside it
PORTFOLIOS = ["control", "h8"]  # in the order in which they are updated
HYPERLIQUID = "https://api.hyperliquid.xyz/info"
BINANCE = "https://fapi.binance.com/fapi/v1/"
ORIGIN = datetime(2026, 12, 17, tzinfo=UTC)  # the rebalance at which the scores start
SEED, RHO = 0, 0.672  # RHO: calibrated by carry.calibrate, logged with H6.random_books
HOUR = timedelta(hours=1)
UTC_MS = pl.Datetime("ms", "UTC")
REVIEWS = range(30, 361, 30)  # days since the start at which the drawdown is read
PATHS, FALSE_STOPS = 2000, 0.05  # reference books; share of them that may cross any limit


# --- public data -------------------------------------------------------------------------------


def info(kind: str, **args) -> list | dict:
    body = json.dumps({"type": kind} | args).encode()
    request = urllib.request.Request(HYPERLIQUID, body, {"Content-Type": "application/json"})
    return json.loads(get(request))


def binance(path: str, **params) -> list | dict:
    return json.loads(get(f"{BINANCE}{path}?{urlencode(params)}"))


def stamp(t: datetime) -> int:
    return (t - EPOCH) // MS


def clock() -> datetime:
    """The exchange's clock: a laptop's can be wrong after it sleeps."""
    return EPOCH + info("l2Book", coin="BTC")["time"] * MS


def quotes() -> dict[str, dict]:
    """Every Hyperliquid coin now: its mid, and half its impact spread as a fraction (null without
    a book). A delisted coin keeps its last mark price, at which positions were settled."""
    meta, contexts = info("metaAndAssetCtxs")
    out = {}
    for coin, c in zip(meta["universe"], contexts, strict=True):
        mid, impact = float(c["midPx"] or 0), c["impactPxs"]
        out[coin["name"]] = {
            "price": mid or float(c["markPx"]),
            "slip": (float(impact[1]) - float(impact[0])) / 2 / mid if mid and impact else None,
            "delisted": coin.get("isDelisted", False),
        }
    return out


def rates(coin: str, after: datetime, until: datetime) -> list[tuple[int, float]]:
    """Time in ms and rate of each funding settled in (after, until]."""
    out, start = [], stamp(after) + 1
    while True:
        page = info("fundingHistory", coin=coin, startTime=start, endTime=stamp(until))
        time.sleep((20 + len(page) / 20) / 20)  # the API allows a weight of 1,200 a minute
        out += [(r["time"], float(r["fundingRate"])) for r in page]
        if len(page) < 500:  # the page limit
            return out
        start = page[-1]["time"] + 1


def settled(coin: str, after: datetime, until: datetime) -> tuple[float, int]:
    """Sum and count of the funding rates settled in (after, until]."""
    seen = rates(coin, after, until)
    return sum(r for _, r in seen), len(seen)


def klines(symbol: str, start: datetime, end: datetime) -> pl.DataFrame:
    """Binance daily bars closed by `end`, with the columns the research code uses."""
    rows = binance("klines", symbol=symbol, interval="1d", limit=99,
                   startTime=stamp(start), endTime=stamp(end) - 1)  # fmt: skip
    keep = {0: "open_time", 1: "open", 2: "high", 3: "low", 4: "close", 5: "volume",
            7: "quote_volume"}  # fmt: skip
    data = {name: [float(r[i]) for r in rows] for i, name in keep.items()}
    schema = dict.fromkeys(keep.values(), pl.Float64)
    return pl.DataFrame(data, schema=schema).with_columns(
        pl.col("open_time").cast(pl.Int64).cast(UTC_MS), symbol=pl.lit(symbol)
    ).with_columns(time=pl.col("open_time") + DAY)  # fmt: skip


def candles(coin: str, start: datetime, end: datetime) -> pl.DataFrame:
    """Hyperliquid daily closes up to `end`, shaped like costs.hourly for costs.match: `time` is
    the start of the hour that ends at the close."""
    span = {"startTime": stamp(start - DAY), "endTime": stamp(end) - 1}
    rows = info("candleSnapshot", req={"coin": coin, "interval": "1d"} | span)
    time.sleep(1.1)  # see settled
    data = [(coin, r["t"], float(r["c"]), None) for r in rows]
    schema = {"coin": pl.String, "time": pl.Int64, "mid": pl.Float64, "impact_bps": pl.Float64}
    return pl.DataFrame(data, schema=schema, orient="row").with_columns(
        time=pl.col("time").cast(UTC_MS) + DAY - HOUR
    )


def bars(symbols: list[str], start: datetime, end: datetime) -> pl.DataFrame:
    with ThreadPoolExecutor(4) as pool:
        return pl.concat(pool.map(lambda s: klines(s, start, end), symbols))


def members(month: datetime) -> list[str]:
    """The month's top 30, most liquid first (src/universe.py), from the bars closed before it."""
    listed = binance("exchangeInfo")["symbols"]
    names = [s["symbol"] for s in listed
             if s["quoteAsset"] == "USDT" and s["status"] != "PENDING_TRADING"]  # fmt: skip
    usdt = pl.DataFrame({"symbol": names, "open_time": month})
    daily = bars(crypto_only(usdt, listed)["symbol"].to_list(), month - 30 * DAY, month)
    return monthly_top(daily, 30).filter(pl.col("month") == month).sort("rank")["symbol"].to_list()


def market(universe: list[str], due: datetime) -> tuple[pl.DataFrame, pl.DataFrame]:
    """H6's candidates at `due` (carry.candidates), from Binance bars and funding before it, and
    those bars."""
    rates = [r for s in universe
             for r in binance("fundingRate", symbol=s, limit=1000,
                              startTime=stamp(due - WEEK), endTime=stamp(due) - 1)]  # fmt: skip
    funding = pl.DataFrame({
        "symbol": [r["symbol"] for r in rates],
        "time": pl.Series([r["fundingTime"] for r in rates], dtype=pl.Int64).cast(UTC_MS),
        "funding_rate": [float(r["fundingRate"]) for r in rates],
    })  # fmt: skip
    top = pl.DataFrame({"symbol": universe}).with_columns(
        month=pl.lit(due.replace(day=1)).cast(UTC_MS), rank=pl.int_range(1, pl.len() + 1)
    )
    daily = bars(universe, max(FORWARD, due - 98 * DAY), due)
    return candidates(daily, funding, top, pl.Series([due], dtype=UTC_MS)), daily


def eligible(universe: list[str], due: datetime) -> tuple[pl.DataFrame, dict[str, str]]:
    """The control's candidates at `due`, and the Hyperliquid coins of those that have one."""
    cands, daily = market(universe, due)
    return cands, on_hyperliquid(daily, quotes())


def eligible_h8(universe: list[str], due: datetime) -> tuple[pl.DataFrame, dict[str, str]]:
    """The same for H8, whose candidates need its three signals."""
    from src import composite  # here, so that a fault in H8's code cannot stop the control

    cands, daily = market(universe, due)
    return composite.signals(cands, composite.closes(daily)), on_hyperliquid(daily, quotes())


# --- the books ---------------------------------------------------------------------------------


def score(symbol: str, due: datetime) -> float:
    """The symbol's AR(1) N(0, 1) score at a rebalance. It depends only on the seed, the symbol
    and the date, so no gap or change of universe can alter it. A symbol's score exists before it
    enters the universe, which is equivalent to drawing it then."""
    e = np.random.default_rng([SEED, zlib.crc32(symbol.encode())]).standard_normal(
        (due - ORIGIN) // WEEK + 1
    )
    s = e[0]
    for x in e[1:]:
        s = RHO * s + math.sqrt(1 - RHO**2) * x
    return float(s)


def on_hyperliquid(daily: pl.DataFrame, live: dict) -> dict[str, str]:
    """The Hyperliquid coin of each Binance symbol, accepted by costs.match on daily closes. The
    price of one moment would not do: it would drop the coins that trade apart from Binance."""
    names = {c for s in daily["symbol"].unique() for c, _ in costs.candidates(s) if c in live}
    closes = pl.concat([candles(c, daily["time"].min(), daily["time"].max()) for c in names])
    return dict(costs.match(daily, closes).select("symbol", "coin").rows())


def control_weights(cands: pl.DataFrame) -> pl.DataFrame:
    """H6's sizes, with sides from the random score."""
    scored = cands.with_columns(
        score=pl.struct("symbol", "open_time").map_elements(
            lambda r: score(r["symbol"], r["open_time"]), pl.Float64
        )
    )
    return sides(scored, "score")


def h8_weights(cands: pl.DataFrame) -> pl.DataFrame:
    from src import composite  # see eligible_h8

    return composite.weights(cands)


def target(cands: pl.DataFrame, coins: dict[str, str], name: str = "control") -> dict[str, float]:
    """The portfolio's weights per coin, from the candidates that can be traded."""
    tradable = cands.filter(pl.col("symbol").is_in(list(coins)))
    book_of = {"control": control_weights, "h8": h8_weights}[name]
    weights = {coins[s]: w for s, w in book_of(tradable).select("symbol", "weight").rows()}
    if not weights:
        raise RuntimeError("no tradable candidates at this rebalance")
    return weights


# --- the log and the account -------------------------------------------------------------------


def path(name: str) -> Path:
    return LOG.with_name(f"{name}.jsonl")


def read(name: str = "control") -> list[dict]:
    log = path(name)
    return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


def save(file: Path, log: list[dict]) -> None:
    """Replace the log whole, so that a run that dies leaves it as it was."""
    tmp = file.with_suffix(".tmp")
    with open(tmp, "w") as f:
        f.writelines(json.dumps(o) + "\n" for o in log)
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(file)


def at(observation: dict) -> datetime:
    return datetime.fromisoformat(observation["at"])


def account(log: list[dict]) -> pl.DataFrame:
    """backtest.book over the log. Each bar runs from one observation to the next, whatever its
    length; the last one is still empty and carries only the costs of trading at its open."""
    rows, targets = [], []
    for i, o in enumerate(log):
        later = log[i + 1]["quotes"] if i + 1 < len(log) else {}
        for coin, q in o["quotes"].items():
            if q["delisted"]:
                continue  # settled at the end of the previous bar
            end = later.get(coin)
            rows.append((coin, at(o), q["price"], end["price"] if end else q["price"],
                         q["slip"] is not None, end["funding"] if end else 0.0, q["slip"],
                         0.0 if end and end["delisted"] else None))  # fmt: skip
        if o["rebalance"]:
            targets += [(coin, at(o), w) for coin, w in o["rebalance"]["weights"].items()]
    f = pl.Float64
    key = {"symbol": pl.String, "open_time": UTC_MS}
    panel = key | {"open": f, "close": f, "tradable": pl.Boolean, "funding": f, "slip_open": f,
                   "slip_exit": f}  # fmt: skip
    return book(
        pl.DataFrame(rows, schema=panel, orient="row"),
        pl.DataFrame(targets, schema=key | {"weight": f}, orient="row"),
    )


def held(log: list[dict]) -> list[str]:
    if not log:
        return []
    last = pl.col("open_time") == at(log[-1])
    return account(log).filter(last, pl.col("units") != 0)["symbol"].sort().to_list()


def rebalance(
    log: list[dict], due: list[datetime], name: str
) -> tuple[dict, pl.DataFrame, dict[str, str]]:
    """The latest due rebalance before its prices are known, its candidates and their coins."""
    t, month = due[-1], due[-1].replace(day=1)
    done = [o["rebalance"] for o in log if o["rebalance"]]
    same = [r["universe"] for r in done if datetime.fromisoformat(r["due"]) >= month]
    universe = same[-1] if same else members(month)
    return {
        "due": t.isoformat(),
        "skipped": [d.isoformat() for d in due[:-1]],
        "universe": universe,
    }, *{"control": eligible, "h8": eligible_h8}[name](universe, t)


def observe(log: list[dict], now: datetime, name: str) -> dict:
    """What this run sees and trades. Nothing in it is dated before the run, except funding."""
    done = [datetime.fromisoformat(o["rebalance"]["due"]) for o in log if o["rebalance"]]
    since = done[-1] if done else now - WEEK  # the first run trades the latest due rebalance
    due = rebalances(since + MS, now + MS).to_list()
    plan, cands, names = rebalance(log, due, name) if due else (None, None, {})
    coins = held(log)
    live, now = quotes(), clock()  # prices are seen no later than their stamp
    if plan:
        names = {s: c for s, c in names.items()
                 if live[c]["slip"] is not None and not live[c]["delisted"]}  # fmt: skip
        plan["late_hours"] = round((now - due[-1]) / HOUR, 2)
        plan["excluded"] = sorted(set(plan["universe"]) - (set(names) & set(cands["symbol"])))
        plan["weights"] = target(cands, names, name)
    seen = {coin: live[coin] for coin in sorted({*coins, *(plan["weights"] if plan else ())})}
    before = at(log[-1]) if log else now
    for coin, q in seen.items():
        rate, count = settled(coin, before, now) if coin in coins else (0.0, 0)
        hours = (now - EPOCH) // HOUR - (before - EPOCH) // HOUR if coin in coins else 0
        q |= {"funding": rate, "missing_funding": 0 if q["delisted"] else max(hours - count, 0)}
    missed = [f"{before.date() + i * DAY}" for i in range(1, (now.date() - before.date()).days)]
    return {
        "at": now.isoformat(),
        "missed_days": missed,
        "code": registry._git("rev-parse", "--short", "HEAD"),
        "rebalance": plan,
        "quotes": seen,
    }  # fmt: skip


def update(name: str = "control") -> bool:
    """Record the portfolio's observation of today unless it exists. A run that dies records
    nothing, and the next one starts over with the prices of its own time."""
    file = path(name)
    file.parent.mkdir(parents=True, exist_ok=True)
    with open(file.with_suffix(".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        log, now = read(name), clock()
        if log and now.date() <= at(log[-1]).date():
            return False
        log.append(observe(log, now, name))
        account(log)  # an observation the account cannot use is not recorded
        save(file, log)
    return True


def update_all() -> list[str]:
    """Update every portfolio, the control first, each under its own lock. A failure is printed and
    does not reach the others; the names of those that failed are returned."""
    failed = []
    for name in PORTFOLIOS:
        try:
            print(f"{name}: {'recorded' if update(name) else 'already up to date'}", flush=True)
        except Exception:
            failed.append(name)
            print(f"{name}: FAILED, nothing recorded", flush=True)
            traceback.print_exc()
    return failed


# --- reading the account -----------------------------------------------------------------------


def status(log: list[dict], name: str = "control") -> dict:
    rows = account(log)
    r = returns(rows)
    days = (at(log[-1]) - at(log[0])) / DAY
    limits = [x["results"]["limits"] for x in registry.records()
              if x["hypothesis"] == f"PAPER.{name}_reference"]  # fmt: skip
    review = max((d for d in REVIEWS if d <= days), default=None)
    trades = [o["rebalance"] for o in log if o["rebalance"]]
    return {
        "from": log[0]["at"], "to": log[-1]["at"], "observations": len(log),
        "missed_days": [d for o in log for d in o["missed_days"]],
        "late_marks": sum(at(o) - at(o).replace(hour=0, minute=0, second=0, microsecond=0) > HOUR
                          for o in log),
        "rebalances": len(trades), "late_rebalances": sum(t["late_hours"] > 1 for t in trades),
        "skipped_rebalances": [d for t in trades for d in t["skipped"]],
        "missing_funding": sum(q["missing_funding"] for o in log for q in o["quotes"].values()),
        "positions": len(held(log)),
        "total": {c: float(r[c].sum()) for c in COMPONENTS},
        "max_drawdown": max_drawdown(r["net"].to_numpy()),
        "drawdown_limit": limits[-1][str(review)] if limits and review else None,
    }  # fmt: skip


def shared_limits(drawdowns: np.ndarray, share: float) -> tuple[np.ndarray, float]:
    """One limit per column (review), all at the same tail probability, chosen so that `share` of
    the rows (paths) exceed at least one of them. Returns the limits and that probability."""
    lo, hi = 0.0, share
    for _ in range(30):
        tail = (lo + hi) / 2
        crossed = (drawdowns > np.quantile(drawdowns, 1 - tail, axis=0)).any(axis=1).mean()
        lo, hi = (tail, hi) if crossed <= share else (lo, tail)
    return np.quantile(drawdowns, 1 - lo, axis=0), lo


def reviews(paths: list[np.ndarray]) -> dict:
    """The drawdown limits and medians at each review, from daily net returns over a year."""
    dd = np.array([[max_drawdown(net[:d]) for d in REVIEWS] for net in paths])
    limits, tail = shared_limits(dd, FALSE_STOPS)
    return {
        "limits": {str(d): float(x) for d, x in zip(REVIEWS, limits, strict=True)},
        "median": {str(d): float(x) for d, x in zip(REVIEWS, np.median(dd, axis=0), strict=True)},
        "tail": tail,
    }


def reference() -> None:
    """PAPER §4: drawdown limits from one random year of each random book, on the coins and the
    period that Hyperliquid covers."""
    cands, p, _ = load()
    cands = listed(cands, pl.read_parquet(costs.MAPPING))
    p = p.filter(pl.col("open_time") >= cands["open_time"].min())
    rng, nets, daily = np.random.default_rng(1), [], []
    for _ in range(PATHS):
        r = returns(book(p, sides(ar_scores(cands, RHO, rng), "score")))
        start = rng.integers(0, r.height - REVIEWS[-1] + 1)
        year = r[int(start) : int(start) + REVIEWS[-1]]
        nets.append(year["net"].to_numpy())
        daily.append(year.select(pl.col(COMPONENTS).mean()).row(0))
    results = {
        "days": p["open_time"].n_unique(),
        "members": cands.height / cands["open_time"].n_unique(),
        **reviews(nets),
        "daily_mean": dict(zip(COMPONENTS, np.mean(daily, axis=0).tolist(), strict=True)),
    }
    config = {"paths": PATHS, "false_stops": FALSE_STOPS, "rho": RHO, "seed": 1,
              "start": HL_COSTS, "reviews": list(REVIEWS)}  # fmt: skip
    registry.log("validation", "PAPER.control_reference", config, results)
    print(json.dumps(results, indent=1))


def month_paths(r: pl.DataFrame, rng: np.random.Generator) -> list[np.ndarray]:
    """PATHS years of daily net returns, each made of calendar months drawn with replacement."""
    by_month = r.sort("open_time").group_by(
        pl.col("open_time").dt.truncate("1mo"), maintain_order=True
    )
    months = [g["net"].to_numpy() for _, g in by_month]
    # enough draws for a year even if every one were the shortest month
    draws = math.ceil(REVIEWS[-1] / min(map(len, months)))
    return [np.concatenate([months[i] for i in rng.integers(0, len(months), draws)])[: REVIEWS[-1]]
            for _ in range(PATHS)]  # fmt: skip


def reference_h8() -> None:
    """PAPER §8: drawdown limits from H8's own net returns on the coins listed on Hyperliquid."""
    from src import composite

    cands, p, daily = load()
    cands = composite.signals(cands, composite.closes(daily))
    cands = listed(cands, pl.read_parquet(costs.MAPPING))
    p = p.filter(pl.col("open_time") >= cands["open_time"].min())
    r = returns(book(p, composite.weights(cands)))
    results = {
        "days": r.height,
        "members": cands.height / cands["open_time"].n_unique(),
        **reviews(month_paths(r, np.random.default_rng(1))),
        "daily_mean": r.select(pl.col(COMPONENTS).mean()).row(0, named=True),
    }
    config = {"paths": PATHS, "false_stops": FALSE_STOPS, "blocks": "calendar month", "seed": 1,
              "start": HL_COSTS, "reviews": list(REVIEWS)}  # fmt: skip
    registry.log("validation", "PAPER.h8_reference", config, results)
    print(json.dumps(results, indent=1))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("command", choices=["update", "status", "reference", "reference-h8"])
    command = ap.parse_args().command
    if command == "reference":
        return reference()
    if command == "reference-h8":
        return reference_h8()
    failed = update_all() if command == "update" else []
    for name in PORTFOLIOS:
        log = read(name)
        print(f"{name}:", json.dumps(status(log, name), indent=1) if log else "no observations yet")
    if failed:
        sys.exit(f"update failed: {', '.join(failed)}")


if __name__ == "__main__":
    main()
