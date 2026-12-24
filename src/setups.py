"""H14 to H16, the price-action strategies (HYPOTHESES.md): their random baseline, the validation on
random books, and the registered test with its descriptions. Detectors and exits are those of
src/price_action.py; r is a trade's net return divided by its stop distance.

    uv run python -m src.setups random H14    # validation on random books, logged; before H14
    uv run python -m src.setups H14           # tests and logs H14 (run on a clean, committed tree)
"""

import argparse
import math
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from multiprocessing import get_context

import numpy as np
import polars as pl

from src import costs, registry
from src.backtest import exit_policies, scale_out, simulate, size, trail_bars, whole
from src.carry import (
    BOOKS,
    COMPONENTS,
    HL_COSTS,
    MAX_REJECTED,
    annual,
    best_months,
    criteria,
    periods,
)
from src.data import HOLDOUT_START, scan
from src.events import OUT
from src.price_action import MIN_STOP, PATH, K, load, signals, trades
from src.stats import bootstrap_test, calmar, max_drawdown, sharpe, sortino
from src.trend import against_bitcoin
from src.universe import UNIVERSE

# setup, strategy trial number, seed: s for the symbols, s + 1 for the books, 100,000 s + book for
# the bootstraps
STRATEGIES = {"H14": ("pullback", 4, 141), "H15": ("retest", 5, 151), "H16": ("trap", 6, 161)}
START = datetime(2020, 2, 1, tzinfo=UTC)
CONTROLS, OFFSETS = 100, 50  # random entries per signal; shifted copies of the calendar
RISK, MAX_LEVERAGE = 0.005, 3.0
MIN_SIGNALS = 20  # a symbol counts for stability from here on
SIGNAL = -1  # `k` of a signal's own trade; its random entries have 0 to CONTROLS - 1
KEYS = ["policy", "symbol", "signal", "k"]
ENTRY = ["signal", "k", "setup", "symbol", "time", "direction", "stop", "objective"]
SCHEMA = dict(zip(ENTRY, [pl.Int64, pl.Int64, pl.String, pl.String, pl.Datetime("ms", "UTC"),
                          pl.Int64, pl.Float64, pl.Float64], strict=True))  # fmt: skip


def background(setup: str, direction: int) -> pl.Expr:
    """The setup's line on direction, for 15m bars with the 4h and 1d structure."""
    t4, t1 = pl.col("trend_4h") * direction, pl.col("trend_1d") * direction
    return {
        "pullback": (t4 == 1) & (t1 >= 0),
        "retest": t1 == 1,
        "trap": (t4 == 0) & (t1 >= 0),
    }[setup]


def bars(ctx: pl.DataFrame, member: pl.DataFrame) -> pl.DataFrame:
    """The tradable 15m closes of the months in which the symbol is in the universe, with the
    structure and ATR(1h)/close known then."""
    return (
        ctx.filter("tradable")
        .with_columns(month=pl.col("time").dt.truncate("1mo"), a=pl.col("atr_1h") / pl.col("close"))
        .join(member, on=["symbol", "month"], how="semi")
        .select("symbol", "time", "trend_4h", "trend_1d", "a")
        .drop_nulls("a")
        .sort("time")
    )


def matched(found: pl.DataFrame, b: pl.DataFrame, setup: str, free: bool = False) -> pl.DataFrame:
    """The random baseline of one symbol's signals: for each, CONTROLS closes evenly spaced over
    those with its background (over all of them if `free`), with its stop and objective in ATR(1h).
    Closes where that stop would be nearer than MIN_STOP are left out."""
    out = [pl.DataFrame(schema=SCHEMA)]
    for (d,), s in found.join(b.select("time", at="a"), on="time").group_by("direction"):
        ok = b if free else b.filter(background(setup, d))
        a = ok["a"].to_numpy()
        for r in s.iter_rows(named=True):
            allowed = np.flatnonzero(r["stop"] * a / r["at"] >= MIN_STOP)
            phase = r["signal"] * 0.6180339887 % 1  # each signal starts at its own point
            u = (phase + np.arange(CONTROLS)) / CONTROLS
            j = allowed[(u * len(allowed)).astype(int)]
            x = pl.Series(a[j] / r["at"])
            out.append(
                pl.select(
                    signal=pl.lit(r["signal"], pl.Int64), k=pl.int_range(CONTROLS),
                    setup=pl.lit(setup), symbol=pl.lit(r["symbol"]), time=ok["time"].gather(j),
                    direction=pl.lit(d, pl.Int64), stop=r["stop"] * x,
                    objective=r["objective"] * x,
                )
            )  # fmt: skip
    return pl.concat(out)


