"""A blind exam of a reader of charts (PROTOCOL §36): 200 moments, their files and the score.

    uv run python -m src.exam build    # choose the moments and write the files, 5 min
    uv run python -m src.exam random   # validation on readers who answer at random, logged, first
    uv run python -m src.exam score    # the score, logged, once, after the last chart

Files, all under `DIR`. Bars are [open, high, low, close], oldest first, rescaled so that the last
price seen is 100:

    visible/001.json   {"id", "least_stop", "bars": {"1d", "4h", "1h"}}; `least_stop` is a fraction
    hidden/001.json    {"id", "bars": {"1h"}}, what follows; open it only once the answer is saved
    key.json           market, date and kind of every chart; not opened until the end
    answers.jsonl      one line per answer: {"id", "side": "buy" | "sell" | "none", "stop",
                       "objective", "confidence": 1-3, "recognised": bool}, prices as displayed
"""

import json
import sys
from datetime import timedelta

import numpy as np
import polars as pl

from src import registry
from src.data import DATA
from src.figures import COSTS, PATH, everywhere, frames, outcome, usable
from src.figures import SEED as DRAWN
from src.indicators import atr
from src.reversal import BARS, minutes
from src.stats import bootstrap_test

DIR = DATA / "scratch" / "examen"
SEED, SIGNALS = 360, 100
SEEN = {"1d": 250, "4h": 250, "1h": 200}  # bars
HISTORY = 100  # least daily bars before a moment
BEFORE, LIMIT = timedelta(days=12), timedelta(days=60)
FIGURES = ["head_shoulders", "double", "triangle", "wedge", "flag"]
POOL = 500  # random moments drawn per market, before the filters
REWARD = (1, 10)  # objective over stop
READERS, ALARMS = 2000, 0.058
GRID = [(d, s, k * s) for d in (1, -1) for s in (0.5, 1.0, 2.0) for k in (1, 2, 3, 5)]  # ATR(1d)
LEAST, EFFECT = 50, 0.2  # trades; R


def signals() -> pl.DataFrame:
    """The 1h signals of §17, without the examples that have been drawn."""
    found = pl.read_parquet(PATH).filter(tf="1h").sort("figure", "time", "symbol", "direction")
    drawn = [found.filter(figure=f).sample(3, seed=DRAWN) for f in [*FIGURES, "play"]]
    key = ["figure", "symbol", "time", "direction"]
    return found.select(key).join(pl.concat(drawn), on=key, how="anti")


def candidates(symbol: str) -> pl.DataFrame:
    """Usable moments of one market. `cost` is the round trip, as a fraction of the price."""
    f = frames(minutes(symbol))
    times = f["1h"]["time"].dt.cast_time_unit("ms")
    drawn = times.sample(min(POOL, len(times)), seed=SEED + sum(symbol.encode()))
    random = pl.DataFrame({"figure": "random", "symbol": symbol, "time": drawn, "direction": None})
    found = pl.concat([signals().filter(symbol=symbol), random], how="vertical_relaxed")
    time, days = pl.col("time"), f["1d"]["time"].dt.cast_time_unit("ms")
    found = found.with_columns(first=time - BEFORE, until=time + LIMIT, stop=pl.lit(1.0))
    known = days.search_sorted(found["time"], side="right")
    return usable(found.filter(known >= HISTORY), f, symbol).drop("first", "stop")


def choose(pool: pl.DataFrame, seed: int = SEED) -> pl.DataFrame:
    """The moments, in the order in which they are shown."""
    rng = np.random.default_rng(seed)
    rows = [r for r in pool.iter_rows(named=True)]
    rows = [rows[i] for i in rng.permutation(len(rows))]
    queues = {}
    for r in rows:
        queues.setdefault((r["figure"], r["group"]), []).append(r)
    chosen, times = [], {}

    def take(figure: str, group: str) -> bool:
        queue = queues.get((figure, group), [])
        while queue:
            r = queue.pop()
            taken = times.setdefault(r["symbol"], [])
            if all(abs(r["time"] - t) > LIMIT for t in taken):
                taken.append(r["time"])
                chosen.append(r)
                return True
        return False

    groups = sorted({r["group"] for r in rows})
    for g in groups:
        while len(chosen) < SIGNALS and take("play", g):
            pass
    while len(chosen) < SIGNALS:
        size = len(chosen)
        for f in FIGURES:
            for g in groups:
                if len(chosen) < SIGNALS:
                    take(f, g)
        if len(chosen) == size:
            raise ValueError("not enough signals")
    for g in [r["group"] for r in chosen]:
        if not take("random", g):
            raise ValueError(f"not enough random moments in {g}")

    place = rng.permutation(len(chosen))
    shown = pl.DataFrame(chosen, infer_schema_length=None).with_columns(place=place)
    # in each market, its places go in order of date
    shown = shown.sort("time").with_columns(id=pl.col("place").sort().over("symbol") + 1)
    return shown.drop("place").sort("id")


