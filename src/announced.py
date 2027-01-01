"""H40.b: do the trades that a trader announces earn more than the same ones on other days?

    uv run python -m src.announced download   # 5-minute prices, 2022 to March 2026, 4 min
    uv run python -m src.announced count      # which trades have a market, no prices
    uv run python -m src.announced power      # false alarms and power, prices without direction
    uv run python -m src.announced random     # validation on other such prices, logged, first
    uv run python -m src.announced H40.b      # the score, logged, once

Rules in PROTOCOL §42, §45 and §47. The list is private: `data/announced/list.jsonl` holds it
without messages. Levels are fractions of the entry price, and results are in R, what is risked.
H40, which measured chance in another way and stopped at its validation, is at commit d267452.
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
from src.stats import sequential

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


def calendar(p, own: int, size: int, day: int = DAY) -> tuple[np.ndarray, ...]:
    """Bars at the same time of every day, with the volatility and the trend known at each one."""
    at = np.arange(own % day, min(p.real, p.n - size + 1), day)
    daily = np.log(p.open[at])
    vol = pl.Series(np.r_[np.nan, np.diff(daily)]).fill_nan(None).rolling_std(PAST).to_numpy()
    trend = np.r_[np.full(PAST, np.nan), daily[PAST:] - daily[:-PAST]] > 0
    return at[PAST:], vol[PAST:], trend[PAST:]


def place(t: dict, get=prices) -> tuple[str, dict | None]:
    """The trade on every day of the sample, with its control, or why it cannot be scored.

    The gaps and `move` have one value per day at the same time; `own` is the day of the trade.
    `move` is given for trades without levels too. `plan` has the stop and the goals."""
    p = get(t["asset"])
    if p is None:
        return "no price", None
    own, size = -(-t["at"] // 300) - p.first, LIMIT * DAY
    if own < PAST * DAY:
        return "no history", None
    if own >= p.real or own + size > p.n:
        return "ends in the sealed period", None
    at, vol, trend = calendar(p, own, size)
    if at.size < LEAST_DAYS:
        return "no history", None
    d, j = t["side"], own // DAY - PAST
    move = d * np.log(p.close[at + AHEAD * DAY - 1] / p.open[at]) / (vol * AHEAD**0.5)
    out = {"own": j, "move": move - alike(move, vol)}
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
        variants[name] = x - alike(x, vol)
    return why, out | variants | {
        "plan": (stop, goals), "r": r[j], "gap": r - alike(r, vol), "gap_trend": r - same,
        "hit": r[j] > 0, "hit_control": alike(r > 0, vol)[j],
        "cost": round_trip(t["asset"]) / abs(1 - stop),
    }  # fmt: skip


def when(t: dict) -> datetime:
    return datetime.fromtimestamp(t["at"], UTC)


def quarter(t: dict) -> str:
    return f"{when(t).year}Q{(when(t).month + 2) // 3}"


# --- how chance is measured (PROTOCOL §47) ---------------------------------------------------


def elsewhere(trades: list[dict], name: str, reps: int, seed) -> np.ndarray:
    """Maps (rows) of the trades (columns) with those of each half-year moved by the same random
    weeks, around the history of their coin."""
    _, half = np.unique([quarter(t)[:5] + str(quarter(t)[5] > "2") for t in trades],
                        return_inverse=True)  # fmt: skip
    weeks = np.random.default_rng(seed).integers(1, WEEKS, (reps, half.max() + 1))
    return np.stack([t[name][(t["own"] + 7 * weeks[:, h]) % len(t[name])]
                     for t, h in zip(trades, half, strict=True)], axis=1)  # fmt: skip


def chance(own, maps: np.ndarray, blocks: list[str], way: str, add=(0.0,)) -> list[dict]:
    """The mean of `own` against those of the maps, one answer for each advantage of `add`.

    `mean` compares the plain means, and `ratio` the means over their error between blocks."""
    names, which = np.unique(blocks, return_inverse=True)
    into = np.eye(len(names))[which]
    n = into.sum(0)

    def parts(v: np.ndarray):
        sums = v @ into
        mean = sums.sum(-1) / n.sum()
        if way == "mean":
            return mean, np.ones_like(mean)
        return mean, np.sqrt(((sums - mean[..., None] * n) ** 2).sum(-1)) / n.sum()

    (mean, error), (m, e) = parts(np.asarray(own, dtype=float)), parts(maps)
    other = np.sort(m / e)
    low, near_low, near_high, high = np.quantile(other, [0.025, 0.1, 0.9, 0.975])
    out = []
    for x in add:
        t = (mean + x) / error
        below = np.searchsorted(other, t, "right")
        above = other.size - np.searchsorted(other, t, "left")
        found = {
            "effect": mean + x, "p": min(1.0, 2 * (1 + min(below, above)) / (1 + other.size)),
            "ci_low": mean + x - high * error, "ci_high": mean + x - low * error,
            "ci80_low": mean + x - near_high * error, "ci80_high": mean + x - near_low * error,
        }  # fmt: skip
        out.append({k: float(v) for k, v in found.items()} | {"n": which.size, "blocks": n.size})
    return out


# --- real prices without their direction -----------------------------------------------------

SPAN, PER_DAY = 48, DAY // 48  # four hours
EFFECTS = (0.0, 0.2, 0.3, 0.4, 0.5, 0.7)
MARKETS_MADE, MAPS, LEVEL = 1000, 2000, 0.06
POWER, VALIDATION = 1, 2  # different tosses for each
WAYS = ("mean", "ratio")
WAY = "ratio"  # chosen by `power`
READY = {}  # what each worker needs


def coarse(asset: str) -> SimpleNamespace:
    """Bars of four hours: the logarithm of the open, and the others from it."""
    p = prices(asset)
    n = p.n // SPAN
    o, h, low, c = (np.log(getattr(p, k)[: n * SPAN]).reshape(n, SPAN)
                    for k in ("open", "high", "low", "close"))  # fmt: skip
    o = o[:, 0]
    return SimpleNamespace(first=p.first // SPAN, n=n, real=p.real // SPAN, open=o,
                           high=h.max(1) - o, low=low.min(1) - o, close=c[:, -1] - o)  # fmt: skip


def turned(x: SimpleNamespace, tosses: np.ndarray) -> SimpleNamespace:
    """The same market with the days whose toss is -1 upside down. Day 0 is that of FIRST."""
    day = (x.first + np.arange(x.n)) // PER_DAY - int(FIRST.timestamp()) // 86400
    s = tosses[day]
    o = np.cumsum(np.r_[0.0, s[:-1] * np.diff(x.open)])
    up = s > 0
    return SimpleNamespace(
        first=x.first, n=x.n, real=x.real, open=np.exp(o), close=np.exp(o + s * x.close),
        high=np.exp(o + np.where(up, x.high, -x.low)), low=np.exp(o + np.where(up, x.low, -x.high)),
    )  # fmt: skip


def windows(p, at: np.ndarray, size: int) -> tuple[np.ndarray, ...]:
    """Open, high, low and close of the `size` bars from each of `at`, over the entry price."""
    price = p.open[at][:, None]
    return tuple(np.lib.stride_tricks.sliding_window_view(getattr(p, k), size)[at] / price
                 for k in ("open", "high", "low", "close"))  # fmt: skip


def outcomes(bars: tuple[np.ndarray, ...], side: int, stop: float, goals: list[float]):
    """`results` for every row of `windows` at once."""
    open_, high, low, close = bars
    near, far = (low, high) if side > 0 else (high, low)
    rows, size = np.arange(len(open_)), open_.shape[1]

    def first_of(hit: np.ndarray) -> np.ndarray:
        k = hit.argmax(1)
        return np.where(hit[rows, k], k, size)

    def at(k: np.ndarray) -> np.ndarray:
        return side * open_[rows, np.minimum(k, size - 1)]

    lost = first_of(side * (near - stop) <= 0)
    left = np.where(lost < size, side * np.minimum(at(lost), side * stop), close[:, -1])
    total = np.zeros(len(rows))
    for g in goals:
        won = first_of(side * (far - g) >= 0)
        total += np.where(won < lost, side * np.maximum(at(won), side * g), left)
    return side * (total / len(goals) - 1) / abs(1 - stop)


def ready(trades: list[dict], series: dict) -> None:
    READY.update(trades=trades, series=series)


def without_direction(job: tuple[int, int]) -> dict[str, list[float]]:
    """p-value of the trades in one market without direction, for each way and each of EFFECTS."""
    tosses = np.random.default_rng([SEED, *job]).choice([-1.0, 1.0], 3000)
    size, made, last, p = LIMIT * PER_DAY, [], None, None
    for t in READY["trades"]:  # sorted: those that share coin and hour share the windows
        x = READY["series"][t["asset"]]
        own = -(-t["at"] // (SPAN * 300)) - x.first
        if last is None or last[0] != t["asset"]:
            p = turned(x, tosses)
        if last != (t["asset"], own % PER_DAY):
            last = (t["asset"], own % PER_DAY)
            at, vol, _ = calendar(p, own, size, PER_DAY)
            bars = windows(p, at, size)
        r = outcomes(bars, t["side"], *t["plan"])
        j = min(own // PER_DAY - PAST, at.size - 1)
        made.append({"at": t["at"], "own": j, "gap": r - alike(r, vol)})
    own = [t["gap"][t["own"]] for t in made]
    maps, blocks = elsewhere(made, "gap", MAPS, [SEED, *job]), [quarter(t) for t in made]
    return {w: [x["p"] for x in chance(own, maps, blocks, w, EFFECTS)] for w in WAYS}


def workers(trades: list[dict]) -> ProcessPoolExecutor:
    keep = [{k: t[k] for k in ("at", "asset", "side", "plan")} for t in trades]
    keep.sort(key=lambda t: (t["asset"], -(-t["at"] // (SPAN * 300)) % PER_DAY, t["at"]))
    names = sorted({t["asset"] for t in trades})
    with ProcessPoolExecutor(4) as pool:
        series = dict(zip(names, pool.map(coarse, names), strict=True))
    return ProcessPoolExecutor(4, initializer=ready, initargs=(keep, series))


def power() -> None:
    """Chooses how chance is measured. Nothing about the trades in the real market is printed."""
    trades, _, _ = every()
    with workers(trades) as pool:
        jobs = [(POWER, k) for k in range(MARKETS_MADE)]
        found = list(pool.map(without_direction, jobs, chunksize=5))
    print(len(trades), "trades in", len({quarter(t) for t in trades}), "quarters,",
          MARKETS_MADE, "markets")  # fmt: skip
    for way in WAYS:
        seen = (np.array([f[way] for f in found]) < 0.05).mean(0)
        print(way, "allowed" if seen[0] <= LEVEL else "too many false alarms",
              dict(zip(EFFECTS, seen.round(3).tolist(), strict=True)))  # fmt: skip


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


def random() -> None:
    """Prints nothing about the trades in the real market."""
    if any(r["hypothesis"] == "H40.b.random" for r in registry.records()):
        sys.exit("the validation has already run")
    trades, _, why = every()
    pool = workers(trades)
    jobs = ((VALIDATION, k) for k in range(6000))
    out = sequential(f[WAY][0] < 0.05 for f in pool.map(without_direction, jobs))
    pool.shutdown(cancel_futures=True)
    out |= {"counts": dict(why), "trades": len(trades),
            "positions": len({t["position"] for t in trades}),
            "quarters": len({quarter(t) for t in trades})}  # fmt: skip
    print(json.dumps(out, indent=1, default=float))
    config = {"seed": SEED, "way": WAY, "maps": MAPS, "weeks": WEEKS, "list": SHA}
    registry.log("validation", "H40.b.random", config, out)


def verdict(t: dict) -> str:
    if t["p"] < 0.05:
        return "better than chance" if t["effect"] > 0 else "worse than chance"
    return "no sign of it" if t["ci_high"] < NO_SIGN else "cannot be known"


def summary(trades: list[dict], name: str = "gap") -> dict:
    """With less than six quarters their differences say little, and the plain means decide."""
    blocks = [quarter(t) for t in trades]
    way = WAY if len(set(blocks)) >= 6 else "mean"
    own = [t[name][t["own"]] for t in trades]
    out = chance(own, elsewhere(trades, name, REPS, SEED), blocks, way)[0]
    if name == "gap":
        out |= {k: float(np.mean([t[k] for t in trades]))
                for k in ("hit", "hit_control", "r", "cost")}  # fmt: skip
    return out


def one_voice(trades: list[dict]) -> dict:
    """Every position counts the same, with the mean of its trades, in the quarter of the first."""
    names, where, which = np.unique([t["position"] for t in trades], return_index=True,
                                    return_inverse=True)  # fmt: skip
    share = np.eye(len(names))[which] / np.bincount(which)
    own = np.array([t["gap"][t["own"]] for t in trades])
    return chance(own @ share, elsewhere(trades, "gap", REPS, SEED) @ share,
                  [quarter(trades[i]) for i in where], WAY)[0]  # fmt: skip


def score() -> None:
    records = registry.records()
    last = [r["results"] for r in records if r["hypothesis"] == "H40.b.random"]
    if not last or not last[-1]["passed"]:
        sys.exit("the validation did not pass")
    if any(r["hypothesis"] == "H40.b" for r in records):
        sys.exit("H40.b has already run")
    trades, placed, why = every()
    main = summary(trades)
    by = pl.DataFrame({
        "q": [quarter(t) for t in trades], "m": [f"{when(t):%Y-%m}" for t in trades],
        "gap": [t["gap"][t["own"]] for t in trades],
    })  # fmt: skip
    whole = by.filter(pl.col("q") < "2026").group_by("q").agg(pl.col("gap").mean()).sort("q")
    top = Counter(t["asset"] for t in trades).most_common(1)[0][0]
    best = set(by.group_by("m").agg(pl.col("gap").sum()).sort("gap", "m")["m"][-3:])
    third = len(whole) // 3
    groups = {
        "only new": [t for t in trades if t["kind"] == "new"],
        "without unknown": [t for t in trades if t["prior"] != "unknown"],
        "without levels by eye": [t for t in trades if not t["approx"]],
        "without the three best months": [t for t in trades if f"{when(t):%Y-%m}" not in best],
        "without the first coin": [t for t in trades if t["asset"] != top],
        "buy": [t for t in trades if t["side"] > 0], "sell": [t for t in trades if t["side"] < 0],
        "first third": [t for t in trades if quarter(t) in set(whole["q"][:third])],
        "last third": [t for t in trades if quarter(t) in set(whole["q"][-third:])],
    } | {f"{y}": [t for t in trades if when(t).year == y] for y in range(2022, 2027)}  # fmt: skip
    cuts = {k: summary(v) for k, v in groups.items() if v}
    trend = summary(trades, "gap_trend")
    net = main["r"] - main["cost"]
    coins = Counter(t["asset"] for t in trades)
    out = {"answer": verdict(main), "counts": dict(why), "all": main, "p": main["p"], "net": net,
           "useful": {
        "beats the trend": trend["p"] < 0.05 and trend["effect"] > 0,
        "two thirds of the quarters": float((whole["gap"] > 0).mean()) >= 2 / 3,
        "without the first coin": cuts["without the first coin"]["effect"] > 0,
        "pays": net > 0 and main["effect"] > main["cost"],
    }, "trend": trend, "quarters": whole.to_dicts(), "first coin": top, "cuts": cuts,
           "coins": {a: summary([t for t in trades if t["asset"] == a])["effect"]
                     for a, n in coins.items() if n >= 10},
           "variants": {k: summary(trades, k)
                        for k in ("first objective", "last objective", "daily close")},
           "one voice per position": one_voice(trades),
           "move of 28 days": summary(placed, "move"),
           "move of 28 days, trades without levels": summary(
               [t for t in placed if t["why"] == "no stop or no objective"], "move"),
    }  # fmt: skip
    print(json.dumps(out, indent=1, default=float))
    config = {"reps": REPS, "seed": SEED, "way": WAY, "weeks": WEEKS, "list": SHA}
    registry.log("test", "H40.b", config, out)


COMMANDS = {
    "download": download, "count": count, "power": power, "random": random, "H40.b": score,
}  # fmt: skip

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in COMMANDS:
        sys.exit(__doc__)
    COMMANDS[sys.argv[1]]()
