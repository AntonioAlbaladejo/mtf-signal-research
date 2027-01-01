from datetime import UTC, datetime, timedelta

import numpy as np
import polars as pl
import pytest
from causality import assert_causal

from src import candles
from src.stats import bootstrap_t


def walk(days: int = 120, coins: int = 3) -> pl.DataFrame:
    rng, start = np.random.default_rng(1), datetime(2024, 1, 2, tzinfo=UTC)
    frames = []
    for i in range(coins):
        close = 100 * np.exp(np.cumsum(rng.normal(0, 0.03, days)))
        frames.append(pl.DataFrame({
            "symbol": f"C{i}", "time": [start + timedelta(days=d) for d in range(days)],
            "open": close, "high": close * 1.01, "low": close * 0.99, "close": close,
            "volume": 1.0,
        }))  # fmt: skip
    return pl.concat(frames)


def test_features_ignore_the_future():
    assert_causal(candles.features, walk(), ["symbol", "time", *candles.RANKINGS, "whole"])


def test_a_gap_leaves_out_the_next_forty_days():
    bars = walk(coins=1)
    rows = candles.features(bars.filter(pl.col("time") != bars["time"][60]))
    days = (rows.filter("whole")["time"] - bars["time"][0]).dt.total_days().to_list()
    assert days == [*range(40, 60), *range(101, 120)]


def test_p_value_is_that_of_the_repository():
    rng = np.random.default_rng(2)
    block = np.repeat(np.arange(21), rng.integers(25, 32, 21))
    v = rng.normal(0.01, 0.1, len(block))
    sums = np.array([v[block == b].sum() for b in range(21)])
    signs = np.random.default_rng(0).choice([-1.0, 1.0], (2000, 21))
    own = candles.p_value(sums, np.bincount(block).astype(float), signs)
    assert own == pytest.approx(bootstrap_t(v, block, interval=False)["p"])


def test_detected_keeps_its_level_and_grows_with_the_effect():
    rng = np.random.default_rng(3)
    seen = candles.detected(rng.normal(0, 1, 21), np.full(21, 30.0), 21, maps=1000)
    assert 0.03 < seen[0] < 0.07 and (np.diff(seen) > 0).all()


def book(scores: list[list[float]]) -> pl.DataFrame:
    return pl.DataFrame(
        [(d, f"C{i}", i, s) for d, row in enumerate(scores) for i, s in enumerate(row)],
        schema=["time", "symbol", "rank", "score"], orient="row",
    )  # fmt: skip


def test_turnover_of_a_still_book_and_of_one_turned_over():
    still, turned = [1.0, 2, 3, 4, 5, 6], [6.0, 5, 4, 3, 2, 1]
    assert candles.turnover(book([still, still])) == 0
    assert candles.turnover(book([still, turned])) == pytest.approx(4)


def test_planted_rankings_earn_in_proportion_to_what_they_know():
    rng = np.random.default_rng(4)
    rows = pl.DataFrame({"time": np.repeat(np.arange(60), 30), "ret": rng.normal(0, 0.04, 1800)})
    assert candles.planted(rows, 0.0, draws=20) == pytest.approx((0, 0), abs=2e-3)
    ic, gain = candles.planted(rows, 0.1, draws=20)
    assert ic == pytest.approx(0.095, abs=0.01)
    assert gain == pytest.approx(0.1 * 0.04 * 2.1, rel=0.1)  # thirds of a normal are 2.18 apart
