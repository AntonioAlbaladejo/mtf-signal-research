from datetime import UTC, datetime, timedelta

import numpy as np
import polars as pl
import pytest

from src import costs
from src.venues import DAY, HOUR, daily, equity, hourly, ledger, positions, random_books, signals

T0 = datetime(2024, 1, 10, 8, tzinfo=UTC)
MS = pl.Datetime("ms", "UTC")


def sig(diffs, **over):
    """One coin's decisions, one a day from T0, all tradable unless `over` says otherwise."""
    n = len(diffs)
    base = {
        "symbol": ["A"] * n, "time": [T0 + DAY * i for i in range(n)], "bn": [100.0] * n,
        "priced": [True] * n, "diff": diffs, "rank": [1] * n, "round_trip": [0.002] * n,
        "final": [False] * n,
    }  # fmt: skip
    return pl.DataFrame(base | over, schema_overrides={"time": MS, "rank": pl.Int64})


def units(s, end=30):
    held = positions(s, T0, T0 + DAY * end)
    return dict(zip(held["time"].to_list(), held["units"].to_list(), strict=True))


def test_opens_only_when_four_weeks_cover_the_round_trip_and_closes_when_the_sign_turns():
    u = units(sig([0.0004, 0.0006, 0.0001, -0.0001, -0.0006]))
    # 0.1 of the capital at a price of 100; positive is long Binance, short Hyperliquid
    assert u == {
        T0 + DAY: 0.001, T0 + 2 * DAY: 0.001, T0 + 3 * DAY: 0.0, T0 + 4 * DAY: -0.001
    }  # fmt: skip


def test_closes_outside_the_universe_at_the_last_price_and_at_the_end():
    d = [0.001] * 3
    assert units(sig(d, rank=[1, None, None]))[T0 + DAY] == 0
    assert units(sig(d, final=[False, False, True]))[T0 + 2 * DAY] == 0
    assert units(sig(d), end=2)[T0 + 2 * DAY] == 0


def test_no_trade_without_both_prices():
    u = units(sig([0.001, -0.001, -0.001], priced=[True, False, True]))
    assert u[T0 + DAY] == 0.001 and u[T0 + 2 * DAY] == -0.001


def test_resized_on_the_first_of_the_month():
    n = 24  # to 2 February
    u = units(sig([0.001] * n, bn=[100.0] * 21 + [200.0] * 3))
    assert u[T0 + 21 * DAY] == 0.001
    assert u[T0 + 22 * DAY] == 0.0005  # 1 February


def hours(n=49, **cols):
    time = [T0 + HOUR * i for i in range(n)]
    base = {"symbol": ["A"] * n, "time": time, "bn": [100.0] * n, "hl": [100.0] * n,
            "hl_rate": [0.0] * n, "bn_rate": [0.0] * n}  # fmt: skip
    return pl.DataFrame(base | cols, schema_overrides={"time": MS})


def one_day_long_binance():
    return positions(sig([0.001, 0.001]), T0, T0 + DAY)


def test_ledger_by_hand():
    bn, hl = [100.0] * 24 + [110.0] * 25, [100.0] * 24 + [109.0] * 25
    hl_rate, bn_rate = [0.0] * 49, [0.0] * 49
    hl_rate[0] = bn_rate[0] = 1.0  # settles as it opens: belongs to whoever held before
    hl_rate[24], bn_rate[8] = 0.002, 0.001  # both while held
    hl_rate[25] = 1.0  # after it closed
    held = one_day_long_binance()
    f = ledger(hours(bn=bn, hl=hl, hl_rate=hl_rate, bn_rate=bn_rate), held, pl.Series([0.001] * 2))
    q, first, last = 0.001, f.row(0, named=True), f.row(1, named=True)
    assert first["gap"] == pytest.approx(q * (10 - 9))
    assert first["funding"] == pytest.approx(q * (0.002 * 109 - 0.001 * 100))
    assert first["leg"] == pytest.approx(q * 10)
    assert first["fees"] == pytest.approx(q * (0.0005 + costs.TAKER) * 100)
    assert first["slippage"] == pytest.approx(q * 0.001 * 200)
    # the exit is sized in coins, at what they are worth by then
    assert last["fees"] == pytest.approx(q * (0.0005 * 110 + costs.TAKER * 109))
    assert last["gap"] == last["funding"] == 0


def test_a_reversal_pays_twice_and_starts_a_new_trip():
    held = positions(sig([0.001, -0.001, -0.001]), T0, T0 + 2 * DAY)
    f = ledger(hours(), held, pl.Series([0.0] * held.height))
    turn = f.filter(pl.col("time") == T0 + DAY).sort("trip")
    assert turn["trip"].to_list() == [1, 2]
    assert turn["turnover"].to_list() == pytest.approx([0.2, 0.2])