def listed(bars: pl.DataFrame, scale: float) -> list:
    return [[round(v * scale, 5) for v in r] for r in bars.select(BARS).iter_rows()]


def visible(m1: pl.DataFrame, time) -> tuple[dict, float, float]:
    """Bars made of the minutes closed at `time`, the last price, and the ATR(14) of the days
    already closed, as a fraction of that price."""
    past = m1.filter(pl.col("time") <= time, pl.col("time") > time - timedelta(days=500))
    f, last = frames(past), float(past["close"][-1])
    bars = {tf: listed(f[tf].tail(n), 100 / last) for tf, n in SEEN.items()}
    unit = f["1d"].sort("time").with_columns(unit=atr(14)).filter(pl.col("time") <= time)["unit"]
    return bars, last, float(unit[-1]) / last


def hidden(m1: pl.DataFrame, time, last: float) -> dict:
    after = m1.filter(pl.col("open_time") >= time, pl.col("open_time") < time + LIMIT)
    return {"1h": listed(frames(after)["1h"], 100 / last)}


def build() -> None:
    if (DIR / "answers.jsonl").exists():
        sys.exit("there are answers already: the charts stay as they are")
    shown = choose(everywhere(candidates))
    for part in ("visible", "hidden"):
        (DIR / part).mkdir(parents=True, exist_ok=True)
    key = []
    for (symbol,), g in shown.group_by("symbol", maintain_order=True):
        m1 = minutes(symbol)
        for r in g.iter_rows(named=True):
            bars, last, unit = visible(m1, r["time"])
            after = hidden(m1, r["time"], last)
            name = f"{r['id']:03}.json"
            seen = {"id": r["id"], "least_stop": round(COSTS * r["cost"], 6), "bars": bars}
            (DIR / "visible" / name).write_text(json.dumps(seen))
            (DIR / "hidden" / name).write_text(json.dumps({"id": r["id"], "bars": after}))
            key.append(r | {"price": last, "unit": unit})
    key = pl.DataFrame(key, infer_schema_length=None).sort("id")
    key.write_json(DIR / "key.json")
    kind = pl.when(figure="random").then(pl.lit("random")).otherwise(pl.lit("signal"))
    print(key.group_by(kind.alias("kind"), "group").len().sort("kind", "group"))
    print(key.group_by("figure").len().sort("figure"), key["symbol"].n_unique(), "markets")


def load_key() -> pl.DataFrame:
    at = pl.col("time", "until").str.to_datetime(time_unit="ms", time_zone="UTC")
    return pl.read_json(DIR / "key.json", infer_schema_length=None).with_columns(at)


def load_answers() -> pl.DataFrame:
    # every line counts for the types: the first hundred answers may all be "none", without prices
    return pl.read_ndjson(DIR / "answers.jsonl", infer_schema_length=None)


def results(key: pl.DataFrame, bets: pl.DataFrame) -> pl.DataFrame:
    """Gross result `r` of each bet: `id` of the chart, `side`, and `stop` and `objective` in ATR
    of its days. Null if the first price is already beyond a limit."""
    price, d = pl.col("price"), pl.col("side")
    placed = bets.join(key.drop("direction"), on="id").with_columns(
        direction=d,
        stop_at=price * (1 - d * pl.col("stop") * pl.col("unit")),
        objective_at=price * (1 + d * pl.col("objective") * pl.col("unit")),
    )
    parts = placed.partition_by("symbol", maintain_order=True)
    return pl.concat([outcome(minutes(p["symbol"][0]), p) for p in parts])


