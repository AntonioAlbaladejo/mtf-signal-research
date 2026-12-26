"""H24: is the reversal system of PROTOCOL §15 better than random entries, and does it make money?

    uv run python -m src.reversal_map random    # the whole map on series without direction, logged
    uv run python -m src.reversal_map H24       # the map, logged, once

Results are in units of what each trade risks (R). A signal is compared with the mean of CONTROLS
random entries in the same symbol and direction while an idea of the large timeframe is alive, with
its stop and objectives in the same number of ATR of that timeframe.
"""

import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from multiprocessing import get_context

import numpy as np
import polars as pl

from src import bonds, costs, markets, premia, registry
from src import reversal as R
from src.data import scan
from src.events import OUT
from src.level_map import crypto_costs
from src.stats import block_t, bootstrap_difference, bootstrap_test, fdr
from src.universe import UNIVERSE

CONTROLS = 40
# Stop and objective of the entries that compare the steps, in ATR of the large timeframe: about the
# medians of the signals, the same for every step
STEP_STOP, STEP_END = 0.38, 0.23
STEPS = ["free", "level", "turns", "retraced", "signals"]
CELLS = [("day", g) for g in ("crypto", "currencies", "indices", "gold", "silver")]
CELLS += [("swing", "all")]
QUESTIONS = ["whole_random", "parts_random", "parts_whole"]
Q, REPS = 0.05, 10_000
SEED, HISTORIES = 2400, 200  # of the registered validation
MAX_REJECTED, MAX_CELL = 0.06, 0.12
MIN_YEAR, MIN_SYMBOL = 10, 20  # signals for a year or a symbol to count in the stability
PROMISED = 1.25  # least reward that users of such rules report


def matched(found: pl.DataFrame, pool: pl.DataFrame) -> pl.DataFrame:
    """The random entries of each signal, evenly spaced over `pool`, with its limits in ATR."""
    out = []
    for (style, d), g in found.group_by("style", "direction", maintain_order=True):
        same = pool.filter(pl.col("style") == style, pl.col("direction") == d).sort("time")
        phase = g["signal"].to_numpy() * 0.6180339887 % 1  # each signal starts at its own point
        u = (phase[:, None] + np.arange(CONTROLS)) / CONTROLS
        at = same[(u * same.height).astype(int).ravel()]
        limits = ["stop", "end", "start", "bottom"]
        r = g.select("signal", *limits, was="price", size="atr")
        r = r[np.repeat(np.arange(g.height), CONTROLS)]
        size = pl.col("atr") / pl.col("size")
        out.append(
            pl.concat([at, r], how="horizontal").select(
                "style", "symbol", "time", "direction", "price", "signal",
                *((pl.col("price") + (pl.col(c) - pl.col("was")) * size).alias(c) for c in limits),
            )
        )  # fmt: skip
    return pl.concat(out) if out else found.clear()


def play(symbol: str, seed: int | None) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Signals with their result and that of their random entries, and every step's `whole`."""
    m1 = R.minutes(symbol)
    if seed is not None:
        m1 = R.signless(m1, seed, common=True)
    f = R.frames(m1)
    found, _, moments = R.detect(f, symbol)
    found, moments = R.member(found).with_row_index("signal"), R.member(moments)
    base = R.exits(m1, f, matched(found, moments.filter(pl.col("step") == "level")))
    base = base.group_by("signal").agg(
        base_whole=pl.col("whole").mean(), base_parts=pl.col("parts").mean()
    )
    signals = R.exits(m1, f, found).join(base, on="signal", how="left", maintain_order="left")
    side = pl.col("direction") * pl.col("atr")
    end = pl.col("price") + STEP_END * side
    steps = moments.filter(pl.col("style") == "day").with_columns(
        stop=pl.col("price") - STEP_STOP * side, end=end, start=end, bottom=end
    )
    steps = R.exits(m1, f, steps).select("symbol", "time", "direction", "step", "whole")
    return signals.drop("signal"), steps.drop_nulls()


