"""H40: do the trades that a trader announces earn more than the same ones on other days?

    uv run python -m src.announced download   # 5-minute prices, 2022 to March 2026, 4 min
    uv run python -m src.announced count      # which trades have a market, no prices
    uv run python -m src.announced power      # noise and power on made-up prices, 1 min
    uv run python -m src.announced random     # validation on moved dates, logged, first
    uv run python -m src.announced H40        # the score, logged, once

Rules in PROTOCOL §42 and §45. The list is private: `data/announced/list.jsonl` holds it without
messages. Levels are fractions of the entry price, and results are in R, what is risked.
"""

import hashlib
import json
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import UTC, datetime
from functools import cache
from types import SimpleNamespace

import numpy as np
import polars as pl

from src import binance, registry
from src.costs import MAPPING, TAKER
from src.data import DATA, HOLDOUT_START
from src.forecasts import DAY, PAST, Prices, alike
from src.stats import bootstrap_t, sequential

LIST = DATA / "announced" / "list.jsonl"
SHA = "86ef7008e1f684ba66e75b43e4ffc331edacfefe7d980a10bca401e4c66edfe7"
ROOT = DATA / "binance"
PREFIX = {"spot": "data/spot/monthly/klines", "um": "data/futures/um/monthly/klines"}
# PUMP: the name of its perpetual belonged to another coin until July 2025
SPOT = (
    "ALGO ARB ATOM AVAX BCH BNB BTC DOGE DYDX ETH FLM FTM GRT HOT INJ JTO JUP KAVA LDO LRC LTC "
    "MASK MATIC OP PEPE PUMP PYR RNDR RSR RUNE SEI SHIB SNX SOL STX SUI SUSHI TOMO TRB TRUMP TRX "
    "UTK VANRY WIF WOO XRP YFI ZEN").split()  # fmt: skip
MARKETS = {a: ("spot", f"{a}USDT") for a in SPOT} | {
    a: ("um", f"{a}USDT") for a in ("HYPE", "POPCAT", "FARTCOIN", "USELESS", "ASTER")
} | {
    "ETHBTC": ("spot", "ETHBTC"), "CAT": ("um", "1000CATUSDT"),
    # two coins with one name: Binance calls NEIRO the one that the list calls NEIROCTO
    "NEIROCTO": ("spot", "NEIROUSDT"), "NEIRO": ("um", "NEIROETHUSDT"),
}  # fmt: skip
PER = {"CAT": 1000}  # coins in each unit of the market

FIRST = datetime(2022, 1, 1, tzinfo=UTC)
LIMIT, AHEAD = 60, 28  # days of a trade; days of the move described apart
LEAST_DAYS, LEAST_RISK, SAME = 100, 0.008, 0.05
NO_SIGN = 0.2  # R
REPS, SEED, WEEKS = 10_000, 400, 200
DESIGNS = [(v, b) for v in ("trades", "positions") for b in ("months", "quarters")]


def load() -> list[dict]:
    raw = LIST.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("the list is not the one that was closed")
    return [json.loads(line) for line in raw.decode().splitlines()]


def download() -> None:
    """Only months before the sealed period are asked for."""
    jobs = sorted(set(MARKETS.values()))

    def keys(job):
        found = binance.list_s3(f"{PREFIX[job[0]]}/{job[1]}/5m/")
        return [(*job, k) for k in found if k.endswith(".zip")
                and f"{FIRST:%Y-%m}" <= k[-11:-4] < f"{HOLDOUT_START:%Y-%m}"]  # fmt: skip

    def fetch(job):
        market, pair, key = job
        out = ROOT / market / "klines" / "5m" / pair / f"{key[-11:-4]}.parquet"
        if not out.exists():
            binance.write(out, binance.parse("klines/5m", pair, binance.verified(key)))

    with ThreadPoolExecutor(12) as pool:
        todo = [k for found in pool.map(keys, jobs) for k in found]
        list(pool.map(fetch, todo))
    print(len(todo), "months of", len(jobs), "markets")


