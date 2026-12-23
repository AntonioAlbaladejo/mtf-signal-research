import random
from datetime import UTC, datetime, timedelta

import numpy as np
import polars as pl
import pytest

from src import carry as module
from src import costs
from src.backtest import book
from src.carry import (
    HL_COSTS,
    ar_scores,
    best_months,
    candidates,
    carry,
    criteria,
    days,
    flips,
    listed,
    panel,
    periods,
    rebalances,
    sides,
)
from src.costs import TAKER
from tests.test_bars import walk

D, H = timedelta(days=1), timedelta(hours=1)
T = datetime(2024, 1, 4, tzinfo=UTC)  # a Thursday, so a rebalance
STAMP = timedelta(milliseconds=5)  # settlements are stamped a few ms after the hour


def ms(df: pl.DataFrame, *columns: str) -> pl.DataFrame:
    return df.with_columns(pl.col(columns).dt.cast_time_unit("ms"))


def test_rebalances_fall_every_7_days_from_the_epoch():
    times = rebalances(datetime(2020, 7, 1, tzinfo=UTC), datetime(2020, 7, 16, tzinfo=UTC))
    assert times.to_list() == [datetime(2020, 7, 2, tzinfo=UTC), datetime(2020, 7, 9, tzinfo=UTC)]
    assert {t.isoweekday() for t in times} == {4}


def test_the_signal_sums_the_week_before_t_without_the_settlement_at_t():
    eight = [T - 7 * D + i * 8 * H + STAMP for i in range(-1, 23)]  # t − 7d − 8h ... t + 8h
    four = [T - 7 * D + i * 4 * H for i in range(43)]  # t − 7d ... t, stamped on the hour
    funding = ms(
        pl.DataFrame({
            "symbol": ["A"] * len(eight) + ["B"] * len(four),
            "time": eight + four,
            "funding_rate": [0.001] * len(eight) + [0.0005] * len(four),
        }),
        "time",
    )  # fmt: skip
    got = carry(funding, rebalances(T, T + D)).sort("symbol")
    assert got["settlements"].to_list() == [21, 42]  # t − 7d to t − 8h, and to t − 4h
    assert got["signal"].to_list() == pytest.approx([0.021, 0.021])


def test_sides_short_the_highest_and_long_the_lowest_at_equal_risk():
    cands = pl.DataFrame({
        "symbol": ["A", "B", "C", "D", "E", "F", "G"],
        "open_time": [T] * 5 + [T + 7 * D] * 2,
        "signal": [3.0, 1.0, 2.0, 5.0, 4.0, 1.0, 1.0],
        "atr_pct": [0.01, 0.02, 0.04, 0.01, 0.02, 0.01, 0.03],
    })  # fmt: skip
    w = dict(zip(*sides(cands).select("symbol", "weight"), strict=True))
    # B and C long, D and E short, A (the middle of five) out; F ties G and sorts first
    assert w == pytest.approx(
        {"B": 50 / 225, "C": 25 / 225, "D": -100 / 225, "E": -50 / 225, "F": 0.75, "G": -0.25}
    )


def test_book_trades_to_targets_keeps_untradable_positions_and_closes_ended_symbols():
    rows = [  # symbol, day, open, close, tradable, slip_open, slip_exit
        ("X", 0, 100, 110, True, 0.001, None),
        ("X", 1, 110, 121, True, None, None),
        ("X", 2, 120, 100, True, 0.001, None),
        ("X", 3, 100, 90, True, None, None),
        ("X", 4, 90, 99, False, 0.001, None),  # untradable rebalance: the short is kept
        ("X", 5, 99, 99, True, None, None),
        ("Y", 0, 10, 9, True, 0.001, None),
        ("Y", 1, 9, 8, True, None, 0.002),  # its last bar: closed at the close
    ]
    panel = pl.DataFrame(
        [(s, T + d * D, o, c, t, so, se) for s, d, o, c, t, so, se in rows],
        schema=["symbol", "open_time", "open", "close", "tradable", "slip_open", "slip_exit"],
        orient="row",
    ).with_columns(funding=pl.lit(0.001))
    targets = pl.DataFrame({
        "symbol": ["X", "Y", "X", "X"],
        "open_time": [T, T, T + 2 * D, T + 4 * D],
        "weight": [0.5, -0.5, -0.25, 0.5],
    })  # fmt: skip
    r = book(panel, targets)
    x, y = r.filter(pl.col("symbol") == "X"), r.filter(pl.col("symbol") == "Y")
    short = -0.25 / 120
    assert x["units"].to_list() == pytest.approx([0.005, 0.005, short, short, short, short])
    assert x["gross"].to_list() == pytest.approx(
        [0.05, 0.055, -0.005 + short * -20, short * -10, short * 9, 0.0]
    )
    assert x["long"].to_list() == pytest.approx([0.05, 0.055, -0.005, 0.0, 0.0, 0.0])
    assert x["traded"].to_list() == pytest.approx([0.5, 0.0, (0.005 - short) * 120, 0, 0, 0])
    assert x["fees"].to_list() == pytest.approx([TAKER * t for t in x["traded"]])
    assert x["slippage"].to_list() == pytest.approx([0.001 * t for t in x["traded"]])
    assert x["funding"].to_list() == pytest.approx([0.0005, 0.00055, -0.00025, short * 0.1,
                                                    short * 0.09, short * 0.099])  # fmt: skip
    assert y["gross"].to_list() == pytest.approx([0.05, 0.05])
    assert y["traded"].to_list() == pytest.approx([0.5, 0.05 * 8])
    assert y["slippage"].to_list() == pytest.approx([0.0005, 0.0008])
    assert r["net"].to_list() == pytest.approx(
        (r["gross"] - r["fees"] - r["slippage"] - r["funding"]).to_list()
    )