def panels(seeds: list[int | None], keep: bool = True) -> None:
    """Write the signals and steps of the real history (None) or of random ones."""
    months = pl.read_parquet(UNIVERSE).filter(pl.col("month").cast(pl.Date) < R.CRYPTO_END.date())
    symbols = markets.RESEARCH + months["symbol"].unique().sort().to_list()
    todo = [s for s in seeds if not (keep and path("steps", s).exists())]
    for start in range(0, len(todo), 10):
        # new workers now and then, because their memory grows with every history
        with ProcessPoolExecutor(4, mp_context=get_context("spawn")) as pool:
            for seed in todo[start : start + 10]:
                parts = zip(*pool.map(play, symbols, [seed] * len(symbols)), strict=True)
                for name, p in zip(("signals", "steps"), parts, strict=True):
                    by_group = pl.col("symbol").map_elements(R.group, return_dtype=pl.String)
                    pl.concat(p).with_columns(group=by_group).write_parquet(path(name, seed))


def path(name: str, seed: int | None):
    folder = OUT / "reversal_map"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{'real' if seed is None else seed}_{name}.parquet"


def month(df: pl.DataFrame) -> list:
    return df["time"].dt.truncate("1mo").to_list()


def differences(signals: pl.DataFrame) -> pl.DataFrame:
    return signals.drop_nulls(["whole", "base_whole"]).with_columns(
        whole_random=pl.col("whole") - pl.col("base_whole"),
        parts_random=pl.col("parts") - pl.col("base_parts"),
        parts_whole=pl.col("parts") - pl.col("whole"),
    )


def pick(df: pl.DataFrame, style: str, name: str) -> pl.DataFrame:
    df = df.filter(pl.col("style") == style)
    return df if name == "all" else df.filter(pl.col("group") == name)


def excess(steps: pl.DataFrame) -> pl.DataFrame:
    """Each step's result less the mean of the `free` entries of its symbol and direction."""
    free = steps.filter(pl.col("step") == "free").group_by("symbol", "direction")
    steps = steps.join(free.agg(usual=pl.col("whole").mean()), on=["symbol", "direction"])
    return steps.with_columns(excess=pl.col("whole") - pl.col("usual"))


def evaluate(signals: pl.DataFrame, steps: pl.DataFrame, reps: int = REPS) -> list[dict]:
    """Every cell with its interval, its p-value and whether it is a discovery."""
    d, out = differences(signals), []
    for style, name in CELLS:
        g = pick(d, style, name)
        for q in QUESTIONS:
            t = bootstrap_test(g[q], month(g), "two-sided", reps)
            t["p_boot"], t["p_t"] = t["p"], block_t([(g[q], month(g))])
            out.append({"cell": f"{style} {name}", "question": q} | t | stable(g, q, style))
    e = excess(steps)
    for before, after in zip(STEPS, STEPS[1:], strict=False):
        a, b = (e.filter(pl.col("step") == s) for s in (after, before))
        t = bootstrap_difference(a["excess"], month(a), b["excess"], month(b), "two-sided", reps)
        both = [(x["excess"], month(x)) for x in (a, b)]
        t["p_boot"], t["p_t"] = t["p"], block_t(both, (1, -1))
        out.append({"cell": "day all", "question": f"{after}-{before}"} | t)
    for c in out:
        c["p"] = max(c["p_boot"], c["p_t"])
    for c, found in zip(out, fdr([c["p"] for c in out], Q), strict=True):
        c["discovery"] = found
    return out


