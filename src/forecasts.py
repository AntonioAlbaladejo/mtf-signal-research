"""H37: do the forecasts of a public market commentator beat the same bets on ordinary days?

    uv run python -m src.forecasts download   # 5-minute spot prices until March 2026, 15 min
    uv run python -m src.forecasts count      # what can be scored by asset and term, no prices
    uv run python -m src.forecasts random     # validation on moved dates, logged, first
    uv run python -m src.forecasts H37        # the score, logged, once

Rules in PROTOCOL §18 and HYPOTHESES, H37. The list is private: `data/forecasts/list.jsonl` holds it
without quotes. A forecast is a bet: an asset, a start, a term, and what must happen, with every
level as a fraction of the first price. The same bet is placed on every day of the sample; its
chance is the share won on the days whose volatility was most alike.
"""

import hashlib
import json
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from functools import cache

import numpy as np
import polars as pl

from src import binance, markets, registry
from src.data import DATA, HOLDOUT_START
from src.stats import bootstrap_test

LIST = DATA / "forecasts" / "list.jsonl"
SHA = "39dfe43941d598cfd345c951c6e9998330574f0b85ffd8821b34deabca0ba403"
SPOT = DATA / "binance" / "spot" / "klines" / "5m"
PREFIX = "data/spot/monthly/klines"
PAIRS = {a: f"{a}USDT" for a in (
    "BTC ETH SOL ADA XRP AVAX DOT BNB LINK MATIC MANA ENJ SYS LUNA LTC VET CAKE ROSE ALGO GALA SLP "
    "EOS ONE SAND CHZ DOGE").split()} | {
    "ETHBTC": "ETHBTC", "SOLBTC": "SOLBTC", "MATICBTC": "MATICBTC", "ADABTC": "ADABTC",
    "LINKETH": "LINKETH", "ETHADA": "ADAETH"}  # fmt: skip
INVERTED = {"ETHADA"}
OTHER = {"SPX": "SPXUSD", "NDX": "NSXUSD", "XAU": "XAUUSD", "EURUSD": "EURUSD", "BRENT": "BCOUSD"}
# the pair was given to another coin after the first one collapsed
CUT = {"LUNA": datetime(2022, 5, 13, tzinfo=UTC)}

DAY = 288  # bars of five minutes
START = int(datetime(2021, 1, 1, tzinfo=UTC).timestamp()) // 300
WEEKS = 273  # from START to 27 March 2026
PAST = 28  # days of the volatility and of the trend
ALIKE, LEAST = 0.2, 50  # share of the days taken as alike, and their minimum
MAPS, REPS, LIMIT, SEED = 2000, 10_000, 0.058, 0
HALF = datetime(2024, 1, 1, tzinfo=UTC).timestamp()


def bar(day: date) -> int:
    """Index of the first bar of a UTC day."""
    return int(datetime(day.year, day.month, day.day, tzinfo=UTC).timestamp()) // 300


def fetch(pair: str, key: str) -> None:
    out = SPOT / pair / f"{key[-11:-4]}.parquet"
    if not out.exists():
        binance.write(out, binance.parse("klines/5m", pair, binance.verified(key)))


def download() -> None:
    """Only months before the sealed period are asked for."""
    jobs = []
    for pair in PAIRS.values():
        keys = binance.list_s3(f"{PREFIX}/{pair}/5m/")
        jobs += [(pair, k) for k in keys if k.endswith(".zip")
                 and k[-11:-4] < f"{HOLDOUT_START:%Y-%m}"]  # fmt: skip
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda j: fetch(*j), jobs))
    print(len(jobs), "months of", len(PAIRS), "pairs")