@cache
def prices(asset: str) -> Prices | None:
    """Research prices only. `real` is the number of bars read: a market that closed early keeps
    its last price for the days that a trade may last."""
    if asset not in MARKETS:
        return None
    market, pair = MARKETS[asset]
    lf = pl.scan_parquet(sorted((ROOT / market / "klines" / "5m" / pair).glob("*.parquet")))
    lf = lf.select("open_time", "open", "high", "low", "close").filter(
        pl.col("open_time") >= FIRST, pl.col("open_time") < HOLDOUT_START
    )
    p = Prices(lf.collect().unique("open_time").sort("open_time"))
    return closed(p, int(HOLDOUT_START.timestamp()) // 300)


def closed(p: Prices, end: int) -> Prices:
    p.real = p.n
    if p.first + p.n < end - DAY:
        size = min(LIMIT * DAY, end - p.first - p.n)
        last = np.full(size, p.close[-1])
        for c in ("open", "high", "low", "close"):
            setattr(p, c, np.r_[getattr(p, c), last])
        p.n += size
        p.ends = (np.arange(p.n) + 1) % DAY == 0
    return p


def first(hit: np.ndarray) -> int:
    """Place of the first True, or the length without any."""
    k = int(hit.argmax())
    return k if hit[k] else hit.size


def results(p, at, side: int, stop: float, goals: list[float], size: int, close_only=False):
    """Result in R of the trade opened at each bar of `at`: an equal part leaves at each goal and
    everything at the stop or after `size` bars. Stop and goals are fractions of the entry price.
    With `close_only` the stop needs a daily close beyond it, and fills there."""
    near, far = (p.low, p.high) if side > 0 else (p.high, p.low)
    out = np.empty(len(at))
    for j, i in enumerate(at):
        w, price = slice(i, i + size), p.open[i]
        s = stop * price
        if close_only:
            lost = first(p.ends[w] & (side * (p.close[w] - s) <= 0))
        else:
            lost = first(side * (near[w] - s) <= 0)
        total = 0.0
        for g in goals:
            won = first(side * (far[w] - g * price) >= 0)
            # if a bar reaches both, a touched stop comes first; a close comes last
            if won < lost or (close_only and won == lost < size):
                left = side * max(side * p.open[i + won], side * g * price)
            elif lost == size:
                left = p.close[i + size - 1]
            elif close_only:
                left = p.close[i + lost]
            else:
                left = side * min(side * p.open[i + lost], side * s)
            total += side * (left / price - 1)
        out[j] = total / len(goals) / abs(1 - stop)
    return out


def levels(t: dict, price: float) -> tuple[str, float | None, list[float]]:
    """Stop and goals as fractions of the entry price, or why the trade cannot be scored."""
    if t["order"] is not None:
        return "waiting order", None, []
    if t["stop"] is None or not t["objectives"]:
        return "no stop or no objective", None, []
    if t["shown"] is None:
        return "no price on the chart", None, []
    unit = price / t["shown"] / PER.get(t["asset"], 1)
    if t["value"]:  # a chart in market value keeps its proportions
        scale = 1 / t["shown"]
    elif abs(unit - 1) > SAME:
        return "another price on the chart", None, []
    else:
        scale = PER.get(t["asset"], 1) / price
    stop, goals = t["stop"] * scale, [g * scale for g in t["objectives"]]
    d = t["side"]
    if d * (1 - stop) <= 0 or min(d * (g - 1) for g in goals) <= 0:
        return "stop or objective already passed", None, []
    return ("stop too near", None, []) if abs(1 - stop) < LEAST_RISK else ("scored", stop, goals)


@cache
def round_trip(asset: str) -> float:
    """Two orders on Hyperliquid, as a fraction of the price."""
    m = pl.read_parquet(MAPPING)
    pair = {"SHIB": "1000SHIBUSDT", "PEPE": "1000PEPEUSDT"}.get(asset, MARKETS[asset][1])
    own = m.filter(symbol=pair)["median_impact_bps"].drop_nulls()
    slip = own[0] if len(own) else m["median_impact_bps"].quantile(0.75, interpolation="linear")
    return 2 * (TAKER + slip / 1e4)


def place(t: dict, get=prices) -> tuple[str, dict | None]:
    """The trade on every day of the sample, with its control, or why it cannot be scored.

    `gap` and `gap_trend` have one value per day at the same time; `own` is the day of the trade.
    `move` is given for trades without levels too."""
    p = get(t["asset"])
    if p is None:
        return "no price", None
    own, size = -(-t["at"] // 300) - p.first, LIMIT * DAY
    if own < PAST * DAY:
        return "no history", None
    if own >= p.real or own + size > p.n:
        return "ends in the sealed period", None
    at = np.arange(own % DAY, min(p.real, p.n - size + 1), DAY)
    daily = np.log(p.open[at])
    vol = pl.Series(np.r_[np.nan, np.diff(daily)]).fill_nan(None).rolling_std(PAST).to_numpy()
    trend = np.r_[np.full(PAST, np.nan), daily[PAST:] - daily[:-PAST]] > 0
    known = np.arange(at.size) >= PAST
    at, vol, trend = at[known], vol[known], trend[known]
    if at.size < LEAST_DAYS:
        return "no history", None
    d, j = t["side"], own // DAY - PAST
    move = d * np.log(p.close[at + AHEAD * DAY - 1] / p.open[at]) / (vol * AHEAD**0.5)
    out = {"own": j, "move": move[j] - alike(move, vol)[j]}
    why, stop, goals = levels(t, p.open[own])
    if why != "scored":
        return why, out
    r = results(p, at, d, stop, goals, size)
    same = np.empty(at.size)
    for s in (True, False):
        if (trend == s).any():
            same[trend == s] = alike(r[trend == s], vol[trend == s])
    variants = {}
    for name, g, c in (
        ("first objective", goals[:1], False),
        ("last objective", goals[-1:], False),
        ("daily close", goals, t["on_close"]),
    ):
        x = results(p, at, d, stop, g, size, c)
        variants[name] = x[j] - alike(x, vol)[j]
    return why, out | variants | {
        "r": r[j], "gap": r - alike(r, vol), "gap_trend": r - same,
        "hit": r[j] > 0, "hit_control": alike(r > 0, vol)[j],
        "cost": round_trip(t["asset"]) / abs(1 - stop),
    }  # fmt: skip


def when(t: dict) -> datetime:
    return datetime.fromtimestamp(t["at"], UTC)


def quarter(t: dict) -> str:
    return f"{when(t).year}Q{(when(t).month + 2) // 3}"


def block(t: dict, kind: str) -> str:
    return quarter(t) if kind == "quarters" else f"{when(t):%Y-%m}"


def voices(values, trades: list[dict], design: str, kind: str) -> tuple[np.ndarray, list[str]]:
    """What is averaged and its blocks: every trade, or the mean of each position in the block of
    its first trade."""
    values = np.asarray(values, dtype=float)
    if design == "trades":
        return values, [block(t, kind) for t in trades]
    names = list(dict.fromkeys(t["position"] for t in trades))
    which = np.array([names.index(t["position"]) for t in trades])
    mean = np.bincount(which, values) / np.bincount(which)
    return mean, [block(trades[int((which == k).argmax())], kind) for k in range(len(names))]


# --- power on made-up prices -----------------------------------------------------------------

CALM = {"BTC": 0.03, "ETH": 0.035, "BNB": 0.035, "ETHBTC": 0.02}  # daily volatility
WILD, SHARED = 0.05, 0.6  # that of the rest, and the correlation between coins
EFFECTS = (0.0, 0.2, 0.3, 0.4, 0.5, 0.7)
MAPS = 1000  # made-up maps


@cache
def scorable() -> list[dict]:
    """Trades that could be scored by what the list says, without any price. The levels are
    fractions of the price on the chart."""
    last = HOLDOUT_START.timestamp() - LIMIT * 86400
    out = []
    for t in load():
        if t["crypto"] and t["asset"] in MARKETS and t["at"] <= last and t["shown"]:
            why, stop, goals = levels(t | {"value": True}, t["shown"])
            if why == "scored":
                out.append(t | {"stop": stop, "goals": goals})
    return out


def made_up(job: tuple[int, int]) -> np.ndarray:
    """Results of the trades on hourly random walks that share a factor: one row per map."""
    trades = scorable()
    names = sorted({t["asset"] for t in trades})
    begin = int(FIRST.timestamp()) // 3600
    hours = int(HOLDOUT_START.timestamp()) // 3600 - begin
    daily = np.array([CALM.get(a, WILD) for a in names])
    rows = []
    for seed in range(*job):
        rng = np.random.default_rng([SEED, seed])
        e = rng.standard_t(4, (len(names) + 1, hours)) / 2**0.5
        e = SHARED**0.5 * e[0] + (1 - SHARED) ** 0.5 * e[1:]
        x = np.exp(np.cumsum(e * daily[:, None] / 24**0.5, axis=1))
        row = []
        for t in trades:
            c = x[names.index(t["asset"])]
            p = SimpleNamespace(open=c[:-1], close=c[1:], low=np.minimum(c[:-1], c[1:]),
                                high=np.maximum(c[:-1], c[1:]))  # fmt: skip
            at = [t["at"] // 3600 - begin]
            row.append(results(p, at, t["side"], t["stop"], t["goals"], LIMIT * 24)[0])
        rows.append(row)
    return np.array(rows)


def seen(job: tuple[int, np.ndarray]) -> tuple[list, list]:
    """Whether one map is found with each effect added, and its mean, for every way to add up."""
    m, row = job
    trades, found, means = scorable(), [], []
    for design in DESIGNS:
        v, b = voices(row, trades, *design)
        means.append(v.mean())
        found.append([bootstrap_t(v + x, b, reps=500, seed=m, interval=False)["p"] < 0.05
                      for x in EFFECTS])  # fmt: skip
    return found, means


def power() -> None:
    trades = scorable()
    with ProcessPoolExecutor(4) as pool:
        jobs = [(i, i + 25) for i in range(0, MAPS, 25)]
        maps = np.concatenate(list(pool.map(made_up, jobs)))
        maps = maps - maps.mean()  # fills at the level in hourly steps leave a small gain
        found, means = zip(*pool.map(seen, enumerate(maps), chunksize=25), strict=True)
    print(len(trades), "trades,", len({t["position"] for t in trades}), "positions")
    for k, design in enumerate(DESIGNS):
        share = np.mean([f[k] for f in found], axis=0).round(3).tolist()
        blocks = len(set(voices(maps[0], trades, *design)[1]))
        noise = np.std([m[k] for m in means])
        print(
            *design,
            f"blocks {blocks}, noise {noise:.3f} R,",
            dict(zip(EFFECTS, share, strict=True)),
        )


def count() -> None:
    reasons = Counter()
    last = HOLDOUT_START.timestamp() - LIMIT * 86400
    for t in load():
        if not t["crypto"]:
            reasons["another market"] += 1
        elif t["asset"] not in MARKETS:
            reasons["no price"] += 1
        elif t["at"] > last:
            reasons["ends in the sealed period"] += 1
        else:
            reasons[levels(t | {"value": True}, t["shown"])[0]] += 1
    print(dict(reasons))


# --- validation and score --------------------------------------------------------------------


def of_one(asset: str) -> list[tuple[int, str, dict | None]]:
    return [(t["id"], *place(t)) for t in load() if t["asset"] == asset and t["crypto"]]


def every() -> tuple[list[dict], list[dict], Counter]:
    """The trades that are scored, those whose move can be followed, and the reasons of the rest."""
    trades = {t["id"]: t for t in load()}
    assets = Counter(t["asset"] for t in trades.values() if t["crypto"])
    with ProcessPoolExecutor(4) as pool:
        # the coins with most trades go first, so that no worker ends alone with one of them
        done = [x for part in pool.map(of_one, [a for a, _ in assets.most_common()]) for x in part]
    why = Counter(reason for _, reason, _ in done)
    why["another market"] = sum(not t["crypto"] for t in trades.values())
    placed = [trades[i] | {"why": reason} | found for i, reason, found in sorted(done) if found]
    return [x for x in placed if x["why"] == "scored"], placed, why


def quarters(values, trades: list[dict], reps: int = REPS, seed: int = SEED) -> dict:
    return bootstrap_t(values, [quarter(t) for t in trades], reps=reps, seed=seed)


def moved(trades: list[dict], name: str, rng) -> np.ndarray:
    """The gaps with the trades of each half-year moved by the same weeks, around their coin."""
    half = [(when(t).year, when(t).month > 6) for t in trades]
    weeks = {h: int(rng.integers(1, WEEKS)) for h in sorted(set(half))}
    return np.array([t[name][(t["own"] + 7 * weeks[h]) % len(t[name])]
                     for t, h in zip(trades, half, strict=True)])  # fmt: skip


def random() -> None:
    """Prints nothing about the trades on their own dates."""
    if any(r["hypothesis"] == "H40.random" for r in registry.records()):
        sys.exit("the validation has already run")
    trades, _, why = every()
    blocks = [quarter(t) for t in trades]
    rng, means, trend = np.random.default_rng(SEED), [], []

    def alarms():
        for m in range(6000):
            state = rng.bit_generator.state
            row = moved(trades, "gap", rng)
            rng.bit_generator.state = state  # the second control is read on the same dates
            second = moved(trades, "gap_trend", rng)
            means.append(row.mean())
            trend.append(bootstrap_t(second, blocks, seed=m, interval=False)["p"] < 0.05)
            yield bootstrap_t(row, blocks, seed=m, interval=False)["p"] < 0.05

    out = sequential(alarms()) | {
        "counts": dict(why), "trades": len(trades), "quarters": len(set(blocks)),
        "positions": len({t["position"] for t in trades}), "alarms of the trend": np.mean(trend),
        "mean": np.mean(means), "noise": np.std(means), "detectable": 2.8 * np.std(means),
    }  # fmt: skip
    print(json.dumps(out, indent=1, default=float))
    registry.log("validation", "H40.random", {"seed": SEED, "weeks": WEEKS, "list": SHA}, out)


def verdict(t: dict) -> str:
    if t["p"] < 0.05:
        return "better than chance" if t["effect"] > 0 else "worse than chance"
    return "no sign of it" if t["ci_high"] < NO_SIGN else "cannot be known"


def summary(trades: list[dict], name: str = "gap") -> dict:
    v = [t[name][t["own"]] if name.startswith("gap") else t[name] for t in trades]
    out = {k: round(x, 4) for k, x in quarters(v, trades).items()}
    if name == "gap":
        for k in ("hit", "hit_control", "r", "cost"):
            out[k] = round(float(np.mean([t[k] for t in trades])), 4)
    return out


def score() -> None:
    records = registry.records()
    last = [r["results"] for r in records if r["hypothesis"] == "H40.random"]
    if not last or not last[-1]["passed"]:
        sys.exit("the validation did not pass")
    if any(r["hypothesis"] == "H40" for r in records):
        sys.exit("H40 has already run")
    trades, placed, why = every()
    gap = np.array([t["gap"][t["own"]] for t in trades])
    main = quarters(gap, trades)
    by = pl.DataFrame({"q": [quarter(t) for t in trades], "m": [block(t, "months") for t in trades],
                       "gap": gap, "cost": [t["cost"] for t in trades]})  # fmt: skip
    whole = by.filter(pl.col("q") < "2026").group_by("q").agg(pl.col("gap").mean()).sort("q")
    top = Counter(t["asset"] for t in trades).most_common(1)[0][0]
    trend = summary(trades, "gap_trend")
    net = float(np.mean([t["r"] - t["cost"] for t in trades]))
    out = {"answer": verdict(main), "counts": dict(why), "all": summary(trades), "p": main["p"],
           "net": net, "useful": {
        "beats the trend": trend["p"] < 0.05 and trend["effect"] > 0,
        "two thirds of the quarters": float((whole["gap"] > 0).mean()) >= 2 / 3,
        "without the first coin": summary([t for t in trades if t["asset"] != top])["effect"] > 0,
        "pays": net > 0 and main["effect"] > by["cost"].mean(),
    }, "trend": trend, "quarters": whole.to_dicts(), "first coin": top}  # fmt: skip

    best = set(by.group_by("m").agg(pl.col("gap").sum()).sort("gap", "m")["m"][-3:])
    groups = {
        "only new": [t for t in trades if t["kind"] == "new"],
        "without unknown": [t for t in trades if t["prior"] != "unknown"],
        "without levels by eye": [t for t in trades if not t["approx"]],
        "without the three best months": [t for t in trades if block(t, "months") not in best],
        "without the first coin": [t for t in trades if t["asset"] != top],
        "buy": [t for t in trades if t["side"] > 0], "sell": [t for t in trades if t["side"] < 0],
    } | {f"{y}": [t for t in trades if when(t).year == y] for y in range(2022, 2027)}  # fmt: skip
    out["cuts"] = {k: summary(v) for k, v in groups.items() if v}
    coins = Counter(t["asset"] for t in trades)
    out["coins"] = {a: summary([t for t in trades if t["asset"] == a])["effect"]
                    for a, n in coins.items() if n >= 10}  # fmt: skip
    out["variants"] = {k: summary(trades, k)
                       for k in ("first objective", "last objective", "daily close")}  # fmt: skip
    v, b = voices(gap, trades, "positions", "quarters")
    out["one voice per position"] = bootstrap_t(v, b, reps=REPS, seed=SEED)
    third = len(whole) // 3
    for name, q in (("first third", whole["q"][:third]), ("last third", whole["q"][-third:])):
        # blocks of months: five quarters give no interval
        x = by.filter(pl.col("q").is_in(q.to_list()))
        out[name] = bootstrap_t(x["gap"], x["m"], reps=REPS, seed=SEED) | {"cost": x["cost"].mean()}
    out["move of 28 days"] = summary(placed, "move")
    out["move of 28 days, trades without levels"] = summary(
        [t for t in placed if t["why"] == "no stop or no objective"], "move")  # fmt: skip
    print(json.dumps(out, indent=1, default=float))
    registry.log("test", "H40", {"reps": REPS, "seed": SEED, "list": SHA}, out)


COMMANDS = {
    "download": download, "count": count, "power": power, "random": random, "H40": score,
}  # fmt: skip

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in COMMANDS:
        sys.exit(__doc__)
    COMMANDS[sys.argv[1]]()
