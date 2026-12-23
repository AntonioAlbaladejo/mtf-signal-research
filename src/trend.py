"""H7, portfolio time-series momentum (HYPOTHESES.md): the signal, the scaled book and its runs.

uv run python -m src.trend random    # validation on random books, logged; before H7
uv run python -m src.trend H7        # tests and logs H7 (run on a clean, committed tree)
"""

import argparse
import math
from datetime import datetime
from typing import NamedTuple

import numpy as np
import polars as pl

from src import registry
from src.backtest import book
from src.carry import (
    BOOKS,
    MAX_REJECTED,
    START,
    annual,
    evaluate,
    load,
    report,
    returns,
    validate,
)
from src.stats import max_drawdown, sharpe

LOOKBACKS = (28, 84, 168)  # daily bars
VOL, VOL_DAYS, MAX_GROSS = 0.20, 90, 2.0
COMMON = 0.53  # share of the synthetic returns' variance that all symbols have in common
TRIAL = 2


class Closes(NamedTuple):
    """Log closes, one row per day and one column per symbol, NaN where there is no bar. The first
    max(LOOKBACKS) rows are empty, so that no lookback reaches before the data."""

    first: datetime  # the close time of the first row with data
    symbols: np.ndarray
    log: np.ndarray

    def at(self, cands: pl.DataFrame) -> tuple[np.ndarray, np.ndarray]:
        """Row and column of each candidate: the daily bar closing at its rebalance."""
        day = (cands["open_time"] - self.first).dt.total_days().to_numpy() + max(LOOKBACKS)
        return day, np.searchsorted(self.symbols, cands["symbol"].to_numpy())


def closes(daily: pl.DataFrame) -> Closes:
    # by calendar day, not by bar; in the data they differ only for ICP in September 2022, a gap
    # that no lookback of a rebalance at which it was a member reaches
    wide = (
        daily.pivot(on="symbol", index="time", values="close")
        .sort("time")
        .upsample("time", every="1d")
    )
    symbols = sorted(wide.columns[1:])
    log = wide.select(pl.col(symbols).log()).to_numpy()
    pad = np.full((max(LOOKBACKS), len(symbols)), np.nan)
    return Closes(wide["time"][0], np.array(symbols, dtype=object), np.vstack([pad, log]))


def signal(log: np.ndarray, day: np.ndarray, col: np.ndarray) -> np.ndarray:
    """Mean of the signs of the available past returns; NaN without the shortest one."""
    signs = np.stack([np.sign(log[day, col] - log[day - n, col]) for n in LOOKBACKS])
    s = np.nansum(signs, axis=0) / np.maximum(np.isfinite(signs).sum(axis=0), 1)
    return np.where(np.isfinite(signs[0]), s, np.nan)


def weights(cands: pl.DataFrame, c: Closes, synthetic: np.ndarray | None = None) -> pl.DataFrame:
    """Target weights: s / (ATR/close), scaled per rebalance to a predicted volatility of VOL or a
    gross notional of MAX_GROSS, whichever is smaller. Signals come from `synthetic` log closes if
    given. A symbol with s = 0 keeps a zero weight, so that its position is closed."""
    cands = cands.sort("open_time", "symbol")
    day, col = c.at(cands)
    s = signal(c.log if synthetic is None else synthetic, day, col)
    cands, day, col, s = cands.filter(np.isfinite(s)), *(x[np.isfinite(s)] for x in (day, col, s))
    raw = s / cands["atr_pct"].to_numpy()
    k = cands["open_time"].rank("dense").to_numpy().astype(int) - 1
    starts = np.flatnonzero(np.diff(k, prepend=-1))
    past = np.nan_to_num(np.diff(c.log, axis=0, prepend=np.nan))  # log returns, 0 before the first
    window = past[day[:, None] - np.arange(VOL_DAYS), col[:, None]]
    vol = np.add.reduceat(window * raw[:, None], starts).std(axis=1) * math.sqrt(365)
    gross = np.add.reduceat(np.abs(raw), starts)
    with np.errstate(divide="ignore"):  # a book with no signal at all stays at zero
        scale = np.where(gross > 0, np.minimum(VOL / vol, MAX_GROSS / gross), 0.0)
    return cands.select("symbol", "open_time", weight=pl.Series(raw * scale[k]))


def synthetic(c: Closes, rng: np.random.Generator) -> np.ndarray:
    """Log closes of random walks with a common factor, present where the real ones are."""
    common = rng.standard_normal((len(c.log), 1))
    own = rng.standard_normal(c.log.shape)
    walk = np.cumsum(math.sqrt(COMMON) * common + math.sqrt(1 - COMMON) * own, axis=0)
    return np.where(np.isfinite(c.log), walk, np.nan)


def random_books() -> None:
    """H7's validation: books of real sizes, scale and costs whose signals come from synthetic
    prices."""
    cands, p, daily = load()
    c, rng = closes(daily), np.random.default_rng(31)
    results = validate(lambda: weights(cands, c, synthetic(c, rng)), p, seed=3_100_000)
    config = {"books": BOOKS, "max_rejected": MAX_REJECTED, "start": START, "reps": 2000,
              "common": COMMON, "lookbacks": LOOKBACKS, "vol": VOL, "vol_days": VOL_DAYS,
              "max_gross": MAX_GROSS,
              "seeds": "synthetic returns 31, bootstrap = 3100000 + book index"}  # fmt: skip
    registry.log("validation", "H7.random_books", config, results)
    print(results)


def against_bitcoin(r: pl.DataFrame, daily: pl.DataFrame) -> dict:
    """Bitcoin held at the strategy's realised volatility, before its costs and funding, and the
    strategy's components in the calendar years in which Bitcoin fell."""
    btc = daily.filter(pl.col("symbol") == "BTCUSDT").sort("open_time")
    d = r.join(btc.select("open_time", btc=pl.col("close").pct_change()), on="open_time")
    hold = d["btc"].to_numpy() * (d["net"].std() / d["btc"].std())
    years = d.group_by(year=pl.col("open_time").dt.year()).agg(
        btc=(1 + pl.col("btc")).product() - 1
    )
    fell = years.filter(pl.col("btc") < 0).sort("year")
    return {
        "hold": {"annual": float(hold.mean() * 365), "sharpe": sharpe(hold),
                 "max_drawdown": max_drawdown(hold)},
        "fell": [y | annual(r.filter(pl.col("open_time").dt.year() == y["year"]))
                 for y in fell.to_dicts()],
    }  # fmt: skip


def h7() -> None:
    cands, p, daily = load()
    c = closes(daily)
    results = evaluate(lambda subset: weights(subset, c), cands, p, daily, trial=TRIAL)
    targets = weights(cands, c)
    gross = targets.group_by("open_time").agg(pl.col("weight").abs().sum())["weight"]
    results |= {"gross_notional": {"mean": gross.mean(), "max": gross.max()},
                "bitcoin": against_bitcoin(returns(book(p, targets)), daily)}  # fmt: skip
    config = {"start": START, "universe": "top 30", "rebalance": "7 days from the epoch",
              "lookbacks": LOOKBACKS, "vol": VOL, "vol_days": VOL_DAYS, "max_gross": MAX_GROSS,
              "reps": 2000, "seed": 0, "strategy_trial": TRIAL}  # fmt: skip
    registry.log("trial", "H7", config, results)
    report(results)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("run", choices=["random", "H7"])
    {"random": random_books, "H7": h7}[ap.parse_args().run]()


if __name__ == "__main__":
    main()
