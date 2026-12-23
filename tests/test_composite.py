import random
from datetime import UTC, datetime, timedelta

import numpy as np
import polars as pl
import pytest

from src import carry, costs
from src.backtest import book
from src.composite import SIGNALS, by_signal, signals, weights
from src.trend import closes
from tests.test_bars import walk

D, H = timedelta(days=1), timedelta(hours=1)
T0 = datetime(2024, 1, 1, tzinfo=UTC)
FIRST = {"A": 0, "B": 0, "C": 0, "D": 0, "E": 0, "F": 100}  # day each symbol starts trading
DAYS = 200


@pytest.fixture
def daily() -> pl.DataFrame:
    d = pl.concat([
        walk(DAYS, D, s, seed=i).filter(pl.col("open_time") >= T0 + n * D)
        for i, (s, n) in enumerate(FIRST.items())
    ])  # fmt: skip
    d = d.with_columns(time=pl.col("open_time") + D)
    return d.with_columns(pl.col("open_time", "time").dt.cast_time_unit("ms"))


def test_signals_match_the_definition_and_all_three_are_required(daily):
    t = [T0 + n * D for n in (60, 128, 129)]  # F has 28 closes at 128, and 28 returns at 129
    cands = pl.DataFrame({"open_time": t}).join(
        pl.DataFrame({"symbol": list(FIRST), "signal": [0.1] * 6}), how="cross"
    )
    got = signals(cands.with_columns(pl.col("open_time").dt.cast_time_unit("ms")), closes(daily))
    assert got.group_by("open_time").len().sort("open_time")["len"].to_list() == [5, 5, 6]
    for r in got.iter_rows(named=True):
        past = daily.filter(pl.col("symbol") == r["symbol"], pl.col("time") <= r["open_time"])
        c = np.log(past.sort("time")["close"].to_numpy())
        assert r["reversal"] == pytest.approx(c[-22] - c[-1])
        assert r["volatility"] == pytest.approx(np.std(np.diff(c)[-28:], ddof=1))


def test_funding_ties_survive_rounding_noise(daily):
    cands = pl.DataFrame({"open_time": [T0 + 60 * D] * 2, "symbol": ["A", "B"],
                          "signal": [0.1 + 0.2, 0.3]})  # fmt: skip
    cands = cands.with_columns(pl.col("open_time").dt.cast_time_unit("ms"))
    assert cands["signal"].n_unique() == 2
    assert signals(cands, closes(daily))["funding"].n_unique() == 1


def test_weights_sum_the_ranks_with_ties_sharing_their_mean():
    c = pl.DataFrame({
        "symbol": list("ABCDE"), "open_time": [T0] * 5, "atr_pct": [0.01] * 5,
        "funding": [1.0, 1.0, 2.0, 3.0, 4.0],  # ranks 1.5, 1.5, 3, 4, 5
        "reversal": [5.0, 1.0, 2.0, 3.0, 4.0],  # ranks 5, 1, 2, 3, 4
        "volatility": [1.0, 5.0, 2.0, 3.0, 4.0],  # ranks 1, 5, 2, 3, 4
    })  # fmt: skip
    # scores 7.5, 7.5, 7, 10, 13: C and A long, B in the middle by symbol, D and E short
    got = dict(weights(c).select("symbol", "weight").iter_rows())
    assert got == pytest.approx({"C": 0.25, "A": 0.25, "D": -0.25, "E": -0.25})
    # without E, the others are ranked again: 5.5, 5.5 + 1, 7, 10 -> A, B long
    got = dict(weights(c.filter(pl.col("symbol") != "E")).select("symbol", "weight").iter_rows())
    assert {s for s, w in got.items() if w > 0} == {"A", "B"}


