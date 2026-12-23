import math
import random
from datetime import UTC, datetime, timedelta

import numpy as np
import polars as pl
import pytest

from src import carry, costs
from src.backtest import book
from src.trend import LOOKBACKS, MAX_GROSS, VOL, against_bitcoin, closes, synthetic, weights
from tests.test_bars import walk

D, H = timedelta(days=1), timedelta(hours=1)
T0 = datetime(2024, 1, 1, tzinfo=UTC)
FIRST = {"A": 0, "B": 0, "C": 0, "D": 150, "E": 190}  # day each symbol starts trading
DAYS = 300


@pytest.fixture
def daily() -> pl.DataFrame:
    d = pl.concat([
        walk(DAYS, D, s, seed=i).filter(pl.col("open_time") >= T0 + n * D)
        for i, (s, n) in enumerate(FIRST.items())
    ])  # fmt: skip
    d = d.with_columns(time=pl.col("open_time") + D)
    return d.with_columns(pl.col("open_time", "time").dt.cast_time_unit("ms"))


def cands_at(times: list[datetime]) -> pl.DataFrame:
    """Every symbol is a candidate at every time, with a different size."""
    c = pl.DataFrame({"open_time": times}).join(
        pl.DataFrame({"symbol": list(FIRST), "atr_pct": [0.01, 0.02, 0.03, 0.04, 0.05]}),
        how="cross",
    )
    return c.with_columns(pl.col("open_time").dt.cast_time_unit("ms"))


def test_weights_match_the_definition_written_out(daily):
    times = [T0 + n * D for n in (170, 200, 230, 299)]
    got = weights(cands_at(times), closes(daily)).rows_by_key(["open_time", "symbol"], unique=True)
    atr_pct, seen = dict(zip(FIRST, (0.01, 0.02, 0.03, 0.04, 0.05), strict=True)), 0
    for t in times:
        raw, past = {}, {}
        for s in FIRST:
            c = daily.filter(pl.col("symbol") == s, pl.col("time") <= t).sort("time")["close"]
            signs = [np.sign(c[-1] - c[-1 - n]) for n in LOOKBACKS if len(c) > n]
            if len(c) <= 28:
                assert (t, s) not in got  # not eligible without a 28-day return
                continue
            raw[s] = np.mean(signs) / atr_pct[s]
            r = np.diff(np.log(c.to_numpy()))[-90:]
            past[s] = np.r_[np.zeros(90 - len(r)), r]
        vol = np.std(sum(raw[s] * past[s] for s in raw)) * math.sqrt(365)
        k = min(VOL / vol, MAX_GROSS / sum(map(abs, raw.values())))
        for s in raw:
            assert got[t, s][0] == pytest.approx(raw[s] * k)
            seen += 1
    assert seen == len(got) == 3 + 4 + 5 + 5


def test_the_gross_notional_is_capped_when_volatility_is_low(daily):
    quiet = daily.with_columns(close=(pl.col("close").log() / 1000).exp())
    w = weights(cands_at([T0 + 250 * D]), closes(quiet))
    assert w["weight"].abs().sum() == pytest.approx(MAX_GROSS)


def test_a_book_without_signals_keeps_zero_weights(daily):
    flat = daily.with_columns(close=pl.lit(5.0))
    assert weights(cands_at([T0 + 250 * D]), closes(flat))["weight"].to_list() == [0.0] * 5


def test_synthetic_signals_are_available_where_the_real_ones_are(daily):
    c, rng = closes(daily), np.random.default_rng(0)
    draw = synthetic(c, rng)
    assert (np.isfinite(draw) == np.isfinite(c.log)).all()
    cands = cands_at([T0 + n * D for n in range(170, 300, 7)])
    real, random_ = weights(cands, c), weights(cands, c, draw)
    assert real.select("symbol", "open_time").equals(random_.select("symbol", "open_time"))
    assert not real["weight"].equals(random_["weight"])
    steps = np.diff(synthetic(c, rng)[max(LOOKBACKS) :, :3], axis=0)
    assert np.std(steps) == pytest.approx(1, abs=0.1)
    assert np.corrcoef(steps.T)[np.triu_indices(3, 1)].mean() == pytest.approx(0.53, abs=0.12)