def shifted(found: pl.DataFrame, b: pl.DataFrame, setup: str, seed: int) -> pl.DataFrame:
    """The pool of the random books: the dates of all the signals moved by a common offset `k`,
    wrapping around the period. The symbol is drawn among those of `b` whose background fits the
    direction at the new date, or at the next close with any; no symbol and close repeat within an
    offset. Stop and objective keep their size in ATR(1h)."""
    start, end = (int(x.timestamp() * 1000) for x in (START, HOLDOUT_START))
    rng, sides = np.random.default_rng(seed), {}
    for d in (1, -1):
        ok = b.filter(background(setup, d)).sort("time", "symbol")
        t = ok["time"].dt.epoch("ms").to_numpy()
        sides[d] = t, ok["a"].to_numpy(), ok["symbol"].to_list()
    signal = found.join(b.select("symbol", "time", at="a"), on=["symbol", "time"])
    rows = []
    for k in range(OFFSETS):
        move, used = int((k + 0.5) / OFFSETS * (end - start)), set()
        for r in signal.sort("time", "signal").iter_rows(named=True):
            t, a, symbols = sides[r["direction"]]
            now = start + (int(r["time"].timestamp() * 1000) - start + move) % (end - start)
            i, free = np.searchsorted(t, now) % len(t), []
            while not free:
                stop = np.searchsorted(t, t[i], "right")
                free = [j for j in range(i, stop) if (symbols[j], t[j]) not in used
                        and r["stop"] * a[j] / r["at"] >= MIN_STOP]  # fmt: skip
                i = stop % len(t)
            j = int(rng.choice(free))
            used.add((symbols[j], t[j]))
            x = a[j] / r["at"]
            rows.append((r["signal"], k, setup, symbols[j], int(t[j]), r["direction"],
                         r["stop"] * x, r["objective"] * x))  # fmt: skip
    raw = pl.DataFrame(rows, schema=SCHEMA | {"time": pl.Int64}, orient="row")
    return raw.cast(SCHEMA)


def unfiltered(ctx: pl.DataFrame, setup: str) -> pl.DataFrame:
    """The detector without its conditions on the 4h and 1d structure: each direction is searched
    on bars whose structure always allows it."""
    out = []
    for d in (1, -1):
        trend = pl.lit(0 if setup == "trap" else d)
        s = signals(ctx.with_columns(trend_4h=trend, trend_1d=trend))
        out.append(s.filter(pl.col("setup") == setup, pl.col("direction") == d))
    return pl.concat(out).sort("time", "direction")


def menu(entries: pl.DataFrame, hold: int) -> pl.DataFrame:
    """The entries under the other exits of FOUNDATIONS §6, with the strategy's time limit."""
    x4 = scale_out(entries, [(1.0, None)]).with_columns(policy=pl.lit("X4 time only"))
    return pl.concat([x4, exit_policies(entries)], how="diagonal").with_columns(hold=pl.lit(hold))


