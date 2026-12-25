from datetime import UTC, datetime, timedelta

import numpy as np
import polars as pl
import pytest

from src import positioning as p
from tests.causality import assert_causal

T0 = datetime(2023, 1, 1, tzinfo=UTC)


def bars(n: int = 3000, seed: int = 0) -> pl.DataFrame:
    rng = np.random.default_rng(seed)
    return pl.DataFrame({
        "symbol": "X",
        "time": [T0 + timedelta(hours=i) for i in range(n)],
        "close": 100 * np.exp(np.cumsum(rng.normal(0, 0.01, n))),
        **{c: rng.uniform(1, 2, n) for c in ("open", "high", "low", "volume")},
        "open_interest_metrics": 1000 * np.exp(np.cumsum(rng.normal(0, 0.01, n))),
        "accounts_ratio_metrics": rng.lognormal(0, 0.2, n),
        "bid_5_bookDepth": rng.lognormal(0, 0.2, n),
        "ask_5_bookDepth": rng.lognormal(0, 0.2, n),
    })  # fmt: skip


def test_signals_do_not_depend_on_later_data():
    def fn(b):  # the positioning columns are scrambled along with the prices they come with
        return p.signals(b.with_columns(
            open_interest_metrics=pl.col("open"), accounts_ratio_metrics=pl.col("high"),
            bid_5_bookDepth=pl.col("low"), ask_5_bookDepth=pl.col("volume"),
        ))  # fmt: skip

    assert_causal(fn, bars(), ["hour", "day", *p.SIGNALS])


def test_a_liquidation_needs_both_the_move_and_the_drop_in_open_interest():
    b, i = bars(), 2000
    row = pl.int_range(pl.len())
    last = b["close"][i - 1]

    def at(move, oi):
        x = b.with_columns(
            close=pl.when(row == i).then(last * (1 + move)).otherwise("close"),
            open_interest_metrics=pl.when(row == i).then(1000 * (1 + oi)).otherwise(1000.0),
        )
        return p.signals(x).select("flush_long", "flush_short").row(i)

    assert at(-0.1, -0.02) == (1, None)  # longs forced out: a bounce is expected
    assert at(-0.1, 0.0) == (0, None)  # the same fall without it is a control
    assert at(0.1, -0.02) == (None, -1)
    assert at(0.0, -0.02) == (None, None)


def test_extremes_count_in_their_first_hour_and_crowds_predict_the_opposite():
    b = bars().with_columns(
        accounts_ratio_metrics=pl.when(pl.int_range(pl.len()).is_between(2000, 2002))
        .then(9.0)
        .otherwise("accounts_ratio_metrics"),
        bid_5_bookDepth=pl.when(pl.int_range(pl.len()) == 2000).then(99.0).otherwise(1.0),
        ask_5_bookDepth=pl.lit(1.0) + pl.col("volume") / 100,
    )
    x = p.signals(b)
    assert x["crowd"][2000:2003].to_list() == [-1, None, None]
    assert x["depth"][2000] == 1
    assert x["crowd"][: p.FILLED - 1].null_count() == p.FILLED - 1


def population(seed: int, planted: float = 0.0) -> tuple[pl.DataFrame, np.ndarray]:
    """Returns that depend on the previous move, with signals that prefer some moves."""
    rng, n = np.random.default_rng(seed), 6000
    bins = rng.integers(0, 4, n)
    x = np.where(rng.random(n) < 0.1 + 0.2 * bins / 3, rng.choice([-1, 1], n), 0)
    x = np.where(bins == 3, np.abs(x), x)
    month = [T0 + timedelta(days=31 * i) for i in range(40)]
    excess = 0.5 * bins + rng.normal(0, 1, n) + planted * x
    return pl.DataFrame(
        {"excess": excess, "bin": bins, "month": [m for m in month for _ in range(n // 40)]}
    ), x


def test_the_previous_move_is_not_mistaken_for_an_effect_and_a_planted_one_is_found():
    d, x = population(0)
    assert np.mean(x * d["excess"].to_numpy()) > 0.05  # what the move alone would show
    assert p.bootstrap(d, x)[0]["p_months"] > 0.05
    test, diff = p.bootstrap(*population(0, planted=0.3))
    assert test["effect"] == pytest.approx(0.3, abs=0.08) and test["p_months"] < 0.001
    assert np.nanmean(diff) == pytest.approx(test["effect"])
    assert test["ci_low"] < 0.3 < test["ci_high"]


def test_p_values_are_calibrated_without_an_effect():
    ps = [p.bootstrap(*population(s), reps=500, seed=s)[0]["p_months"] for s in range(1, 201)]
    assert 0.01 <= np.mean(np.array(ps) < 0.05) <= 0.10


def test_events_without_enough_controls_are_left_out():
    d, x = population(0)
    x = np.where((d["bin"].to_numpy() == 2) & (x == 0), 1, x)  # no control left in that bin
    test, diff = p.bootstrap(d, x)
    assert np.isnan(diff[d["bin"].to_numpy() == 2]).all()
    assert test["n"] == ((x != 0) & (d["bin"].to_numpy() != 2)).sum()


def test_displaced_signals_keep_their_labels_and_show_nothing():
    d, x = population(0, planted=0.3)
    _, effects = p.rotations(d, x, 0)
    real = np.nanmean(p.contrast(d, x)[0])
    assert abs(effects.mean()) < 0.02 and p.share_beyond(effects, real) < 0.005
