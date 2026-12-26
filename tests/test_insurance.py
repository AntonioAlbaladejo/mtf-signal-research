from datetime import date, timedelta

import numpy as np
import polars as pl
import pytest

from src import insurance as ins
from src import stocks
from src.insurance import MARKETS, WORLDS, YEAR, H

DAYS = [date(2014, 1, 1) + timedelta(days=i) for i in range(300)]


def made_up(seed: int = 0) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    p = np.cumsum(rng.normal(0, 0.01, (300, len(MARKETS))), axis=0)
    return np.full_like(p, 0.2), p


def test_the_ratio_is_that_of_the_21_sessions_after_the_sale():
    v, p = made_up()
    y = ins.ratios(v, p)
    changes = np.diff(p[50 : 50 + H + 1, 0])
    assert y[50, 0] == pytest.approx((changes**2).sum() * YEAR / H / 0.2**2)
    assert np.isnan(y[-H:]).all() and not np.isnan(y[-H - 1]).any()


def test_a_later_price_changes_nothing_before_its_window():
    v, p = made_up()
    other = p.copy()
    other[200:] += 1
    a, b = ins.ratios(v, p), ins.ratios(v, other)
    np.testing.assert_array_equal(a[: 200 - H], b[: 200 - H])
    assert (a[200 - H] != b[200 - H]).all()


def test_a_missing_price_spreads_its_change_and_a_long_gap_drops_the_sale():
    v, p = made_up()
    p[100, 0] = np.nan
    p[100:105, 1] = np.nan
    y = ins.ratios(v, p)
    half = (p[101, 0] - p[99, 0]) ** 2 / 2
    start = 100 - H
    expected = (np.diff(p[start:100, 0]) ** 2).sum() + half
    assert y[start, 0] == pytest.approx(expected * YEAR / H / 0.2**2)
    assert np.isnan(y[104, 1]) and np.isnan(y[104 - H, 1])
    assert not np.isnan(y[[103, 105], 1]).all() and not np.isnan(y[90, 1])


def test_prices_move_to_their_session_and_splits_are_undone():
    iv = {m: pl.DataFrame({"date": DAYS, "iv": [0.2] * 300}) for m in MARKETS}
    split = ins.SPLITS["AAPL"][0]
    price = [70.0 if d <= split else 10.0 for d in DAYS]  # the file of a day has the close before
    rows = pl.DataFrame({"day": DAYS, "symbol": ["AAPL"] * 300, "price": price})
    days, _, p = ins.on_sessions(iv, rows)
    j = MARKETS.index("AAPL")
    assert np.isnan(p[-1, j]) and np.allclose(p[:-1, j], np.log(70))
    assert days == DAYS


def test_nothing_after_the_cut_of_each_market_is_read(tmp_path, monkeypatch):
    days = [date(2016, 12, 30), date(2017, 1, 3), date(2020, 12, 31), date(2021, 1, 4)]
    rows = [{"day": d, "cusip": "", "symbol": m, "text": "", "price": 1.0}
            for d in days for m in ("AAPL", "GLD", "OTHER")]  # fmt: skip
    monkeypatch.setattr(stocks, "closes", lambda path: pl.DataFrame(rows))
    kept = ins._closes(tmp_path)
    assert kept.filter(pl.col("symbol") == "AAPL")["day"].to_list() == days[:1]
    assert kept.filter(pl.col("symbol") == "GLD")["day"].to_list() == days[:3]
    assert set(kept["symbol"]) == {"AAPL", "GLD"}

    (tmp_path / "fails").mkdir()
    for name in ("202012b", "202101a", "202401a"):
        (tmp_path / "fails" / f"{name}.zip").touch()
    opened = []

    class Pool:
        def __init__(self, *args, **kwargs): ...
        def __enter__(self):
            return self

        def __exit__(self, *args): ...
        def map(self, f, files):
            opened.extend(p.stem for p in files)
            return [kept]

    monkeypatch.setattr(ins.spacs, "ROOT", tmp_path)
    monkeypatch.setattr(ins, "ROOT", tmp_path)
    monkeypatch.setattr(ins, "ProcessPoolExecutor", Pool)
    ins.build()
    assert opened == ["202012b"]


def test_the_copy_on_this_machine_stops_at_the_cuts():
    if not (ins.ROOT / "prices.parquet").exists():
        pytest.skip("the copy is not on this machine")
    prices = pl.read_parquet(ins.ROOT / "prices.parquet")
    for m, d in ins.implied().items():
        assert d["date"].max() < ins.end(m)
        assert prices.filter(pl.col("symbol") == m)["day"].max() < ins.end(m)


@pytest.mark.parametrize("name", WORLDS)
def test_the_insured_variance_of_the_made_up_series_is_fair(name):
    y = ins.fair(WORLDS[name], 250_000, 4, np.random.default_rng(3))
    assert y.mean() == pytest.approx(1, abs=0.03)


def test_only_the_root_after_the_mean_removes_the_bias():
    y = ins.fair(WORLDS["shocks"], 400_000, 9, np.random.default_rng(4))
    found = {k: v.mean() for k, v in ins.advantages(ins.parts(y).sum(axis=0)).items()}
    assert found["plain"] > 0.03 and found["lognormal"] > 0.01
    assert abs(found["exact"]) < 0.01


def test_an_advantage_is_measured_in_parts_of_the_insured_volatility():
    y = ins.fair(WORLDS["steady"], 400_000, 9, np.random.default_rng(5))
    cells = ins.cells(ins.advantages(ins.parts(y * 0.9**2).sum(axis=0))["exact"])
    assert all(v == pytest.approx(0.1, abs=0.01) for v in cells.values())
    np.testing.assert_allclose(ins.concavity(y), ins.concavity(y * 0.9**2))


def test_whole_weights_of_the_cells_and_the_assumed_advantage():
    by_market = np.arange(9.0)
    c = ins.cells(by_market)
    assert (c["commodities"], c["bond"], c["stocks"]) == (1, 3, 6)
    assert c["all"] == pytest.approx(10 / 3)
    a = ins.assumed(0.03)
    assert a["commodities"] == pytest.approx(0.0622, abs=1e-4)
    assert a["bond"] == pytest.approx(0.0773, abs=1e-4)
    assert a["all"] == pytest.approx((a["commodities"] + a["bond"] + a["stocks"]) / 3)


def test_the_cost_falls_with_the_price_of_the_options():
    base = ins.cost(100, 0.2, ins.EFFECTIVE)
    # 4.61 dollars for both options; 6.8 cents to sell them and 5.7 shares at half a cent
    assert base == pytest.approx((0.068 + 5.67 * 0.005) / 4.606, rel=0.02)
    assert ins.cost(200, 0.2, ins.EFFECTIVE) == pytest.approx(base / 2)
    assert ins.cost(100, 0.2, ins.QUOTED) > base