class Prices:
    """Bars of five minutes without gaps, from the first midnight. `first` is the index of bar 0."""

    def __init__(self, bars: pl.DataFrame, weekly: bool = False):
        t = bars["open_time"].dt.epoch("s").to_numpy() // 300
        self.first = int(-(-t[0] // DAY) * DAY)
        keep = t >= self.first
        n = int(t[-1]) - self.first + 1
        full = np.full((4, n), np.nan)
        full[:, t[keep] - self.first] = (
            bars.filter(keep).select("open", "high", "low", "close").to_numpy().T
        )
        close = pl.Series(full[3]).fill_nan(None).forward_fill().to_numpy()
        # without trades, the price is the last one
        self.open, self.high, self.low = (np.where(np.isnan(x), close, x) for x in full[:3])
        self.close, self.n = close, n
        self.step = 7 * DAY if weekly else DAY  # days that can be compared
        self.ends = (np.arange(n) + 1) % DAY == 0

    def average(self, name: str | None) -> np.ndarray:
        """The moving average "SMA20d" or "SMA200w" known when each day starts; ones without it."""
        if name is None:
            return np.ones(self.n)
        size, unit = int(name[3:-1]), name[-1]
        end = np.flatnonzero(self.ends)
        if unit == "w":  # weeks end on Sunday; 1 January 1970 was a Thursday
            end = end[((self.first + end) // DAY) % 7 == 3]
        mean = pl.Series(self.close[end]).rolling_mean(size).to_numpy()
        known = np.searchsorted(end, np.arange(self.n) // DAY * DAY) - 1
        return np.where(known >= 0, mean[np.maximum(known, 0)], np.nan)


@cache
def prices(asset: str) -> Prices | None:
    """Research prices only: spot files end before the sealed period, and so do `markets.scan`'s."""
    cols = ["open_time", "open", "high", "low", "close"]
    if asset in PAIRS:
        lf = pl.scan_parquet(sorted((SPOT / PAIRS[asset]).glob("*.parquet"))).select(cols)
        df = lf.filter(pl.col("open_time") < CUT.get(asset, HOLDOUT_START)).collect()
        if asset in INVERTED:  # the highest price of one side is the lowest of the other
            swap = {"open": "open", "high": "low", "low": "high", "close": "close"}
            df = df.select("open_time", **{c: 1 / pl.col(o) for c, o in swap.items()})
        return Prices(df.unique("open_time").sort("open_time"))
    if asset in OTHER:
        m1 = markets.scan([OTHER[asset]]).filter(pl.col("time") > datetime(2020, 1, 1, tzinfo=UTC))
        df = m1.sort("open_time").group_by_dynamic("open_time", every="5m").agg(
            pl.col("open").first(), pl.col("high").max(), pl.col("low").min(),
            pl.col("close").last())  # fmt: skip
        return Prices(df.collect(), weekly=True)
    return None


def ahead(x: np.ndarray, size: int, how: str) -> np.ndarray:
    """Highest or lowest of the `size` bars that start at each one."""
    s = pl.Series(x[::-1])
    s = (s.rolling_max if how == "max" else s.rolling_min)(size, min_samples=1)
    return s.to_numpy()[::-1]


def level(p: Prices, i: int, name, from_high: bool) -> float:
    """A level said at bar `i`, in price. Averages are given at that moment."""
    past = slice(0, i)
    if not isinstance(name, str):
        return float(name)
    if name.endswith("%"):
        base = p.high[past].max() if from_high else p.open[i]
        return base * (1 + float(name[:-1]) / 100)
    if name.startswith("SMA"):
        return float(p.average(name)[i])
    if name == "ATH":
        return p.high[past].max()
    if name == "LOW_RECENT":
        return p.low[max(i - 91 * DAY, 0) : i].min()
    year = int(name[-4:])
    said = slice(
        max(bar(date(year, 1, 1)) - p.first, 0), min(bar(date(year + 1, 1, 1)) - p.first, i)
    )
    return p.high[said].max() if name.startswith("YHIGH") else p.low[said].min()


def path(name) -> str | None:
    return name if isinstance(name, str) and name.startswith("SMA") else None


def outcomes(
    p: Prices, kind: str, size: int, at: np.ndarray, own: int, levels: list, ref
) -> np.ndarray:
    """Is the bet of bar `own` won when placed at each bar of `at`? Levels keep their distance."""
    price = p.open[at]
    last = p.close[at + size - 1]
    if kind in ("up", "down"):
        return last > price if kind == "up" else last < price
    s = p.average(ref)
    k = [x / p.open[own] * price / s[at] for x in levels]  # the same distance, over the average
    top = np.where(p.ends, p.close / s, -np.inf)
    low = np.where(p.ends, p.close / s, np.inf)
    top, low = (np.where(np.isnan(x), y, x) for x, y in ((top, -np.inf), (low, np.inf)))
    if kind in ("break_up", "hold_below"):
        broken = ahead(top, size, "max")[at] > k[0]
        return broken if kind == "break_up" else ~broken
    if kind in ("break_down", "hold_above"):
        broken = ahead(low, size, "min")[at] < k[0]
        return broken if kind == "break_down" else ~broken
    if kind == "range":
        if levels:
            bottom, roof = k
        else:
            back = at - size
            bottom, roof = ahead(p.low, size, "min")[back], ahead(p.high, size, "max")[back]
        return (ahead(top, size, "max")[at] <= roof) & (ahead(low, size, "min")[at] >= bottom)
    high, deep = (
        np.where(np.isnan(x), y, x) for x, y in ((p.high / s, -np.inf), (p.low / s, np.inf))
    )
    if kind == "touch":
        if levels[0] > p.open[own]:
            return ahead(high, size, "max")[at] >= k[0]
        return ahead(deep, size, "min")[at] <= k[0]
    if kind == "first":
        won = np.zeros(at.size, bool)
        for j, i in enumerate(at):
            hit = [np.flatnonzero(p.high[i : i + size] >= x[j] if y > p.open[own]
                                  else p.low[i : i + size] <= x[j])
                   for x, y in zip(k, levels, strict=True)]  # fmt: skip
            won[j] = hit[0].size and (not hit[1].size or hit[0][0] < hit[1][0])
        return won
    raise ValueError(kind)


def alike(won: np.ndarray, vol: np.ndarray) -> np.ndarray:
    """Share won on the days nearest in volatility to each one, by rank."""
    n = won.size
    m = min(n, max(LEAST, round(ALIKE * n)))
    order = np.argsort(vol, kind="stable")
    total = np.r_[0, np.cumsum(won[order])]
    first = np.clip(np.arange(n) - m // 2, 0, n - m)
    out = np.empty(n)
    out[order] = (total[first + m] - total[first]) / m
    return out


def close_beyond(p: Prices, i: int, end: int, up: bool, name, from_high=False) -> int | None:
    """First daily close beyond a level, from bar `i` and before `end`."""
    c = p.close[i:end]
    lv = p.average(path(name))[i:end] if path(name) else level(p, i, name, from_high)
    hit = np.flatnonzero(p.ends[i:end] & (c > lv if up else c < lv))
    return i + int(hit[0]) if hit.size else None


def place(f: dict, get=prices) -> tuple[str, dict | None]:
    """The bet of a forecast on every day of the sample, or why it cannot be scored."""
    p = get(f["asset"])
    if p is None:
        return "no price", None
    start = -(-f["published"] // 300)
    fixed = None if isinstance(f["term"], int) else bar(date.fromisoformat(f["term"])) + DAY
    if (fixed or start + f["term"] * DAY) > p.first + p.n:
        return "ends in a sealed or missing period", None
    condition = f["condition"]
    if condition and condition["kind"] != "unless_break_up":
        q = get(condition.get("asset", f["asset"]))
        i, kind = start - q.first, condition["kind"]
        if "until" in condition or "within" in condition:
            if "within" in condition:
                end = (start // DAY + condition["within"]) * DAY
            else:
                end = bar(date.fromisoformat(condition["until"])) + DAY
            lv = condition["level"]
            low, high = lv if kind == "range" else (lv, lv)
            if kind != "hold_below" and close_beyond(q, i, end - q.first, False, low) is not None:
                return "condition not met", None
            if kind != "hold_above" and close_beyond(q, i, end - q.first, True, high) is not None:
                return "condition not met", None
            start = end
        else:
            end = (fixed or start + f["term"] * DAY) - q.first
            found = close_beyond(q, i, end, kind == "break_up", condition["level"])
            if found is None:
                return "condition not met", None
            start = q.first + found + 1
    size = fixed - start if fixed else f["term"] * DAY
    own = start - p.first
    if size <= 0:
        return "condition not met", None
    if own + size > p.n:
        return "ends in a sealed or missing period", None
    behind = max(PAST * DAY, size if f["kind"] == "range" and f["level"] is None else 0)
    if own < behind:
        return "no history", None

    names = f["level"] if isinstance(f["level"], list) else [f["level"]]
    levels = [level(p, own, x, f["from_high"]) for x in names if x is not None]
    ref = path(names[0])
    if np.isnan(levels).any():
        return "no history", None
    ratio = [x / p.open[own] for x in levels]
    if ratio:
        k, r = f["kind"], ratio[0]
        passed = {
            "touch": abs(r - 1) < 0.001, "first": abs(r - 1) < 0.001,
            "break_up": r <= 1, "hold_below": r <= 1, "break_down": r >= 1, "hold_above": r >= 1,
            "range": k == "range" and not ratio[0] < 1 < ratio[-1],
        }[k]  # fmt: skip
        if passed:
            return "level already passed", None

    low = max(START - p.first, behind)
    at = np.arange(own % p.step, p.n - size + 1, p.step)
    at = at[(at >= low) & ~np.isnan(p.average(ref)[at])]
    daily = np.log(p.open[own % DAY :: DAY])
    vol = pl.Series(np.r_[np.nan, np.diff(daily)]).fill_nan(None).rolling_std(PAST).to_numpy()
    day = at // DAY
    trend = np.r_[np.full(PAST, np.nan), daily[PAST:] - daily[:-PAST]][day] > 0
    vol = vol[day]
    won = outcomes(p, f["kind"], size, at, own, levels, ref)
    if condition and condition["kind"] == "unless_break_up":
        over = close_beyond(p, own, own + size, True, condition["level"])
        if over is not None and p.low[own : over + 1].min() > levels[0]:
            return "condition not met", None
    chance, same = alike(won, vol), np.empty(at.size)
    for side in (True, False):
        if (trend == side).any():
            same[trend == side] = alike(won[trend == side], vol[trend == side])
    side = {"up": 1, "down": -1}.get(f["kind"])
    if f["kind"] == "touch":
        side = 1 if ratio[0] > 1 else -1
    # one row per week of the calendar, so that every forecast can be moved the same weeks
    week = ((p.first + at) - (start - (start - START) // (7 * DAY) * 7 * DAY)) / (7 * DAY)
    table = np.full((3, WEEKS), np.nan)
    whole = (week == np.floor(week)) & (week >= 0) & (week < WEEKS)
    table[:, week[whole].astype(int)] = won[whole], chance[whole], same[whole]
    j = (start - START) // (7 * DAY)
    if j >= WEEKS or np.isnan(table[0, j]):
        return "no history", None
    return "scored", {
        "table": table,
        "week": j,
        "side": side,
        "with_trend": None if side is None else bool((side > 0) == trend[at == own][0]),
    }


def load() -> list[dict]:
    raw = LIST.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("the list is not the one that was closed")
    return [json.loads(line) for line in raw.decode().splitlines()]


def main_question(f: dict) -> bool:
    return f["kind"] != "ambiguous" and f["term_from"] != "none"


def quarter(f: dict) -> str:
    t = datetime.fromtimestamp(f["published"], UTC)
    return f"{t.year}Q{(t.month + 2) // 3}"


def moved(table: np.ndarray, week: np.ndarray, by: np.ndarray, base: int) -> np.ndarray:
    """Gap of each forecast (columns) in each map (rows), moved `by` weeks around the calendar."""
    to = (week + by) % WEEKS
    j = np.arange(week.size)
    return table[j, 0, to] - table[j, base, to]


def null(table, week, half, base: int, rng) -> tuple[np.ndarray, np.ndarray]:
    """Maps with each half-year moved on its own, and maps with everything moved together."""
    names, which = np.unique(half, return_inverse=True)
    apart = rng.integers(1, WEEKS, size=(MAPS, names.size))[:, which]
    together = np.arange(1, WEEKS)[:, None] * np.ones(week.size, int)
    return tuple(moved(table, week, by, base) for by in (apart, together))


def test(gap, blocks, apart, together, reps: int = REPS) -> dict:
    """The largest p-value of three methods; the interval is that of whole quarters."""
    ok = np.isfinite(gap)
    t = bootstrap_test(
        gap[ok], [b for b, k in zip(blocks, ok, strict=True) if k], "two-sided", reps, SEED
    )
    each = {"quarters": t["p"]}
    for name, m in (("random dates", apart), ("moved together", together)):
        # one part in a million: a map must not lose against itself by rounding
        each[name] = float((1 + (np.abs(m) >= abs(t["effect"]) - 1e-6).sum()) / (1 + m.size))
    return t | {"p": max(each.values()), "each": each}


def bets(keep=main_question) -> tuple[list[dict], Counter]:
    out, why = [], Counter()
    for f in load():
        if keep(f):
            status, b = place(f)
            why[status] += 1
            if b:
                out.append(f | b | {"quarter": quarter(f)})
    return out, why


def arrays(b: list[dict]):
    half = [f"{x['quarter'][:4]}{x['quarter'][-1] > '2'}" for x in b]
    return np.array([x["table"] for x in b]), np.array([x["week"] for x in b]), half


def random() -> None:
    """Prints nothing about the forecasts on their own dates."""
    if any(r["hypothesis"] == "H37.random" for r in registry.records()):
        sys.exit("the validation has already run")
    b, why = bets()
    table, week, half = arrays(b)
    blocks = [x["quarter"] for x in b]
    out = {"counts": dict(why), "forecasts": len(b), "quarters": len(set(blocks))}
    for name, base in (("chance", 1), ("trend", 2)):
        apart, together = null(table, week, half, base, np.random.default_rng(SEED))
        a, t = np.nanmean(apart, axis=1), np.nanmean(together, axis=1)
        p = np.array([test(g, blocks, a, t, 1000)["p"] for g in apart])
        out[name] = {
            "alarms": float((p < 0.05).mean()), "mean": float(a.mean()),
            "spread": float(a.std()), "spread together": float(t.std()),
            "detectable": float(2.8 * max(a.std(), t.std())),
        }  # fmt: skip
    out["passed"] = all(out[k]["alarms"] <= LIMIT and abs(out[k]["mean"]) <= 0.01
                        for k in ("chance", "trend"))  # fmt: skip
    print(json.dumps(out, indent=1))
    registry.log(
        "validation", "H37.random", {"maps": MAPS, "limit": LIMIT, "seed": SEED, "list": SHA}, out
    )


def group(asset: str) -> str:
    if asset == "BTC":
        return "bitcoin"
    if asset == "ETHBTC":
        return "ether against bitcoin"
    return "other coins" if asset in PAIRS else "other markets"


KINDS = {"up": "direction", "down": "direction", "range": "range"}
CUTS = {
    "asset": lambda x: group(x["asset"]),
    "kind": lambda x: KINDS.get(x["kind"], "level"),
    "term": lambda x: x["term_from"],
    "sure": lambda x: x["sure"],
    "side": lambda x: {1: "up", -1: "down", None: "none"}[x["side"]],
    "with the trend": lambda x: str(x["with_trend"]),
    "half": lambda x: "2021-2023" if x["published"] < HALF else "2024-2026",
}


def summary(b: list[dict]) -> dict:
    """Hits, chance and both gaps with their intervals by quarters."""
    now = np.array([x["table"][:, x["week"]] for x in b])
    blocks = [x["quarter"] for x in b]
    out = {"n": len(b), "hits": float(now[:, 0].mean()), "chance": float(now[:, 1].mean())}
    for name, base in (("gap", 1), ("gap_trend", 2)):
        t = bootstrap_test(now[:, 0] - now[:, base], blocks, "two-sided", REPS, SEED)
        out[name] = [round(t[k], 4) for k in ("effect", "ci_low", "ci_high")]
    return out


def score() -> None:
    records = registry.records()
    last = [r["results"] for r in records if r["hypothesis"] == "H37.random"]
    if not last or not last[-1]["passed"]:
        sys.exit("the validation did not pass")
    if any(r["hypothesis"] == "H37" for r in records):
        sys.exit("H37 has already run")
    b, why = bets()
    table, week, half = arrays(b)
    blocks = [x["quarter"] for x in b]
    out = {"counts": dict(why), "all": summary(b)}
    j = np.arange(len(b))
    for name, base in (("chance", 1), ("trend", 2)):
        maps = null(table, week, half, base, np.random.default_rng(SEED))
        gap = table[j, 0, week] - table[j, base, week]
        out[name] = test(gap, blocks, *(np.nanmean(m, axis=1) for m in maps))
    cuts = {c: {v: summary([x for x in b if cut(x) == v]) for v in sorted({cut(x) for x in b})}
            for c, cut in CUTS.items()}  # fmt: skip
    better = {k: out[k]["effect"] > 0 and out[k]["p"] < 0.05 for k in ("chance", "trend")}
    out["answers"] = {
        "beats chance": better["chance"],
        "adds to the trend": better["trend"],
        "in both halves": all(v["gap"][0] > 0 for v in cuts["half"].values()),
    }
    out["cuts"] = cuts
    # described: one voice per video, without the best three quarters, and terms set by the rule
    gap = table[j, 0, week] - table[j, 1, week]
    videos = (
        pl.DataFrame({"v": [x["video"] for x in b], "q": blocks, "g": gap})
        .group_by("v", "q")
        .agg(pl.col("g").mean())
        .sort("v")
    )
    out["one voice per video"] = bootstrap_test(
        videos["g"], videos["q"].to_list(), "two-sided", REPS, SEED
    )
    total = pl.DataFrame({"q": blocks, "g": gap}).group_by("q").agg(pl.col("g").sum())
    best = set(total.sort("g", "q", descending=True)["q"][:3])
    out["without the best three quarters"] = summary([x for x in b if x["quarter"] not in best])
    rest, rest_why = bets(lambda f: f["kind"] != "ambiguous" and f["term_from"] == "none")
    out["no term given"] = summary(rest) | {"counts": dict(rest_why)}
    print(json.dumps(out, indent=1))
    registry.log("test", "H37", {"reps": REPS, "maps": MAPS, "seed": SEED, "list": SHA}, out)


def count() -> None:
    limit = HOLDOUT_START.timestamp()
    out = {True: Counter(), False: Counter()}
    for f in load():
        if f["kind"] == "ambiguous":
            continue
        end = (
            f["published"] + f["term"] * 86400
            if isinstance(f["term"], int)
            else (
                datetime.fromisoformat(f["term"]).replace(tzinfo=UTC) + timedelta(days=1)
            ).timestamp()
        )
        g = group(f["asset"])
        if f["asset"] in OTHER:
            why = "sealed" if end > markets.RESEARCH_END.timestamp() else g
        else:
            why = "no price" if f["asset"] not in PAIRS else "sealed" if end > limit else g
        out[main_question(f)][why] += 1
    print("with a term:", dict(out[True]), "\nwithout:", dict(out[False]))


COMMANDS = {"download": download, "count": count, "random": random, "H37": score}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in COMMANDS:
        sys.exit(__doc__)
    COMMANDS[sys.argv[1]]()