def random() -> None:
    """Readers who answer at random. Prints no mean of any side, group or kind of moment."""
    key = load_key()
    grid = pl.DataFrame(GRID, schema=["side", "stop", "objective"], orient="row").with_row_index(
        "k"
    )
    r = results(key, key.select("id").join(grid, how="cross")).sort("id", "k")
    r = r.with_columns(gap=pl.col("r") - pl.col("r").mean().over("group", "k"))
    gap = r["gap"].to_numpy().reshape(key.height, len(GRID))
    month = key["time"].dt.truncate("1mo").to_numpy()
    rng = np.random.default_rng(SEED)
    p, spread = [], []
    for n in range(READERS):
        played = np.flatnonzero(rng.random(key.height) < rng.uniform(0.4, 1))
        got = gap[played, rng.integers(0, len(GRID), played.size)]
        ok = np.isfinite(got)
        p.append(bootstrap_test(got[ok], month[played][ok].tolist(), seed=n)["p"])
        spread.append(got[ok].std())
    alarms = float(np.mean(np.array(p) < 0.05))
    two = [k for k, (_, s, g) in enumerate(GRID) if g == 2 * s]
    out = {"passed": alarms <= ALARMS, "alarms": alarms, "spread": round(float(np.mean(spread)), 3),
           "spread_at_2": round(float(np.nanstd(gap[:, two])), 3)}  # fmt: skip
    print(out)
    registry.log("validation", "exam.random", {"seed": SEED, "readers": READERS}, out)


def bets(key: pl.DataFrame, answers: pl.DataFrame) -> pl.DataFrame:
    """The trades of the reader, in ATR of the days of each chart. The first answer counts."""
    first = answers.unique("id", keep="first", maintain_order=True)
    if set(first["id"]) != set(key["id"]):
        raise ValueError("the exam is not finished")
    if not first["side"].is_in(["buy", "sell", "none"]).all():
        raise ValueError("unknown side")
    a = first.filter(pl.col("side") != "none", ~pl.col("recognised")).join(
        key.select("id", "unit", "cost"), on="id"
    )
    side = pl.when(pl.col("side") == "buy").then(1).otherwise(-1)
    a = a.with_columns(side=side).with_columns(
        risk=pl.col("side") * (100 - pl.col("stop")) / 100,
        gain=pl.col("side") * (pl.col("objective") - 100) / 100,
    )
    # prices are typed or drawn on a screen, hence the tolerance
    right = (pl.col("risk") >= COSTS * pl.col("cost") * 0.999) & (
        pl.col("gain") / pl.col("risk")
    ).is_between(REWARD[0] * 0.999, REWARD[1] * 1.001)
    wrong = a.filter(~right.fill_null(False))
    if wrong.height:
        raise ValueError(f"stop or objective out of the rules in {wrong['id'].to_list()}")
    unit = pl.col("unit")
    return a.select("id", "side", "confidence", stop=pl.col("risk") / unit,
                    objective=pl.col("gain") / unit)  # fmt: skip


def against(key: pl.DataFrame, trades: pl.DataFrame) -> pl.DataFrame:
    """Each trade with its result, and the mean and the hits of the same one on every chart of its
    group of markets."""
    trades = trades.join(key.select("id", "group"), on="id").rename({"id": "trade"})
    every = trades.join(key.select("id", "group"), on="group").drop("group")
    r = results(key, every).drop_nulls("r")
    hit = pl.col("r") > 0
    control = r.group_by("trade").agg(control=pl.col("r").mean(), control_hits=hit.mean())
    own = r.filter(pl.col("trade") == pl.col("id")).join(control, on="trade").sort("id")
    risk = pl.col("stop") * pl.col("unit")
    return own.with_columns(
        hit=hit, net=pl.col("r") - pl.col("cost") / risk, gap=pl.col("r") - pl.col("control")
    )


def verdict(n: int, t: dict) -> str:
    if n < LEAST:
        return "cannot be known"
    if t["p"] < 0.05:
        return "sees something"
    return "no sign of it" if t["ci_high"] < EFFECT else "cannot be known"


def score() -> None:
    if any(t["kind"] == "exam" for t in registry.records()):
        sys.exit("the exam has been scored")
    key, answers = load_key(), load_answers()
    own = against(key, bets(key, answers))
    t = bootstrap_test(own["gap"], own["time"].dt.truncate("1mo").to_list(), reps=10_000, seed=SEED)
    means = [pl.len(), pl.col("gap", "net", "hit", "control_hits").mean()]
    kind = pl.when(figure="random").then(pl.lit("random")).otherwise(pl.lit("signal"))
    own = own.with_columns(kind=kind)
    out = {"answer": verdict(own.height, t), **t, **own.select(means).row(0, named=True)}
    out["recognised"] = answers.unique("id", keep="first")["recognised"].sum()
    for c in ("confidence", "kind", "figure", "group"):
        out[f"by_{c}"] = own.group_by(c).agg(means).sort(c).to_dicts()
    print(json.dumps(out, indent=1))
    registry.log("exam", "exam", {"seed": SEED, "charts": key.height}, out)


if __name__ == "__main__":
    runs = {"build": build, "random": random, "score": score}
    if len(sys.argv) != 2 or sys.argv[1] not in runs:
        sys.exit(__doc__)
    runs[sys.argv[1]]()