def test_net_charges_the_bill_of_an_earlier_date_on_idle_days_too():
    bill = pl.DataFrame({"date": [T0.date() - DAY, T0.date()], "bill": [0.0001, 0.0002]})
    empty = ledger(hours(), one_day_long_binance(), pl.Series([0.0] * 2)).clear()
    r = daily(empty, T0, T0 + DAY, bill)
    assert r["net"].to_list() == pytest.approx([-0.0001, -0.0002])


def test_equity_takes_the_worst_side_of_each_venue():
    bars = pl.DataFrame({"symbol": ["A"], "time": [T0 + HOUR], "high": [120.0], "low": [90.0]},
                        schema_overrides={"time": MS})  # fmt: skip
    worst = equity(bars, hours(), one_day_long_binance())["worst"].item()
    assert worst == pytest.approx((0.5 - 0.001 * 20) / 0.12)  # Hyperliquid's short is the worse


def raw(n=24 * 20, seed=0):
    """Minute closes, Binance and Hyperliquid funding, as the archives store them."""
    rng, start = np.random.default_rng(seed), T0 - timedelta(days=9)
    end = [start + HOUR * (i + 1) for i in range(n)]
    price = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, n)))
    minutes = pl.DataFrame({"symbol": "A", "time": end, "bn": price, "volume": 1.0},
                           schema_overrides={"time": MS})  # fmt: skip
    funding = minutes.filter(pl.col("time").dt.hour() % 8 == 0).select(
        "symbol", time=pl.col("time") + pl.duration(milliseconds=20), funding_rate=pl.lit(0.0001)
    )
    hl = pl.DataFrame(
        {"coin": "a", "time": [t - HOUR for t in end], "mid": price / 10, "impact_bps": 1.0,
         "funding": rng.normal(0, 0.0001, n)},
        schema_overrides={"time": MS},
    )  # fmt: skip
    return minutes, funding, hl, pl.DataFrame({"symbol": ["A"], "coin": ["a"], "factor": [10.0]})


UNIVERSE = pl.DataFrame({"symbol": ["A"], "rank": [1], "month": [datetime(2024, 1, 1, tzinfo=UTC)]},
                        schema_overrides={"month": MS})  # fmt: skip


def test_hourly_aligns_both_venues_and_marks_missing_prices():
    minutes, funding, hl, mapping = raw()
    hl = hl.with_columns(mid=pl.when(pl.int_range(pl.len()) == 5).then(None).otherwise("mid"))
    hl = hl.filter(pl.int_range(pl.len()) != 6)
    h = hourly(minutes, funding, hl, mapping)
    assert h.height == minutes.height
    assert (h["hl"] / h["bn"] - 1).abs().max() < 1e-9
    assert (~h["priced"]).arg_true().to_list() == [5, 6]
    assert h["hl_rate"][6] == h["hl_rate"][5] and h["bn_rate"].sum() == pytest.approx(
        0.0001 * funding.height
    )


def test_signal_excludes_the_settlement_at_the_decision():
    minutes, funding, hl, mapping = raw()
    s = signals(hourly(minutes, funding, hl, mapping), UNIVERSE).drop_nulls("diff")
    t = s["time"][0]
    window = hl.filter(pl.col("time") + HOUR >= t - 7 * DAY, pl.col("time") + HOUR < t)
    assert window.height == 168
    assert s["diff"][0] == pytest.approx(window["funding"].sum() - 21 * 0.0001)


def test_signals_and_positions_do_not_depend_on_the_future():
    minutes, funding, hl, mapping = raw()

    def book(minutes, funding, hl):
        s = signals(hourly(minutes, funding, hl, mapping), UNIVERSE)
        return s, positions(s, T0, T0 + 8 * DAY)

    cut = T0 + 4 * DAY
    later, rng = pl.col("time") > cut, np.random.default_rng(1)

    def scramble(df, columns, at=later):
        noise = pl.Series(rng.uniform(-2, 2, df.height))
        return df.with_columns(pl.when(at).then(pl.col(c) * noise).otherwise(c) for c in columns)

    s, held = book(minutes, funding, hl)
    s2, held2 = book(
        scramble(minutes, ["bn"]),
        scramble(funding, ["funding_rate"]),
        # the row of an hour is known at its end
        scramble(hl, ["mid", "impact_bps", "funding"], pl.col("time") >= cut),
    )
    past = pl.col("time") <= cut
    assert held.filter(past).height > 0
    assert s.filter(past).drop("final").equals(s2.filter(past).drop("final"))
    assert held.filter(past).equals(held2.filter(past))


def test_random_books_keep_sizes_and_only_change_signs():
    flows = pl.DataFrame({"symbol": ["A", "A", "B"], "trip": [1, 1, 2],
                          "time": [T0, T0 + DAY, T0], "gap": [1.0, 2.0, 4.0],
                          "funding": 0.0}, schema_overrides={"time": MS})  # fmt: skip
    days = pl.DataFrame({"time": [T0, T0 + DAY]}, schema={"time": MS})
    g = random_books(flows, days, ["trip"], 400, seed=0)
    assert {tuple(x) for x in g.tolist()} == {(5, 2), (-5, -2), (3, -2), (-3, 2)}
