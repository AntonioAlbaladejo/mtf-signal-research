from datetime import UTC, datetime, timedelta

import numpy as np
import polars as pl
import pytest
from test_taught import scrambled, walk

from src import breaks
from src.stats import bootstrap_t
from src.taught import Market


def history(days: int = 60) -> pl.DataFrame:
    """Minutes of a made-up bitcoin that start in 2023."""
    move = datetime(2023, 3, 1, tzinfo=UTC) - datetime(2021, 3, 1, tzinfo=UTC)
    return walk("BTCUSDT", days).with_columns(pl.col("open_time", "time") + move)


@pytest.fixture
def member(monkeypatch):
    """A coin that is always in the universe, without the files that say so."""
    monkeypatch.setattr(Market, "allowed", lambda self, x, limit: np.ones(x.n, bool))
    monkeypatch.setattr(Market, "cost", 1e-3)


def test_signals_give_no_result_and_ignore_the_future(member):
    m1 = history()
    s = breaks.signals(Market("BTCUSDT", m1))
    assert set(s.columns) == {"id", "k", "time", "direction", "stop", "target", "symbol", "hold"}
    real = s.filter(pl.col("k") == 0)
    assert real.height > 20
    assert (s["target"] / s["stop"]).to_numpy() == pytest.approx(1.5)
    assert s["time"].min() >= breaks.START
    cut = m1["open_time"][m1.height * 2 // 3]
    again = breaks.signals(Market("BTCUSDT", scrambled(m1, cut))).filter(pl.col("k") == 0)
    # a trade open at the cut may close at another moment and free, or not, the next signal
    known = pl.col("time") <= cut
    assert real.filter(known).drop("id").equals(again.filter(known).drop("id"))


def test_random_moments_share_coin_month_and_side(member):
    s = breaks.signals(Market("BTCUSDT", history()))
    month = pl.col("time").dt.truncate("1mo")
    g = s.group_by("id", "direction").agg(n=pl.len(), months=month.n_unique())
    assert (g["n"] == breaks.RANDOM + 1).all() and (g["months"] == 1).all()


def test_charged_drops_gains_and_marks_what_was_read(monkeypatch):
    t = datetime(2024, 1, 1, tzinfo=UTC)
    entries = pl.DataFrame({"symbol": ["BTCUSDT", "BTCUSDT"], "stop": [0.01, 0.01]})
    done = entries.with_columns(
        entry_time=pl.Series([t, t]).cast(pl.Datetime("ms", "UTC")),
        exit_time=pl.Series([t + timedelta(hours=2), t + timedelta(hours=3)])
        .cast(pl.Datetime("ms", "UTC")),
        fees=9e-4, slippage=2e-4, funding=1e-4,
        **{c: pl.lit(1.0) for c in breaks.FORBIDDEN},
    )  # fmt: skip
    minute = pl.DataFrame({"coin": ["BTC", "BTC"], "time": [t, t + timedelta(hours=2)],
                           "impact_bps": [1.0, 3.0]})  # fmt: skip
    minute = minute.cast({"time": pl.Datetime("ms", "UTC")})
    mapping = pl.DataFrame({"symbol": ["BTCUSDT"], "coin": ["BTC"], "median_impact_bps": [1.0]})
    monkeypatch.setattr(breaks, "simulate", lambda e: done)
    monkeypatch.setattr(breaks.costs, "at_minute", lambda *a: minute)
    monkeypatch.setattr(breaks.pl, "read_parquet", lambda *a: mapping)
    out = breaks.charged(entries)
    assert not set(breaks.FORBIDDEN) & set(out.columns)
    assert out["measured"].to_list() == [True, False]
    # read 4 bp against a median of 2: the trade without its minute pays twice its slippage
    r = breaks.in_risks(out.with_columns(slippage=pl.Series([4e-4, 2e-4])))["cost_r"]
    assert r.to_list() == pytest.approx([0.14, 0.14])


def test_moved_signals_keep_hour_side_and_rank():
    months = pl.datetime_range(breaks.START, breaks.HOLDOUT_START, "1mo", closed="left",
                               time_unit="ms", eager=True)  # fmt: skip
    universe = pl.concat(
        pl.DataFrame({"month": months, "rank": r, "symbol": [f"{r}-{i}" for i in range(39)]})
        for r in (1, 2)
    )
    t = pl.Series([datetime(2023, 1, 5, 7, tzinfo=UTC), datetime(2026, 3, 30, 9, tzinfo=UTC)])
    real = pl.DataFrame({"signal": [0, 1], "symbol": ["1-0", "2-38"], "direction": [1, -1],
                         "cost_r": [0.1, 0.2], "time": t})  # fmt: skip
    real = real.cast({"time": pl.Datetime("ms", "UTC")})
    out = breaks.moved(real, universe)
    assert out.height == 2 * breaks.OFFSETS
    assert out["symbol"].str.head(1).to_list() == out["rank"].cast(pl.String).to_list()
    assert set(out.filter(signal=1)["time"].dt.hour()) == {9}
    assert out["time"].is_between(breaks.START, breaks.HOLDOUT_START, closed="left").all()


def pool(seed: int = 0) -> pl.DataFrame:
    """Two trades a day in five coins, without direction, for every offset."""
    rng, days = np.random.default_rng(seed), (breaks.HOLDOUT_START - breaks.START).days - 5
    n = 2 * days
    t = pl.Series([breaks.START + timedelta(hours=12 * i) for i in range(n)])
    t = t.cast(pl.Datetime("ms", "UTC"))
    return pl.concat(pl.DataFrame({
        "signal": np.arange(n), "offset": k, "time": t, "entry_time": t,
        "exit_time": t.dt.offset_by("10h"), "direction": rng.choice([-1, 1], n),
        "symbol": rng.choice(list("abcde"), n), "stop": 0.02, "cost_r": 0.05,
        "r": rng.choice([-1, 1.5], n, p=[0.6, 0.4]) + 0.3,
    }) for k in range(breaks.OFFSETS))  # fmt: skip


def test_chance_takes_out_the_mean_and_recovers_a_planted_effect():
    a = breaks.arrays(pool())
    assert np.average(a["noise"], weights=a["weight"]) == pytest.approx(0, abs=1e-9)
    assert a["kept"] == pytest.approx(1)
    assert sorted(np.concatenate(a["cells"])) == list(range(len(a["noise"])))
    none, costs, large = (breaks.chance(j, 100, a) for j in ((0, 0), (0, 1), (0.4, 1)))
    assert none["2 net"] < 0.15 and none["3 excess"] < 0.15
    assert costs["all"] == 0 and costs["sharpe"] < none["sharpe"]
    assert large["all"] == 1


def test_bootstrap_t_without_interval_keeps_its_p():
    v, b = np.random.default_rng(0).normal(0.1, 1, 200), np.arange(200) // 10
    whole, short = (bootstrap_t(v, b, "greater", interval=i) for i in (True, False))
    assert short["p"] == whole["p"] and short["ci_low"] is None