def run(legs: pl.DataFrame) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Simulate one symbol's legs: the trades, with r before and after costs, and the legs of the
    signals themselves, which `returns` needs."""
    symbol = legs["symbol"][0]
    done = simulate(legs, trail_bars(scan("bars/1h", [symbol]).collect(), K))
    about = legs.unique(KEYS).select(*KEYS, "direction", "stop", decided="time")
    trade = whole(done, KEYS).join(about, on=KEYS).with_columns(
        r=pl.col("net") / pl.col("stop"), gross_r=pl.col("gross") / pl.col("stop")
    )  # fmt: skip
    return trade.sort(KEYS), done.filter(pl.col("k") == SIGNAL).sort(*KEYS, "target")


def registered(entries: pl.DataFrame) -> pl.DataFrame:
    return trades(entries).with_columns(policy=pl.lit("registered"))


def play(symbol: str, setup: str, found: pl.DataFrame) -> tuple[pl.DataFrame, pl.DataFrame]:
    """One symbol's signals and their baselines under the registered management and under the other
    exits, and the same for the detector without its higher-timeframe filter."""
    ctx, own = load(symbol), found.filter(pl.col("symbol") == symbol)
    b = bars(ctx, pl.read_parquet(UNIVERSE))
    loose = unfiltered(ctx, setup).join(b.select("time"), on="time").with_row_index("signal")
    legs = []
    for s, free in ((own, False), (loose.cast({"signal": pl.Int64}), True)):
        if s.is_empty():
            continue
        e = pl.concat([s.with_columns(k=pl.lit(SIGNAL, pl.Int64)).select(ENTRY),
                       matched(s, b, setup, free)])  # fmt: skip
        mine = registered(e)
        legs += [mine.with_columns(policy=pl.lit("no filter"))] if free else [
            mine, menu(e, mine["hold"][0])
        ]  # fmt: skip
    if not legs:
        return pl.DataFrame(), pl.DataFrame()
    return run(pl.concat(legs, how="diagonal"))


def baseline(symbol: str, setup: str, found: pl.DataFrame) -> pl.DataFrame:
    """The baseline's trades under the registered management only."""
    b = bars(load(symbol), pl.read_parquet(UNIVERSE))
    return run(registered(matched(found.filter(pl.col("symbol") == symbol), b, setup)))[0]


def everywhere(work, symbols: list[str], *args) -> list:
    """`work(symbol, *args)` for every symbol, on 4 processes."""
    with ProcessPoolExecutor(4, mp_context=get_context("spawn")) as pool:
        return [f.result() for f in [pool.submit(work, s, *args) for s in symbols]]


def members() -> list[str]:
    return pl.read_parquet(UNIVERSE)["symbol"].unique().sort().to_list()


def load_bars(symbol: str) -> pl.DataFrame:
    return bars(load(symbol), pl.read_parquet(UNIVERSE))


def play_pool(symbol: str, pool: pl.DataFrame) -> pl.DataFrame:
    return run(registered(pool.filter(pl.col("symbol") == symbol)))[0]


def detected(setup: str) -> pl.DataFrame:
    """The setup's signals, numbered as in the file of src.price_action."""
    s = pl.read_parquet(PATH).with_row_index("signal").cast({"signal": pl.Int64})
    return s.filter(pl.col("setup") == setup)


