"""Noise, power and costs of an audit of Kronos, a public model of candles (PROTOCOL §46).

    uv run python -m src.candles power                    # noise and power, known rankings, 30 s
    data/kronos/.venv/bin/python -m src.candles forecast  # May and June 2024, graphics card, 3 min
    uv run python -m src.candles costs                    # correlation that it needs to pay, 20 s

It never compares a forecast with what followed. `forecast` needs the model's own environment
(torch, pandas, einops, huggingface_hub, safetensors, tqdm), its repository in data/kronos/repo at
commit 67b630e and the published weights in data/kronos/weights.
"""

import sys
from datetime import UTC, datetime
from statistics import NormalDist

import numpy as np
import polars as pl

from src.data import DATA, scan
from src.universe import crypto_only, exchange_info, monthly_top

ROOT = DATA / "kronos"
FORECASTS = ROOT / "turnover.parquet"
LOOK, DRAWS, SEED = 40, 10, 0
BROAD, LARGE = 150, 30
TEST = datetime(2024, 7, 1, tzinfo=UTC), datetime(2026, 3, 31, tzinfo=UTC)
SEEN = datetime(2024, 5, 1, tzinfo=UTC), datetime(2024, 6, 30, tzinfo=UTC)
RANKINGS = ("r1", "r7", "r28", "v28")
EFFECTS = (0.0, 0.011, 0.022, 0.033)  # the third is two thirds of the published figure
MAPS, FLIPS = 5000, 1000


def features(bars: pl.DataFrame) -> pl.DataFrame:
    """Simple rankings known when each daily bar closes, and whether its last 41 bars follow on."""
    c, t = pl.col("close").log(), pl.col("time")
    past = {f"r{n}": (c - c.shift(n)).over("symbol") for n in (1, 7, 28)}
    return (
        bars.sort("symbol", "time")
        .with_columns(**past, whole=((t - t.shift(LOOK)).dt.total_days() == LOOK).over("symbol"))
        .with_columns(v28=pl.col("r1").rolling_std(28).over("symbol"))
    )


def daily() -> pl.DataFrame:
    return scan("klines/1d").drop("count").collect().sort("symbol", "time")


def members(bars: pl.DataFrame, first: datetime, last: datetime) -> pl.DataFrame:
    """Coins with most volume at the start of each month, on the days between `first` and `last`."""
    top = monthly_top(crypto_only(bars, exchange_info()), BROAD).select("month", "symbol", "rank")
    rows = features(bars).filter("whole", pl.col("time").is_between(first, last))
    return rows.with_columns(month=pl.col("time").dt.truncate("1mo")).join(
        top, on=["month", "symbol"]
    )


def panel() -> pl.DataFrame:
    """Members of each day of the test, with the return from that open to the next one."""
    bars, t = daily(), pl.col("time")
    later = bars.select(
        "symbol",
        "time",
        ret=(pl.col("open").shift(-2) / pl.col("open").shift(-1)).log().over("symbol"),
        next=((t.shift(-2) - t).dt.total_days() == 2).over("symbol"),
    )
    rows = members(bars, *TEST).join(later.filter("next"), on=["symbol", "time"])
    return rows.drop_nulls("ret").sort("time", "rank")


def ratio(sums: np.ndarray, days: np.ndarray) -> np.ndarray:
    """Mean over its error by blocks, as in stats.bootstrap_t, with the blocks on the last axis."""
    mean = sums.sum(-1, keepdims=True) / days.sum()
    return mean[..., 0] / np.sqrt(((sums - mean * days) ** 2).sum(-1))


def p_value(sums: np.ndarray, days: np.ndarray, signs: np.ndarray) -> float:
    """The two-sided p-value of stats.bootstrap_t from the sum and the days of each block."""
    own = abs(ratio(sums, days))
    return float(
        ((abs(ratio(signs * sums, days)) >= own * (1 - 1e-9)).sum() + 1) / (len(signs) + 1)
    )


def detected(sums: np.ndarray, days: np.ndarray, blocks: int, maps: int = MAPS) -> np.ndarray:
    """Share of made-up samples of `blocks` months in which the test sees each of EFFECTS."""
    rng, hits = np.random.default_rng(SEED), np.zeros(len(EFFECTS))
    for _ in range(maps):
        k = rng.integers(0, len(sums), blocks)
        noise = rng.choice([-1.0, 1.0], blocks) * sums[k]
        signs = rng.choice([-1.0, 1.0], (FLIPS, blocks))
        hits += [p_value(noise + e * days[k], days[k], signs) < 0.05 for e in EFFECTS]
    return hits / maps


def monthly(rows: pl.DataFrame, score: str) -> tuple[np.ndarray, np.ndarray]:
    """Sum by month of the daily rank correlations without their mean, and days of each month."""
    by = rows.group_by("time", "month").agg(ic=pl.corr(score, "ret", method="spearman"))
    by = by.with_columns(pl.col("ic") - pl.col("ic").mean())
    g = by.group_by("month").agg(pl.col("ic").sum(), n=pl.len()).sort("month")
    return g["ic"].to_numpy(), g["n"].to_numpy().astype(float)


