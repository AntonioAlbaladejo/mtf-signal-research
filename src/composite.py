"""H8, composite relative value (HYPOTHESES.md): the three signals, their score and its runs.

uv run python -m src.composite random    # validation on random books, logged; before H8
uv run python -m src.composite H8        # tests and logs H8 (run on a clean, committed tree)
"""

import argparse

import numpy as np
import polars as pl

from src import registry
from src.backtest import book
from src.carry import (
    BOOKS,
    MAX_REJECTED,
    START,
    ar_scores,
    calibrate,
    evaluate,
    flips,
    load,
    report,
    returns,
    sides,
    validate,
)
from src.trend import Closes, closes

MOMENTUM, VOL_DAYS = 21, 28  # daily bars
TRIAL = 3
SIGNALS = ["funding", "reversal", "volatility"]  # each is ranked so that a high value is short


def signals(cands: pl.DataFrame, c: Closes) -> pl.DataFrame:
    """The candidates with all three signals defined: 7-day funding, the 21-day log return with its
    sign changed, and the sample standard deviation of the last 28 daily log returns."""
    day, col = c.at(cands)
    past = np.diff(c.log, axis=0, prepend=np.nan)[day[:, None] - np.arange(VOL_DAYS), col[:, None]]
    return cands.with_columns(
        # rates have at most 8 decimals; rounding restores the ties that cumulative sums break
        funding=pl.col("signal").round(10),
        reversal=pl.Series(c.log[day - MOMENTUM, col] - c.log[day, col]),
        volatility=pl.Series(past.std(axis=1, ddof=1)),
    ).filter(pl.col("reversal").is_finite(), pl.col("volatility").is_finite())


def weights(cands: pl.DataFrame) -> pl.DataFrame:
    """Target weights from the sum of the three ranks among the candidates given."""
    ranks = [pl.col(s).rank("average").over("open_time") for s in SIGNALS]
    return sides(cands.with_columns(score=pl.sum_horizontal(ranks)), "score")


def by_signal(rows: pl.DataFrame, cands: pl.DataFrame) -> dict:
    """Per signal, the book's net return a year on the days when a symbol is held on the side that
    the signal alone would take, and on the rest, which includes the cost of closing a position."""
    days, out = rows["open_time"].n_unique(), {}
    weeks = pl.DataFrame({"week": cands["open_time"].unique().sort()})
    rows = rows.sort("open_time").join_asof(weeks, left_on="open_time", right_on="week")
    for s in SIGNALS:
        alone = sides(cands, s).select("symbol", week="open_time", alone=pl.col("weight").sign())
        d = rows.join(alone, on=["symbol", "week"], how="left").with_columns(
            same=(pl.col("units").sign() == pl.col("alone")).fill_null(False)
        )
        out[s] = {
            "same_side": d.filter("same")["net"].sum() * 365 / days,
            "rest": d.filter(~pl.col("same"))["net"].sum() * 365 / days,
            "same_share": d.filter(pl.col("units") != 0)["same"].mean(),
        }
    return out


def random_books() -> None:
    """H8's validation: random books whose sides change as often as the composite's."""
    cands, p, daily = load()
    cands = signals(cands, closes(daily))
    target = flips(weights(cands))
    rho, rng = calibrate(cands, target, seed=40), np.random.default_rng(41)
    results = {"rho": rho, "flips": target} | validate(
        lambda: sides(ar_scores(cands, rho, rng), "score"), p, seed=4_100_000
    )
    config = {"books": BOOKS, "max_rejected": MAX_REJECTED, "start": START, "reps": 2000,
              "momentum": MOMENTUM, "vol_days": VOL_DAYS,
              "seeds": "calibration 40, scores 41, bootstrap = 4100000 + book index"}  # fmt: skip
    registry.log("validation", "H8.random_books", config, results)
    print(results)


def h8() -> None:
    every, p, daily = load()
    cands = signals(every, closes(daily))
    results = evaluate(weights, cands, p, daily, trial=TRIAL)
    rows = book(p, weights(cands))
    both = returns(rows).join(returns(book(p, sides(every))), on="open_time", suffix="_h6b")
    results |= {"by_signal": by_signal(rows, cands),
                "h6b_correlation": both.select(pl.corr("net", "net_h6b")).item()}  # fmt: skip
    config = {"start": START, "universe": "top 30", "rebalance": "7 days from the epoch",
              "momentum": MOMENTUM, "vol_days": VOL_DAYS, "reps": 2000, "seed": 0,
              "strategy_trial": TRIAL}  # fmt: skip
    registry.log("trial", "H8", config, results)
    report(results)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("run", choices=["random", "H8"])
    {"random": random_books, "H8": h8}[ap.parse_args().run]()


if __name__ == "__main__":
    main()