def test_a_delisted_symbol_ends_at_its_last_traded_bar():
    volume = {"X": [1, 0, 1, 1, 0, 0, 0, 0, 0], "Y": [1] * 9}  # X: an outage, then delisted
    daily = pl.DataFrame({
        "symbol": [s for s in volume for _ in range(9)],
        "open_time": [T - D + i * D for _ in volume for i in range(9)],
        "open": 1.0, "close": 1.0,
        "volume": [float(v) for vs in volume.values() for v in vs],
    })  # fmt: skip
    cands = pl.DataFrame({"symbol": ["X", "Y"]})
    d = days(daily, cands, pl.Series([T, T + 7 * D]))
    x = d.filter(pl.col("symbol") == "X")
    assert x["open_time"].to_list() == [T, T + D, T + 2 * D]  # from the first rebalance
    assert x["tradable"].to_list() == [False, True, True]
    assert x["last"].to_list() == [False, False, True]
    assert not d.filter(pl.col("symbol") == "Y")["last"].any()
    assert d["week"].to_list() == [T] * 3 + [T] * 7 + [T + 7 * D]


def test_random_scores_persist_while_eligible_and_are_redrawn_on_entry():
    cands = pl.DataFrame({
        "symbol": ["A", "A", "A", "B", "B"],
        "open_time": [T, T + 7 * D, T + 14 * D, T, T + 14 * D],
    })  # fmt: skip
    s = ar_scores(cands, 1.0, np.random.default_rng(0))["score"].to_list()
    assert s[0] == s[1] == s[2] and s[3] != s[4]


def test_flips_count_side_changes_between_consecutive_rebalances_only():
    targets = pl.DataFrame({
        "symbol": ["A", "A", "A", "B", "B"],
        "open_time": [T, T + 7 * D, T + 14 * D, T, T + 14 * D],
        "weight": [0.1, 0.2, -0.1, -0.3, 0.3],
    })  # fmt: skip
    assert flips(targets) == 0.5