def test_against_bitcoin_scales_it_to_the_strategy_and_keeps_its_falling_years():
    days = [datetime(2022, 12, 1, tzinfo=UTC) + i * D for i in range(60)]
    close = [100.0 - i if i < 31 else 70.0 + i for i in range(60)]  # falls in 2022, rises in 2023
    btc = pl.DataFrame({"symbol": "BTCUSDT", "open_time": days, "close": close})
    parts = {c: 0.0 for c in carry.COMPONENTS}
    r = pl.DataFrame({"open_time": days[1:]} | parts).with_columns(
        net=pl.Series(np.random.default_rng(0).normal(0, 0.01, 59))
    )
    got = against_bitcoin(r, btc)
    assert [y["year"] for y in got["fell"]] == [2022]
    assert got["fell"][0]["btc"] == pytest.approx(70 / 100 - 1)
    x = np.diff(close) / np.array(close[:-1])
    scaled = x.mean() / x.std(ddof=1) * r["net"].std() * 365
    assert got["hold"]["annual"] == pytest.approx(scaled)


def test_signal_scale_and_book_are_causal(daily, monkeypatch, tmp_path):
    funding = pl.DataFrame({
        "symbol": [s for s in FIRST for _ in range(3 * DAYS)],
        "time": [T0 + i * 8 * H for _ in FIRST for i in range(3 * DAYS)],
        "funding_rate": [random.Random(i).gauss(0, 1e-4) for i in range(15 * DAYS)],
    }).with_columns(pl.col("time").dt.cast_time_unit("ms"))  # fmt: skip
    months = daily["open_time"].dt.truncate("1mo").unique()
    universe = pl.DataFrame({"month": months}).join(
        pl.DataFrame({"symbol": list(FIRST), "rank": range(1, 6)}), how="cross"
    )
    times = carry.rebalances(T0 + 60 * D, T0 + (DAYS - 1) * D)
    hl = pl.DataFrame({"coin": "A", "time": [T0 + i * H for i in range(24 * DAYS)],
                       "impact_bps": 2.0, "funding": 1e-5})  # fmt: skip
    hl = hl.with_columns(pl.col("time").dt.cast_time_unit("ms"))
    mapping = pl.DataFrame({"symbol": ["A"], "coin": ["A"], "first_hl": [T0],
                            "last_hl": [hl["time"].max()], "median_impact_bps": [2.0]})  # fmt: skip
    mapping.write_parquet(tmp_path / "mapping.parquet")
    monkeypatch.setattr(costs, "MAPPING", tmp_path / "mapping.parquet")
    monkeypatch.setattr(costs, "HL", tmp_path)
    monkeypatch.setattr(costs, "hourly", lambda *a, **k: hl)
    monkeypatch.setattr(carry, "scan", lambda kind, **k: funding.lazy())

    def run(d: pl.DataFrame) -> tuple[pl.DataFrame, pl.DataFrame]:
        cands = carry.candidates(d, funding, universe, times)
        targets = weights(cands, closes(d))
        rows = book(carry.panel(d, cands, times), targets)
        return targets, rows.sort("open_time", "symbol")

    targets, rows = run(daily)
    assert targets["weight"].n_unique() > 100 and (rows["gross"] != 0).any()
    rng = random.Random(0)
    for cut in rng.sample(times.to_list(), 5):
        noise = pl.Series([rng.uniform(0.5, 1.5) for _ in range(daily.height)])
        after = daily.with_columns(
            pl.when(pl.col("time") > cut).then(pl.col(c) * noise).otherwise(pl.col(c))
            for c in ["open", "high", "low", "close"]
        )
        t, r = run(after)
        known = pl.col("open_time") <= cut
        assert t.filter(known).equals(targets.filter(known)), cut
        assert not t.filter(~known).equals(targets.filter(~known)) or cut == times[-1]
        past = pl.col("open_time") < cut
        assert r.filter(past).equals(rows.filter(past)), cut