def validate(pool: pl.DataFrame, base: pl.DataFrame, seed: int, books: int = BOOKS) -> dict:
    """Random books made of the pool's months, without any advantage by construction. The pool must
    earn nothing gross, and each test may reject at 5 % in at most MAX_REJECTED of the books. As in
    the rehearsal, the books risk RISK per trade without the cap on open notional."""
    own = base.group_by("symbol", "direction").agg(own=pl.col("r").mean())
    side = base.group_by("direction").agg(side=pl.col("r").mean())
    x = pool.join(own, on=["symbol", "direction"], how="left").join(side, on="direction")
    x = x.sort("k", "signal")
    r = x["r"].to_numpy()
    excess = (x["r"] - x["own"].fill_null(x["side"])).to_numpy()
    first = pl.datetime_range(START, HOLDOUT_START, "1mo", closed="left", eager=True)
    starts = first.dt.epoch("d").to_numpy()
    m = np.searchsorted(starts, x["decided"].dt.epoch("d").to_numpy(), "right") - 1
    late = x["exit_time"].dt.epoch("d").to_numpy() - starts[m]  # days into its month, at the exit
    days = pl.datetime_range(START, HOLDOUT_START, "1d", closed="left", eager=True)
    labels = days.dt.strftime("%Y-%m")

    gross, n = np.bincount(m, x["gross_r"], len(starts)), np.bincount(m, minlength=len(starts))
    mean = gross.sum() / n.sum()
    se = math.sqrt(((gross - n * mean) ** 2).sum()) / n.sum()
    cells = [[np.flatnonzero((m == i) & (x["k"].to_numpy() == k)) for k in range(OFFSETS)]
             for i in range(len(starts))]  # fmt: skip
    rng, r, excess = np.random.default_rng(seed + 1), r - r.mean(), excess - excess.mean()
    rows = []
    for i in range(books):
        months, offsets = rng.integers(0, len(starts), len(starts)), rng.integers(
            0, OFFSETS, len(starts)
        )  # fmt: skip
        drawn = [cells[a][b] for a, b in zip(months, offsets, strict=True)]
        j, at = np.concatenate(drawn), np.repeat(np.arange(len(starts)), [len(c) for c in drawn])
        day = starts[at] - starts[0] + late[j]
        daily = RISK * np.bincount(day, r[j], len(days) + 40)[: len(days)]
        t = criteria(daily, labels, seed=100_000 * seed + i)
        p = bootstrap_test(excess[j], at, "greater", seed=100_000 * seed + i)["p"]
        rows.append({"p_psr": 1 - t["psr"], "p_bootstrap": t["bootstrap_p"], "p_excess": p,
                     "ratio": t["variance_ratio_28d"]})  # fmt: skip
    b = pl.DataFrame(rows)
    rejected = {c: float((b[c] < 0.05).mean()) for c in ("p_psr", "p_bootstrap", "p_excess")}
    return {
        "pool_trades": len(r), "gross_r": mean, "gross_r_se": se, "net_r": x["r"].mean(),
        "excess_r": (x["r"] - x["own"].fill_null(x["side"])).mean(),
        "variance_ratio_28d": b["ratio"].mean(), "rejected": rejected,
        "passed": bool(abs(mean) <= 2 * se and max(rejected.values()) <= MAX_REJECTED),
    }  # fmt: skip


def random_books(name: str) -> None:
    setup, _, seed = STRATEGIES[name]
    found = detected(setup)
    own = found["symbol"].unique().sort().to_list()
    base = pl.concat(everywhere(baseline, own, setup, found))
    pool = shifted(found, pl.concat(everywhere(load_bars, members())), setup, seed)
    played = pl.concat(everywhere(play_pool, pool["symbol"].unique().sort().to_list(), pool))
    results = {"signals": found.height} | validate(played, base, seed)
    config = {"setup": setup, "books": BOOKS, "max_rejected": MAX_REJECTED, "start": START,
              "offsets": OFFSETS, "controls": CONTROLS, "risk": RISK, "reps": 2000,
              "seeds": f"symbols {seed}, books {seed + 1}, "
                       f"bootstrap = {100_000 * seed} + book index"}  # fmt: skip
    registry.log("validation", f"{name}.random_books", config, results)
    print(results)


def returns(legs: pl.DataFrame) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Daily components on a constant capital, each trade booked whole on the day of its last exit
    and days without exits at zero; and the sized legs."""
    s = size(legs, MAX_LEVERAGE, RISK).with_columns(
        open_time=pl.col("exit_time").max().over("symbol", "signal").dt.truncate("1d"),
        long=pl.when(pl.col("direction") > 0).then("gross").otherwise(0.0),
        traded=pl.lit(2.0),
    )
    r = s.group_by("open_time").agg((pl.col(COMPONENTS) * pl.col("size")).sum())
    days = pl.datetime_range(START, HOLDOUT_START, "1d", closed="left", time_unit="ms", eager=True)
    out = pl.DataFrame({"open_time": days}).join(r, on="open_time", how="left").fill_null(0.0)
    return out.sort("open_time"), s


def score(rows: pl.DataFrame) -> pl.DataFrame:
    """Each signal's trade with its excess: its r minus the mean r of its random entries."""
    base = rows.filter(pl.col("k") != SIGNAL).group_by("symbol", "signal")
    return (
        rows.filter(pl.col("k") == SIGNAL)
        .join(base.agg(base=pl.col("r").mean()), on=["symbol", "signal"])
        .with_columns(excess=pl.col("r") - pl.col("base"),
                      month=pl.col("decided").dt.strftime("%Y-%m"))
        .sort("decided", "symbol")
    )  # fmt: skip