def test_targets_and_book_are_causal(monkeypatch, tmp_path):
    days = 120
    daily = pl.concat([walk(days, D, s, seed=i) for i, s in enumerate("ABCDE")])
    daily = daily.with_columns(time=pl.col("open_time") + D)
    t0 = daily["open_time"][0]
    funding = pl.DataFrame({
        "symbol": [s for s in "ABCDE" for _ in range(3 * days)],
        "time": [t0 + i * 8 * H + STAMP for _ in "ABCDE" for i in range(3 * days)],
        "funding_rate": [random.Random(i).gauss(0, 1e-4) for i in range(15 * days)],
    })  # fmt: skip
    months = daily["open_time"].dt.truncate("1mo").unique()
    universe = pl.DataFrame({"month": months}).join(
        pl.DataFrame({"symbol": list("ABCDE"), "rank": [1, 2, 3, 4, 5]}), how="cross"
    )
    daily, funding = ms(daily, "open_time", "time"), ms(funding, "time")
    universe = ms(universe, "month")
    times = rebalances(datetime(2024, 1, 20, tzinfo=UTC), datetime(2024, 4, 20, tzinfo=UTC))

    def targets(d: pl.DataFrame, f: pl.DataFrame) -> pl.DataFrame:
        return sides(candidates(d, f, universe, times)).sort("open_time", "symbol")

    # A is on Hyperliquid throughout, the rest pay Binance's funding and the fallback slippage
    hl = pl.DataFrame({
        "coin": "A", "time": [t0 + i * H for i in range(24 * days)],
        "impact_bps": [1.0 + i % 7 for i in range(24 * days)],
        "funding": [1e-5 * (i % 5 - 1) for i in range(24 * days)],
    })  # fmt: skip
    mapping = pl.DataFrame({"symbol": ["A"], "coin": ["A"], "first_hl": [t0],
                            "last_hl": [hl["time"].max()], "median_impact_bps": [2.0]})  # fmt: skip
    mapping.write_parquet(tmp_path / "mapping.parquet")
    monkeypatch.setattr(costs, "MAPPING", tmp_path / "mapping.parquet")
    monkeypatch.setattr(costs, "HL", tmp_path)

    def booked(d: pl.DataFrame, f: pl.DataFrame, h: pl.DataFrame) -> pl.DataFrame:
        monkeypatch.setattr(costs, "hourly", lambda *a, **k: h)
        monkeypatch.setattr(module, "scan", lambda kind, **k: f.lazy())
        rows = book(panel(d, candidates(d, f, universe, times), times), targets(d, f))
        return rows.sort("open_time", "symbol")

    hl = ms(hl, "time")
    expected, rng = targets(daily, funding), random.Random(0)
    base = booked(daily, funding, hl)
    assert (base["funding"] != 0).any() and (base["slippage"] > 0).any()
    assert expected["open_time"].n_unique() == len(times)
    for cut in rng.sample(times.to_list(), 5):
        noise = pl.Series([rng.uniform(0.5, 1.5) for _ in range(daily.height)])
        later = pl.col("time") > cut
        d = daily.with_columns(
            pl.when(later).then(pl.col(c) * noise).otherwise(pl.col(c))
            for c in ["open", "high", "low", "close"]
        )
        f = funding.with_columns(
            funding_rate=pl.when(later).then(-pl.col("funding_rate")).otherwise("funding_rate")
        )
        # a Binance settlement at the cut, stamped just after it, belongs to the day before
        fb = funding.with_columns(
            funding_rate=pl.when(pl.col("time") > cut + STAMP)
            .then(-pl.col("funding_rate")).otherwise("funding_rate")
        )  # fmt: skip
        h = hl.with_columns(
            pl.when(pl.col("time") >= cut).then(pl.col(c) * -3).otherwise(pl.col(c))
            for c in ["impact_bps", "funding"]
        )
        past = pl.col("open_time") < cut
        assert booked(d, fb, h).filter(past).equals(base.filter(past)), cut
        got = targets(d, f).filter(pl.col("open_time") <= cut)
        assert got.equals(expected.filter(pl.col("open_time") <= cut)), cut


def test_best_months_split_the_total():
    days = [datetime(2024, m, d, tzinfo=UTC) for m in (1, 2, 3, 4) for d in (1, 2)]
    r = pl.DataFrame({"open_time": days, "net": [1.0, 1.0, -3.0, 0.0, 2.0, 2.0, 0.5, 0.5]})
    b = best_months(r)
    assert [m["month"] for m in b["months"]] == ["2024-03", "2024-01", "2024-04"]
    assert (b["sum"], b["total"], b["without"]) == (7.0, 4.0, -3.0)


def test_criteria_widen_the_standard_error_only_when_returns_persist():
    e = np.random.default_rng(0).normal(0.05, 1, 28 * 60 + 1)
    trending, reverting = e[1:] + e[:-1], e[1:] - e[:-1] + 0.05
    months = pl.Series(np.arange(28 * 60) // 28)
    up, down = criteria(trending, months), criteria(reverting, months)
    assert up["variance_ratio_28d"] > 1 > down["variance_ratio_28d"]
    assert up["z"] == pytest.approx(module.psr_z(trending) / up["variance_ratio_28d"] ** 0.5)
    assert down["z"] == pytest.approx(module.psr_z(reverting))


def test_listed_keeps_only_coins_on_hyperliquid_at_the_rebalance():
    t = [HL_COSTS + i * 7 * D for i in range(-1, 3)]
    cands = pl.DataFrame({"symbol": ["A"] * 4 + ["B"] * 4 + ["C"], "open_time": t * 2 + t[2:3]})
    mapping = pl.DataFrame({"symbol": ["A", "B"], "first_hl": [t[0], t[2] - D],
                            "last_hl": [t[3], t[2] + D]})  # fmt: skip
    got = listed(cands, mapping).sort("symbol", "open_time")
    assert got.rows() == [("A", t[1]), ("A", t[2]), ("A", t[3]), ("B", t[2])]


def test_periods_cover_every_day_once_per_split():
    n = 1200
    days = [datetime(2021, 6, 1, tzinfo=UTC) + i * D for i in range(n)]
    net = np.random.default_rng(0).normal(0, 1, n)
    parts = periods(pl.DataFrame({"open_time": days, "net": net}))
    for by, count in (("year", 4), ("third", 3), ("costs", 2)):
        split = [x for x in parts if x["by"] == by]
        assert len(split) == count and sum(x["days"] for x in split) == n
        assert sum(x["net"] * x["days"] for x in split) == pytest.approx(net.sum() * 365)
    assert [x["days"] for x in parts if x["by"] == "third"] == [400] * 3
    assert parts[-1]["from"] == HL_COSTS