def test_the_breakdown_splits_the_net_return_by_agreement():
    c = pl.DataFrame({
        "symbol": ["A", "B"] * 2, "open_time": [T0, T0, T0 + 7 * D, T0 + 7 * D],
        "atr_pct": [0.01] * 4, "funding": [1, 2, 2, 1], "reversal": [1, 2, 1, 2],
        "volatility": [2, 1, 2, 1],
    })  # fmt: skip
    rows = pl.DataFrame({  # A long and B short throughout
        "symbol": ["A", "B"] * 14, "open_time": [T0 + i // 2 * D for i in range(28)],
        "units": [1.0, -1.0] * 14, "net": [1.0] * 14 + [10.0] * 14,
    })  # fmt: skip
    got = by_signal(rows, c)
    assert list(got) == SIGNALS
    same = {s: (got[s]["same_side"] * 14 / 365, got[s]["rest"] * 14 / 365) for s in SIGNALS}
    assert same["funding"] == pytest.approx((14, 140))
    assert same["reversal"] == pytest.approx((154, 0))
    assert same["volatility"] == pytest.approx((0, 154))
    assert got["funding"]["same_share"] == 0.5


def test_signals_score_and_book_are_causal(daily, monkeypatch, tmp_path):
    funding = pl.DataFrame({
        "symbol": [s for s in FIRST for _ in range(3 * DAYS)],
        "time": [T0 + i * 8 * H for _ in FIRST for i in range(3 * DAYS)],
        "funding_rate": [random.Random(i).gauss(0, 1e-4) for i in range(18 * DAYS)],
    }).with_columns(pl.col("time").dt.cast_time_unit("ms"))  # fmt: skip
    months = daily["open_time"].dt.truncate("1mo").unique()
    universe = pl.DataFrame({"month": months}).join(
        pl.DataFrame({"symbol": list(FIRST), "rank": range(1, 7)}), how="cross"
    )
    times = carry.rebalances(T0 + 40 * D, T0 + (DAYS - 1) * D)
    hl = pl.DataFrame({"coin": "A", "time": [T0 + i * H for i in range(24 * DAYS)],
                       "impact_bps": 2.0, "funding": 1e-5})  # fmt: skip
    hl = hl.with_columns(pl.col("time").dt.cast_time_unit("ms"))
    mapping = pl.DataFrame({"symbol": ["A"], "coin": ["A"], "first_hl": [T0],
                            "last_hl": [hl["time"].max()], "median_impact_bps": [2.0]})  # fmt: skip
    mapping.write_parquet(tmp_path / "mapping.parquet")
    monkeypatch.setattr(costs, "MAPPING", tmp_path / "mapping.parquet")
    monkeypatch.setattr(costs, "HL", tmp_path)
    monkeypatch.setattr(costs, "hourly", lambda *a, **k: hl)

    def run(d: pl.DataFrame, f: pl.DataFrame) -> list[pl.DataFrame]:
        monkeypatch.setattr(carry, "scan", lambda kind, **k: f.lazy())
        every = carry.candidates(d, f, universe, times)
        cands = signals(every, closes(d)).sort("open_time", "symbol")
        targets = weights(cands).sort("open_time", "symbol")
        rows = book(carry.panel(d, every, times), targets).sort("open_time", "symbol")
        return [cands, targets, rows]

    cands, targets, rows = run(daily, funding)
    assert (rows["gross"] != 0).any() and all(cands[s].n_unique() > 50 for s in SIGNALS)
    rng = random.Random(0)
    for cut in rng.sample(times[:-1].to_list(), 5):
        noise = pl.Series([rng.uniform(0.5, 1.5) for _ in range(daily.height)])
        after = daily.with_columns(
            pl.when(pl.col("time") > cut).then(pl.col(c) * noise).otherwise(pl.col(c))
            for c in ["open", "high", "low", "close"]
        )

        def flipped(late: pl.Expr) -> pl.DataFrame:
            rate = pl.col("funding_rate")
            return funding.with_columns(funding_rate=pl.when(late).then(-rate).otherwise(rate))

        # the settlement at the cut is not in the signal, but the position held until then pays it
        c, t, _ = run(after, flipped(pl.col("time") >= cut))
        known = pl.col("open_time") <= cut
        assert c.filter(known).equals(cands.filter(known)), cut
        assert t.filter(known).equals(targets.filter(known)), cut
        assert not c.filter(~known).equals(cands.filter(~known)), cut
        _, _, r = run(after, flipped(pl.col("time") > cut))
        past = pl.col("open_time") < cut
        assert r.filter(past).equals(rows.filter(past)), cut