def summary(rows: pl.DataFrame, legs: pl.DataFrame) -> dict:
    """What every set of trades reports: r, its excess, and the Sharpe ratio of its daily net."""
    s = score(rows)
    return {
        "trades": s.height,
        "net_r": bootstrap_test(s["r"], s["month"]), "gross_r": s["gross_r"].mean(),
        "baseline_r": s["base"].mean(), "excess": bootstrap_test(s["excess"], s["month"]),
        "winners": float((s["net"] > 0).mean()),
        "sharpe": sharpe(returns(legs)[0]["net"].to_numpy()),
    }  # fmt: skip


def evaluate(rows: pl.DataFrame, legs: pl.DataFrame, trial: int) -> dict:
    """The registered criteria on the strategy's own trades and baseline, and its descriptions."""
    s, (r, sized) = score(rows), returns(legs)
    net = r["net"].to_numpy()
    vol, mdd = float(net.std(ddof=1) * math.sqrt(365)), max_drawdown(net)
    t = criteria(net, r["open_time"].dt.strftime("%Y-%m"), trial=trial)
    excess = bootstrap_test(s["excess"], s["month"])
    by_year = r.group_by(year=pl.col("open_time").dt.year()).agg(net=pl.col("net").mean() * 365)
    complete = by_year.filter(pl.col("year").is_between(2021, 2025))
    by_symbol = s.group_by("symbol").agg(n=pl.len(), excess=pl.col("excess").mean()).sort("symbol")
    counted = by_symbol.filter(pl.col("n") >= MIN_SIGNALS)
    checks = {
        "1 deflated sharpe": t["dsr"] > 0.95,
        "2 net bootstrap": t["bootstrap_p"] < 0.05,
        "3 excess bootstrap": excess["p"] < 0.05,
        "4 trades": s.height >= 100,
        "4 drawdown": mdd <= 2 * vol,
        "5 years": float((complete["net"] > 0).mean()) >= 2 / 3,
        "5 symbols": counted.height > 0 and float((counted["excess"] > 0).mean()) >= 2 / 3,
    }

    points = sized.group_by("symbol").agg(net=(pl.col("size") * pl.col("net")).sum()).sort("net")
    without = {x: float(returns(legs.filter(pl.col("symbol") != x))[0]["net"].mean() * 365)
               for x in points["symbol"].sort()}  # fmt: skip
    worst = min(without, key=without.get)
    hours = (pl.col("exit_time") - pl.col("entry_time")).dt.total_minutes() / 60
    btc = scan("klines/1d", ["BTCUSDT"]).select("symbol", "open_time", "close").collect()
    move = btc.sort("open_time").with_columns(btc=pl.col("close").pct_change())
    listed = pl.read_parquet(costs.MAPPING).select("symbol", "first_hl", "last_hl")
    now = rows.join(listed, on="symbol").filter(
        pl.col("decided") >= HL_COSTS, pl.col("k") == SIGNAL,
        pl.col("decided").is_between(pl.col("first_hl"), pl.col("last_hl")),
    ).select("symbol", "signal")  # fmt: skip
    their = [x.join(now, on=["symbol", "signal"], how="semi") for x in (rows, legs)]
    recent = returns(their[1])[0].filter(pl.col("open_time") >= HL_COSTS)
    return {
        "checks": {k: bool(v) for k, v in checks.items()},
        "confirmed": bool(all(checks.values())),
        "days": len(net), "tests": t, "max_drawdown": mdd, "volatility": vol,
        "years": by_year.sort("year").to_dicts(), "symbols": counted.to_dicts(),
    } | summary(rows, legs) | {
        "annual": annual(r), "sortino": sortino(net), "calmar": calmar(net),
        "median_r": s["r"].median(), "best_r": s["r"].top_k(5).to_list(),
        "exits": dict(sorted(legs["reason"].value_counts().iter_rows())),
        "hours": s.select(hours.mean()).item(),
        "exposure": sized.select((pl.col("size") * hours).sum()).item() / (24 * len(net)),
        "size_kept": sized["size"].sum() / (RISK * sized["weight"] / sized["stop"]).sum(),
        "best_months": best_months(r), "periods": periods(r),
        "by_direction": {
            {1: "long", -1: "short"}[d]: {"trades": g.height, "net_r": g["r"].mean(),
                                          "excess": g["excess"].mean(),
                                          "winners": float((g["net"] > 0).mean())}
            for (d,), g in s.group_by("direction")
        },
        "tradable_only": summary(*their) | {
            "annual": annual(recent), "best_months": best_months(recent)},
        "btc_correlation": r.join(move, on="open_time").select(pl.corr("net", "btc")).item(),
        "bitcoin": against_bitcoin(r, btc),
        "largest": points.head(5).to_dicts() + points.tail(5).to_dicts(),
        "btc_eth": points.filter(pl.col("symbol").is_in(["BTCUSDT", "ETHUSDT"])).to_dicts(),
        "without_one_min": without[worst], "without_one_worst": worst,
        "without_one_negative": sum(x <= 0 for x in without.values()),
    }  # fmt: skip


