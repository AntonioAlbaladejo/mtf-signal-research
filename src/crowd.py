"""Live record of the crowded-accounts signal of H18: when its data arrive, and what it says.

    uv run python -m src.crowd record   # this hour's ratios and how late they came, hourly
    uv run python -m src.crowd status   # delays so far and the signals of the last hour

There are no orders and no gains here (docs/PAPER.md). At the close of each hour H18 read the ratio
stamped five minutes earlier, because the archive does not say when a row is published. `record`
starts at that stamp and asks until the ratio appears, so that the five minutes can be checked.
"""

import fcntl
import json
import sys
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

import numpy as np
import polars as pl

from src.binance import get
from src.paper import HOUR, UTC_MS, clock, members, path, read, save, stamp
from src.positioning import EXTREME, MONTH, signals, zscore

NAME, TOP = "crowd", 10  # the log is data/paper/crowd.jsonl; the universe is that of H18
RATIO = "https://fapi.binance.com/futures/data/globalLongShortAccountRatio"
STEP, PAGE = timedelta(minutes=5), 500  # rows of the ratio, and the most that one request returns
KEPT = timedelta(days=30) - 2 * STEP  # older rows are refused
EVERY, LIMIT = 5, 600  # seconds between questions, and after the stamp when they stop
LEAD = timedelta(minutes=1)  # a run that starts this close to the next stamp waits for it


def ratios(symbol: str, start: datetime, end: datetime) -> dict[datetime, float]:
    """The published ratios stamped in [start, end], by stamp."""
    out = {}
    while start <= end:
        stop = min(end, start + (PAGE - 1) * STEP)
        query = {"symbol": symbol, "period": "5m", "limit": PAGE,
                 "startTime": stamp(start), "endTime": stamp(stop)}  # fmt: skip
        for row in json.loads(get(f"{RATIO}?{urlencode(query)}")):
            at = datetime.fromtimestamp(row["timestamp"] / 1000, UTC)
            out[at] = float(row["longShortRatio"])
        start = stop + STEP
    return {at: r for at, r in out.items() if r > 0}  # a failed reading is a zero


def due(now: datetime) -> datetime:
    """The stamp that an hourly close uses, five minutes before it: the last one, or the next one if
    it is about to come."""
    return (now + LEAD + STEP).replace(minute=0, second=0, microsecond=0) - STEP


def watch(
    symbols: list[str],
    at: datetime,
    ask: Callable[[str], float | None],
    now: Callable[[], datetime],
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, dict]:
    """Ask for the ratio stamped `at` until every symbol has it or LIMIT passes.

    `by` is when it was first seen and `after` the last time it was still missing, in seconds from
    the stamp. `after` is null if it was there from the first question.
    """
    seen, missing = {}, {}
    with ThreadPoolExecutor(TOP) as pool:
        while left := [s for s in symbols if s not in seen]:
            asked = (now() - at).total_seconds()
            for symbol, ratio in zip(left, pool.map(ask, left), strict=True):
                if ratio is None:
                    missing[symbol] = round(asked, 1)
                else:
                    by = round((now() - at).total_seconds(), 1)
                    seen[symbol] = {"ratio": ratio, "after": missing.get(symbol), "by": by}
            if asked >= LIMIT:
                break
            if len(seen) < len(symbols):
                sleep(EVERY)
    return seen


def table(log: list[dict]) -> pl.DataFrame:
    """Every ratio of the log by symbol and hour of use; the one seen live prevails."""
    rows = {}
    for o in log:
        for symbol, f in o["filled"].items():
            start = datetime.fromisoformat(f["from"])
            for i, r in enumerate(f["ratios"]):
                if r is not None:
                    rows.setdefault((symbol, start + i * HOUR), r)
        for symbol, x in o["seen"].items():
            rows[symbol, datetime.fromisoformat(o["hour"])] = x["ratio"]
    data = [(s, t, r) for (s, t), r in rows.items()]
    schema = {"symbol": pl.String, "time": UTC_MS, "ratio": pl.Float64}
    return pl.DataFrame(data, schema=schema, orient="row").sort("symbol", "time")


def hourly(rows: pl.DataFrame, symbol: str, hour: datetime) -> pl.DataFrame:
    """One row per hour of the month that ends at `hour` and of the hour before, null if missing."""
    grid = pl.DataFrame({"time": [hour - i * HOUR for i in range(MONTH, -1, -1)]})
    known = rows.filter(pl.col("symbol") == symbol)
    return grid.with_columns(pl.col("time").cast(UTC_MS)).join(known, on="time", how="left")


