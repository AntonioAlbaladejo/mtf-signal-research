"""Paper trading on live public prices (docs/PAPER.md): the random control book, without orders.

    uv run python -m src.paper update       # one observation per UTC day; repeating it is a no-op
    uv run python -m src.paper status       # the account so far, its gaps and its drawdown limit
    uv run python -m src.paper reference    # drawdown limits from random books, logged

The log is the only state. Each run appends one line with what it saw, and the account is always
recomputed from all of them with `backtest.book`. Unlike the rest of data/, the log cannot be
regenerated.
"""

import argparse
import fcntl
import json
import math
import os
import time
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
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
    load,
    rebalances,
    returns,
    sides,
)  # fmt: skip
from src.data import DATA
from src.stats import max_drawdown
from src.universe import crypto_only, monthly_top

LOG = DATA / "paper" / "control.jsonl"
HYPERLIQUID = "https://api.hyperliquid.xyz/info"
BINANCE = "https://fapi.binance.com/fapi/v1/"
FORWARD = datetime(2026, 10, 1, tzinfo=UTC)  # the first day after the hold-out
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


def settled(coin: str, after: datetime, until: datetime) -> tuple[float, int]:
    """Sum and count of the funding rates settled in (after, until]."""
    total, count, start = 0.0, 0, stamp(after) + 1
    while True:
        page = info("fundingHistory", coin=coin, startTime=start, endTime=stamp(until))
        time.sleep((20 + len(page) / 20) / 20)  # the API allows a weight of 1,200 a minute
        total, count = total + sum(float(r["fundingRate"]) for r in page), count + len(page)
        if len(page) < 500:  # the page limit
            return total, count
        start = page[-1]["time"] + 1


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


def eligible(universe: list[str], due: datetime) -> tuple[pl.DataFrame, dict[str, str]]:
    """H6's candidates at `due` (carry.candidates), from Binance bars and funding before it, and
    the Hyperliquid coins of those that have one."""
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
    cands = candidates(daily, funding, top, pl.Series([due], dtype=UTC_MS))
    return cands, on_hyperliquid(daily, quotes())


# --- the control book --------------------------------------------------------------------------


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


def target(cands: pl.DataFrame, coins: dict[str, str]) -> dict[str, float]:
    """Weights per coin: H6's sizes, with sides from the random score."""
    tradable = cands.filter(pl.col("symbol").is_in(list(coins)))
    scored = tradable.with_columns(
        score=pl.struct("symbol", "open_time").map_elements(
            lambda r: score(r["symbol"], r["open_time"]), pl.Float64
        )
    )
    weights = {coins[s]: w for s, w in sides(scored, "score").select("symbol", "weight").rows()}
    if not weights:
        raise RuntimeError("no tradable candidates at this rebalance")
    return weights


# --- the log and the account -------------------------------------------------------------------


def read() -> list[dict]:
    return [json.loads(line) for line in LOG.read_text().splitlines()] if LOG.exists() else []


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


def rebalance(log: list[dict], due: list[datetime]) -> tuple[dict, pl.DataFrame, dict[str, str]]:
    """The latest due rebalance before its prices are known, its candidates and their coins."""
    t, month = due[-1], due[-1].replace(day=1)
    done = [o["rebalance"] for o in log if o["rebalance"]]
    same = [r["universe"] for r in done if datetime.fromisoformat(r["due"]) >= month]
    universe = same[-1] if same else members(month)
    return {
        "due": t.isoformat(),
        "skipped": [d.isoformat() for d in due[:-1]],
        "universe": universe,
    }, *eligible(universe, t)


def observe(log: list[dict], now: datetime) -> dict:
    """What this run sees and trades. Nothing in it is dated before the run, except funding."""
    done = [datetime.fromisoformat(o["rebalance"]["due"]) for o in log if o["rebalance"]]
    since = done[-1] if done else now - WEEK  # the first run trades the latest due rebalance
    due = rebalances(since + MS, now + MS).to_list()
    plan, cands, names = rebalance(log, due) if due else (None, None, {})
    coins = held(log)
    live, now = quotes(), clock()  # prices are seen no later than their stamp
    if plan:
        names = {s: c for s, c in names.items()
                 if live[c]["slip"] is not None and not live[c]["delisted"]}  # fmt: skip
        plan["late_hours"] = round((now - due[-1]) / HOUR, 2)
        plan["excluded"] = sorted(set(plan["universe"]) - (set(names) & set(cands["symbol"])))
        plan["weights"] = target(cands, names)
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


def update() -> bool:
    """Record today's observation unless it exists. The log is replaced whole, so a run that dies
    leaves it as it was, and the next one starts over with the prices of its own time."""
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG.with_suffix(".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        log, now = read(), clock()
        if log and now.date() <= at(log[-1]).date():
            return False
        log.append(observe(log, now))
        account(log)  # an observation the account cannot use is not recorded
        tmp = LOG.with_suffix(".tmp")
        with open(tmp, "w") as f:
            f.writelines(json.dumps(o) + "\n" for o in log)
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(LOG)
    return True


# --- reading the account -----------------------------------------------------------------------


def status(log: list[dict]) -> dict:
    rows = account(log)
    r = returns(rows)
    days = (at(log[-1]) - at(log[0])) / DAY
    limits = [x["results"]["limits"] for x in registry.records()
              if x["hypothesis"] == "PAPER.control_reference"]  # fmt: skip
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


def reference() -> None:
    """PAPER §4: drawdown limits from one random year of each random book, on the coins and the
    period that Hyperliquid covers."""
    cands, p, _ = load()
    mapping = pl.read_parquet(costs.MAPPING).select("symbol", "first_hl", "last_hl")
    cands = cands.join(mapping, on="symbol").filter(
        pl.col("open_time") >= HL_COSTS,
        pl.col("open_time").is_between(pl.col("first_hl"), pl.col("last_hl")),
    )
    p = p.filter(pl.col("open_time") >= cands["open_time"].min())
    rng, drawdowns, daily = np.random.default_rng(1), [], []
    for _ in range(PATHS):
        r = returns(book(p, sides(ar_scores(cands, RHO, rng), "score")))
        start = rng.integers(0, r.height - REVIEWS[-1] + 1)
        year = r[int(start) : int(start) + REVIEWS[-1]]
        drawdowns.append([max_drawdown(year["net"].to_numpy()[:d]) for d in REVIEWS])
        daily.append(year.select(pl.col(COMPONENTS).mean()).row(0))
    dd = np.array(drawdowns)
    limits, tail = shared_limits(dd, FALSE_STOPS)
    results = {
        "days": p["open_time"].n_unique(),
        "members": cands.height / cands["open_time"].n_unique(),
        "limits": {str(d): float(x) for d, x in zip(REVIEWS, limits, strict=True)},
        "median": {str(d): float(x) for d, x in zip(REVIEWS, np.median(dd, axis=0), strict=True)},
        "tail": tail,
        "daily_mean": dict(zip(COMPONENTS, np.mean(daily, axis=0).tolist(), strict=True)),
    }
    config = {"paths": PATHS, "false_stops": FALSE_STOPS, "rho": RHO, "seed": 1,
              "start": HL_COSTS, "reviews": list(REVIEWS)}  # fmt: skip
    registry.log("validation", "PAPER.control_reference", config, results)
    print(json.dumps(results, indent=1))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("command", choices=["update", "status", "reference"])
    command = ap.parse_args().command
    if command == "reference":
        return reference()
    if command == "update":
        print("recorded" if update() else "already up to date")
    log = read()
    print(json.dumps(status(log), indent=1) if log else "no observations yet")


if __name__ == "__main__":
    main()