def outcome(name: str, found: pl.DataFrame) -> tuple[dict, pl.DataFrame, pl.DataFrame]:
    """Every result of one strategy on `found`, with its trades and the signals' legs."""
    setup, trial, _ = STRATEGIES[name]
    parts = [p for p in everywhere(play, members(), setup, found) if p[0].width]
    rows, legs = (pl.concat(x, how="diagonal") for x in zip(*parts, strict=True))
    part = {p: (rows.filter(pl.col("policy") == p), legs.filter(pl.col("policy") == p))
            for p in rows["policy"].unique().sort()}  # fmt: skip
    results = {"signals": found.height} | evaluate(*part.pop("registered"), trial)
    return results | {"variations": {p: summary(*x) for p, x in part.items()}}, rows, legs


def strategy(name: str) -> None:
    setup, trial, _ = STRATEGIES[name]
    results, rows, legs = outcome(name, detected(setup))
    rows.write_parquet(OUT / f"{name}_trades.parquet")
    legs.write_parquet(OUT / f"{name}_legs.parquet")
    mine = legs.filter(pl.col("policy") == "registered")
    others = {}
    for other in STRATEGIES:
        path = OUT / f"{other}_legs.parquet"
        if other < name and path.exists():
            its = pl.read_parquet(path).filter(pl.col("policy") == "registered")
            pair = [returns(x)[0]["net"].to_numpy() for x in (mine, its)]
            others[other] = float(np.corrcoef(*pair)[0, 1])
    results["batch_correlation"] = others
    config = {"setup": setup, "start": START, "universe": "top 10", "controls": CONTROLS,
              "risk": RISK, "max_leverage": MAX_LEVERAGE, "min_signals": MIN_SIGNALS,
              "reps": 2000, "seed": 0, "strategy_trial": trial}  # fmt: skip
    registry.log("trial", name, config, results)
    for k, v in results.items():
        print(k, v)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("run", nargs="+", metavar="[random] H14|H15|H16")
    match ap.parse_args().run:
        case ["random", name] if name in STRATEGIES:
            random_books(name)
        case [name] if name in STRATEGIES:
            strategy(name)
        case other:
            ap.error(f"unknown run: {other}")


if __name__ == "__main__":
    main()