def fill(rows: pl.DataFrame, symbol: str, hour: datetime, now: datetime) -> dict | None:
    """The ratios of earlier hours that the log lacks and the exchange still has."""
    grid = hourly(rows, symbol, hour).filter(pl.col("time") - STEP >= now - KEPT)
    lost = grid.filter(pl.col("ratio").is_null(), pl.col("time") < hour)["time"].to_list()
    if not lost:
        return None
    got = ratios(symbol, lost[0] - STEP, lost[-1] - STEP)
    hours = [lost[0] + i * HOUR for i in range((lost[-1] - lost[0]) // HOUR + 1)]
    values = [got.get(h - STEP) if h in set(lost) else None for h in hours]
    return {"from": lost[0].isoformat(), "ratios": values} if any(values) else None


def signal(rows: pl.DataFrame, symbol: str, hour: datetime) -> dict:
    """The signal of H18 at `hour`, by its own code. `side` is the direction it predicts in the hour
    in which it starts, 0 while it is off, and null while it lasts or cannot be computed."""
    unused = [pl.lit(1.0).alias(c) for c in
              ("close", "open_interest_metrics", "bid_5_bookDepth", "ask_5_bookDepth")]  # fmt: skip
    bars = hourly(rows, symbol, hour).rename({"ratio": "accounts_ratio_metrics"})
    z = bars.select(-zscore(pl.col("accounts_ratio_metrics").log())).item(-1, 0)
    side = signals(bars.with_columns(unused))["crowd"][-1]
    return {"z": None if z is None else round(z, 3), "side": side}


def record() -> bool:
    """Add this hour to the log unless it is there."""
    file = path(NAME)
    file.parent.mkdir(parents=True, exist_ok=True)
    with open(file.with_suffix(".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        skew = clock() - datetime.now(UTC)  # a laptop's clock can be wrong after it sleeps

        def now() -> datetime:
            return datetime.now(UTC) + skew

        log, at = read(NAME), due(now())
        hour, month = at + STEP, at.strftime("%Y-%m")
        if log and log[-1]["hour"] >= hour.isoformat():
            return False
        if log and log[-1]["month"] == month:
            symbols = log[-1]["symbols"]
        else:
            symbols = members(at.replace(day=1, hour=0, minute=0))[:TOP]
        time.sleep(max(0.0, (at - now()).total_seconds()))
        first = round((now() - at).total_seconds(), 1)
        seen = watch(symbols, at, lambda s: ratios(s, at, at).get(at), now)
        rows = table(log)
        filled = {s: f for s in symbols if (f := fill(rows, s, hour, now()))}
        new = {"hour": hour.isoformat(), "first_question": first, "month": month,
               "symbols": symbols, "seen": seen, "filled": filled}  # fmt: skip
        rows = table([*log, new])
        new["signals"] = {s: signal(rows, s, hour) for s in seen}
        save(file, [*log, new])
    return True


def status(log: list[dict]) -> dict:
    """Delays in the hours that were watched from their stamp on, and the last signals."""
    asked = sum(len(o["symbols"]) for o in log)
    seen = sum(len(o["seen"]) for o in log)
    # A run that starts late finds the ratio already there and says nothing about its delay.
    timed = [o for o in log if o["first_question"] <= EVERY]
    by = np.array([x["by"] for o in timed for x in o["seen"].values()])
    last = log[-1]
    span = datetime.fromisoformat(last["hour"]) - datetime.fromisoformat(log[0]["hour"])
    return {
        "from": log[0]["hour"], "to": last["hour"], "hours": len(log),
        "hours_missed": span // HOUR + 1 - len(log),
        "ratios": seen, "never_seen": asked - seen, "timed": len(by),
        "seconds_late": {f"p{q}": float(np.percentile(by, q)) for q in (50, 95, 100)}
        if len(by) else None,
        "within_five_minutes": float((by <= STEP.total_seconds()).mean()) if len(by) else None,
        "starts": sum(bool(x["side"]) for o in log for x in o["signals"].values()),
        "beyond_the_threshold_now": {s: x["z"] for s, x in last["signals"].items()
                                     if x["z"] is not None and abs(x["z"]) >= EXTREME},
    }  # fmt: skip


def main() -> None:
    command = sys.argv[1] if len(sys.argv) == 2 else ""
    if command not in ("record", "status"):
        sys.exit(__doc__)
    if command == "record":
        print("recorded" if record() else "already recorded")
    log = read(NAME)
    print(json.dumps(status(log), indent=1) if log else "no hours yet")


if __name__ == "__main__":
    main()