def stable(g: pl.DataFrame, q: str, style: str) -> dict:
    """Share of periods and symbols with the sign of the mean. Swing has too few signals a year,
    so its periods are the four quarters of its signals in order of time."""
    if style == "day":
        periods = g.group_by(pl.col("time").dt.year()).agg(pl.col(q).mean(), n=pl.len())
        periods = periods.filter(pl.col("n") >= MIN_YEAR)
    else:
        g = g.sort("time", "symbol").with_row_index("i")
        periods = g.group_by(pl.col("i") * 4 // g.height).agg(pl.col(q).mean())
    symbols = g.group_by("symbol").agg(pl.col(q).mean(), n=pl.len())
    symbols = symbols.filter(pl.col("n") >= MIN_SYMBOL)
    share = {
        name: float((x[q].sign() == np.sign(g[q].mean())).mean()) if x.height else None
        for name, x in (("periods", periods), ("symbols", symbols))
    }
    return share | {"stable": all(s is None or s >= 2 / 3 for s in share.values())}


def settlements() -> pl.DataFrame:
    """What a long pays (`rate`) and what either side pays on top (`markup`), as a fraction of the
    position, at each settlement: Binance's funding, or a night of a contract for difference."""
    coins = pl.read_parquet(UNIVERSE)["symbol"].unique().to_list()
    coin = scan("fundingRate", coins).filter(pl.col("time") < R.CRYPTO_END).collect()
    coin = coin.select("symbol", pl.col("time").dt.round("1h"), rate="funding_rate", markup=0.0)
    known = premia.rates(premia._raw(), bonds._raw())
    known["HKD"] = known["USD"]  # pegged to the dollar, and no series of its own on disk
    nights = pl.date_range(date(2002, 12, 1), R.MAP_END.date(), "1d", eager=True)
    out = [coin]
    for m in markets.RESEARCH:
        df = pl.DataFrame({"symbol": m, "date": nights}).join_asof(known[m[3:]], on="date")
        if m in markets.CURRENCIES:
            earned = known[m[:3]].rename({"rate": "earned"})
            df = df.join_asof(earned, on="date").with_columns(pl.col("rate") - pl.col("earned"))
        at = pl.col("date").cast(pl.Datetime("ms")).dt.offset_by("17h")
        out.append(
            df.select(
                "symbol",
                time=at.dt.replace_time_zone(markets.NY).dt.convert_time_zone("UTC"),
                rate=pl.col("rate") / 365,
                markup=pl.lit(markets.FINANCING[m] / 365),
            )
        )
    return pl.concat(out, how="vertical_relaxed")


def net(signals: pl.DataFrame) -> pl.DataFrame:
    """Results after fees, spread and slippage (`cost`) and financing, in R."""
    fees = {m: markets.round_trip(m) for m in markets.RESEARCH} | crypto_costs()
    due = settlements()
    paid = []
    for at in R.CLOSED:
        held = 0
        for name, sign in (("rate", signals["direction"]), ("markup", 1)):
            cum = costs.cumulative(due.select("symbol", "time", rate=name))
            held += sign * (costs.cum_at(cum, signals, at) - costs.cum_at(cum, signals, "time"))
        paid.append(held / signals["risk"])
    return signals.with_columns(
        cost=pl.col("symbol").replace_strict(fees) / pl.col("risk"),
        financing_whole=paid[0],
        financing_parts=paid[0] / 2 + paid[1] / 4 + paid[2] / 4,
    ).with_columns(
        net_whole=pl.col("whole") - pl.col("cost") - pl.col("financing_whole"),
        net_parts=pl.col("parts") - pl.col("cost") - pl.col("financing_parts"),
    )


def account(g: pl.DataFrame, name: str) -> dict:
    """What a trader would look at: money after costs, wins, and the size of wins and losses."""
    x, pct = g[f"net_{name}"], 100 * g[f"net_{name}"] * g["risk"]
    out = bootstrap_test(x, month(g), "two-sided", REPS)
    del out["p"]  # below zero is what costs do to a rule without an edge, so it is no discovery
    best = g.group_by(pl.col("time").dt.truncate("1mo")).agg(pl.col(f"net_{name}").sum())
    top = best.sort(f"net_{name}", descending=True)["time"][:3]
    rest = g.filter(~pl.col("time").dt.truncate("1mo").is_in(top.implode()))
    years = g.group_by(pl.col("time").dt.year()).agg(pl.col(f"net_{name}").mean()).sort("time")
    return out | {
        "gross": g[name].mean(),
        "cost": g["cost"].mean(),
        "financing": g[f"financing_{name}"].mean(),
        "won": (x > 0).mean(),
        "win_pct": pct.filter(x > 0).mean(),
        "loss_pct": pct.filter(x <= 0).mean(),
        "win_r": x.filter(x > 0).mean(),
        "loss_r": x.filter(x <= 0).mean(),
        "without_best_months": rest[f"net_{name}"].mean(),
        "years": {str(y): round(v, 3) for y, v in years.iter_rows()},
    }


def described(signals: pl.DataFrame, steps: pl.DataFrame) -> dict:
    """Everything the entry reports without deciding anything with it."""
    d = differences(signals)
    promised = d.filter(pl.col("reward") >= PROMISED)
    parts = {f"{s} {g}": pick(d, s, g) for s, g in [*CELLS, ("day", "all")]}
    parts |= {f"{s} {g} reward": pick(promised, s, g) for s, g in [("day", "all"), *CELLS]}
    parts |= {f"day all {n}": pick(d, "day", "all").filter(pl.col("direction") == k)
              for n, k in (("long", 1), ("short", -1))}  # fmt: skip
    out = {}
    for name, g in parts.items():
        if g.height < 10:
            out[name] = {"n": g.height}
            continue
        out[name] = {e: account(g, e) for e in ("whole", "parts")}
        out[name] |= {q: g[q].mean() for q in QUESTIONS} | {"hours": g["hours"].median()}
    e = excess(steps)
    kept = [*STEPS[:-1], "crossed", STEPS[-1]]
    for (name,), g in [(("all",), e), *e.group_by("group", maintain_order=True)]:
        out[f"steps {name}"] = {
            s: bootstrap_test(x["excess"], month(x), "two-sided", REPS)
            | {"gross": x["whole"].mean()}
            for s in kept
            if (x := g.filter(pl.col("step") == s)).height
        }
    return out


def verdict(cells: list[dict], about: dict) -> dict:
    """Group -> exit -> the three answers. All three are needed to propose a strategy."""
    out = {}
    for style, name in CELLS:
        for e in ("whole", "parts"):
            c = next(c for c in cells if c["cell"] == f"{style} {name}"
                     and c["question"] == f"{e}_random")  # fmt: skip
            out[f"{style} {name} {e}"] = {
                "differs": c["discovery"] and c["effect"] > 0,
                "stable": c["stable"],
                "pays": about[f"{style} {name}"][e]["ci_low"] > 0,
            }
    return out


def assess(seed: int) -> list[dict]:
    return evaluate(*(pl.read_parquet(path(n, seed)) for n in ("signals", "steps")), reps=2000)


def validate(seed: int, histories: int) -> dict:
    seeds = list(range(seed, seed + histories))
    panels(seeds)
    rows = []
    with ProcessPoolExecutor(4, mp_context=get_context("spawn")) as pool:
        for s, cells in zip(seeds, pool.map(assess, seeds), strict=True):
            rows += [c | {"seed": s} for c in cells]
    df = pl.DataFrame(rows, infer_schema_length=None)
    cells = df.group_by("cell", "question", maintain_order=True).agg(
        pl.col("n").mean(),
        mean=pl.col("effect").mean(),
        sd=pl.col("effect").std(),
        rejected=(pl.col("p") < 0.05).mean(),
    )
    out = {
        "rejected": (df["p"] < 0.05).mean(),
        "worst": cells["rejected"].max(),
        "maps": df.group_by("seed").agg(pl.col("discovery").any())["discovery"].mean(),
        "cells": cells.to_dicts(),
    }
    out["passed"] = (
        out["rejected"] <= MAX_REJECTED and out["worst"] <= MAX_CELL and out["maps"] <= MAX_REJECTED
    )
    return out


def config() -> dict:
    return {"controls": CONTROLS, "cells": CELLS, "questions": QUESTIONS, "steps": STEPS,
            "step_stop": STEP_STOP, "step_end": STEP_END, "q": Q, "reps": REPS}  # fmt: skip


def main() -> None:
    pl.Config.set_tbl_rows(-1).set_tbl_cols(-1).set_tbl_width_chars(170)
    if sys.argv[1] == "random":
        seed, histories = (int(x) for x in sys.argv[2:4]) if sys.argv[2:] else (SEED, HISTORIES)
        out = validate(seed, histories)
        if seed == SEED:  # other seeds are rehearsals
            registry.log("validation", "H24.random",
                         config() | {"seed": seed, "histories": histories}, out)  # fmt: skip
        print(pl.DataFrame(out.pop("cells")), out)
        return
    records = registry.records()
    if not [r for r in records if r["hypothesis"] == "H24.random"][-1]["results"]["passed"]:
        raise SystemExit("the validation on series without direction did not pass")
    if any(r["hypothesis"] == "H24" for r in records):
        raise SystemExit("H24 has already run")
    panels([None], keep=False)
    signals, steps = (pl.read_parquet(path(n, None)) for n in ("signals", "steps"))
    signals = net(signals)
    signals.write_parquet(path("signals", None))
    cells, about = evaluate(signals, steps), described(signals, steps)
    answers = verdict(cells, about)
    registry.log("map", "H24", config(),
                 {"cells": cells, "described": about, "answers": answers})  # fmt: skip
    print(pl.DataFrame(cells, infer_schema_length=None), answers)


if __name__ == "__main__":
    main()