def power() -> None:
    rows = panel()
    count = rows.group_by("time").len()["len"]
    print(f"{count.len()} days until {rows['time'].max():%Y-%m-%d}, {count.mean():.0f} coins a day")
    for limit in (BROAD, LARGE):
        for score in RANKINGS:
            sums, days = monthly(rows.filter(pl.col("rank") <= limit), score)
            seen = " ".join(f"{x:6.1%}" for x in detected(sums, days, len(sums)))
            error = np.sqrt((sums**2).sum()) / days.sum()
            print(f"{limit:4} {score:4} error {error:.4f}  {EFFECTS}: {seen}")
    sums, days = monthly(rows, "r1")
    for more in (1, 2, 3, 4, 5, 6):
        seen = detected(sums, days, len(sums) + more)[2]
        print(f"r1 with {more} more months: {seen:.1%}")


def forecast() -> None:
    import pandas as pd
    import torch

    sys.path.append(str(ROOT / "repo"))
    from model import Kronos, KronosPredictor, KronosTokenizer

    torch.manual_seed(SEED)
    model = Kronos.from_pretrained(str(ROOT / "weights" / "Kronos-small")).eval()
    tokens = KronosTokenizer.from_pretrained(str(ROOT / "weights" / "Kronos-Tokenizer-base"))
    predictor = KronosPredictor(model, tokens.eval(), device="cuda:0", max_context=512)
    bars = daily()
    asked = members(bars, *SEEN).select("time", "symbol", "rank", "close").sort("time", "rank")
    history = {k[0]: g for k, g in bars.partition_by("symbol", as_dict=True).items()}
    out = []
    for (day,), g in asked.partition_by("time", as_dict=True, maintain_order=True).items():
        now = pd.Timestamp(day).tz_localize(None)  # the open of the candle that it draws
        x = pd.Series(pd.date_range(end=now, periods=LOOK + 1)[:-1])
        frames = []
        for s in g["symbol"]:
            w = history[s].filter(pl.col("time") <= day).tail(LOOK)
            frames += [pd.DataFrame({c: w[c].to_numpy() for c in ("open", "high", "low", "close")})
                       ] * DRAWS  # fmt: skip
        # one draw for each copy: the predictor only returns the mean of its own draws
        drawn = predictor.predict_batch(
            frames, [x] * len(frames), [pd.Series([now])] * len(frames), pred_len=1, T=0.6,
            top_p=0.9, sample_count=1, verbose=False,
        )  # fmt: skip
        close = np.array([d["close"].iloc[0] for d in drawn]).reshape(-1, DRAWS)
        out.append(g.with_columns(score=pl.Series(close.mean(1)) / pl.col("close") - 1))
    pl.concat(out).write_parquet(FORECASTS)


def thirds(score: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Places of the best and of the worst third."""
    order, n = np.argsort(score, kind="stable"), len(score) // 3
    return order[-n:], order[:n]


def turnover(rows: pl.DataFrame) -> float:
    """What the book of the best third against the worst one trades a day, with 1 on each side."""
    before, traded = None, []
    for g in rows.sort("time", "rank").partition_by("time", maintain_order=True):
        names = g["symbol"].to_list()
        best, worst = thirds(g["score"].to_numpy())
        now = {names[i]: 1 / len(best) for i in best} | {names[i]: -1 / len(worst) for i in worst}
        if before is not None:
            traded.append(sum(abs(now.get(s, 0) - before.get(s, 0)) for s in now | before))
        before = now
    return float(np.mean(traded))


def planted(rows: pl.DataFrame, weight: float, draws: int = 100) -> tuple[float, float]:
    """Mean rank correlation and daily gain, before costs, of rankings that know a bit of it."""
    rng, found = np.random.default_rng(SEED), []
    normal = np.vectorize(NormalDist().inv_cdf)
    for g in rows.partition_by("time", maintain_order=True):
        gain, n = np.exp(g["ret"].to_numpy()) - 1, g.height
        place = np.argsort(np.argsort(gain))
        known, noise = weight * normal((place + 0.5) / n), rng.normal(size=(draws, n))
        for e in np.r_[noise, -noise]:  # each draw with its opposite: less noise in the mean
            score = known + e * np.sqrt(1 - weight**2)
            best, worst = thirds(score)
            ic = np.corrcoef(np.argsort(np.argsort(score)), place)[0, 1]
            found.append((ic, gain[best].mean() - gain[worst].mean()))
    ic, gain = np.mean(found, axis=0)
    return float(ic), float(gain)


def costs() -> None:
    from src.costs import MAPPING, TAKER, at_minute, hourly, slippage  # not in the model's python

    large = pl.col("rank") <= LARGE
    own, rows = pl.read_parquet(FORECASTS).filter(large), panel().filter(large)
    chance = own.with_columns(score=pl.Series(np.random.default_rng(SEED).normal(size=own.height)))
    traded, mapping = turnover(own), pl.read_parquet(MAPPING)
    fills = rows.select("symbol", "time")
    each = TAKER + slippage(fills, hourly(), mapping, at_minute(fills, mapping)).mean()
    absent = 1 - rows["symbol"].is_in(mapping["symbol"].to_list()).mean()
    print(f"traded a day, of 4: {traded:.2f}, at random {turnover(chance):.2f}")
    print(f"fee and slippage {each * 1e4:.1f} bp, {absent:.0%} of the coins not on Hyperliquid")
    for weight in (0.022, 0.033):
        ic, gain = planted(rows, weight * 1.047)  # rank correlations are below linear ones
        cost = traded * each
        print(f"correlation {ic:.4f}: gain {gain * 1e4:.1f} bp a day, cost {cost * 1e4:.1f} bp, "
              f"it pays from {ic * cost / gain:.4f}")  # fmt: skip


if __name__ == "__main__":
    {"power": power, "forecast": forecast, "costs": costs}[sys.argv[1]]()
