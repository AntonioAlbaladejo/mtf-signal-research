from datetime import date, datetime, timedelta

import numpy as np
import polars as pl
import pytest

from src import flows
from src import small_effects as s


def make(first=date(2005, 6, 1), last=date(2009, 3, 20), skip=None, seed=0) -> dict:
    """Four made-up series on weekdays, without those in `skip`."""
    rng = np.random.default_rng(seed)
    days = [d for d in pl.date_range(first, last, "1d", eager=True) if d.weekday() < 5]
    days = [d for d in days if not (skip and skip[0] <= d <= skip[1])]
    n = len(days)
    vix = 20 + 5 * np.sin(np.arange(n) / 40) + rng.normal(0, 1, n)
    vx = []
    for year in range(2006, 2011):
        for month in range(1, 13):
            e = flows.scheduled(year, month)
            alive = [(d, v) for d, v in zip(days, vix, strict=True) if 0 <= (e - d).days <= 200]
            price = 20 + 0.7 * (np.array([v for _, v in alive]) - 20) + rng.normal(0, 0.5)
            vx += [(d, e, float(p)) for (d, _), p in zip(alive, price, strict=True)]
    return {
        "us": pl.DataFrame({"date": days, "mkt_rf": rng.normal(0, 0.01, n), "rf": 0.0001}),
        "dgs10": pl.DataFrame({"date": days, "yield": 4 + rng.normal(0, 0.05, n).cumsum()}),
        "vix": pl.DataFrame({"date": days, "vix": vix}),
        "vx": pl.DataFrame(vx, schema=["date", "expiry", "settle"], orient="row"),
        "spx": pl.LazyFrame(
            {"time": [datetime(2011, 1, 3, 20, 30)], "close": [100.0]},
            schema={"time": pl.Datetime("us", "UTC"), "close": pl.Float64},
        ),
    }


def test_both_positions_ignore_the_future():
    data, cut = make(), date(2008, 5, 14)
    other = make(seed=1)
    mixed = {
        k: pl.concat([v.filter(pl.col("date") <= cut), other[k].filter(pl.col("date") > cut)])
        for k, v in data.items()
        if k != "spx"
    } | {"spx": data["spx"]}
    p, q = s.panel(data), s.panel(mixed)
    seen = (p["date"] <= cut).sum()
    assert (s.weights(p)[:seen] == s.weights(q)[:seen]).all()
    a, b = s.vix(data, p), s.vix(mixed, q)
    known = (a["date"] <= cut).sum() + 1  # the position held over the next session is known too
    assert a["pos"][:known].equals(b["pos"][:known]) and a["pos"][:known].abs().sum() > 0
    assert a["gross"][: known - 1].equals(b["gross"][: known - 1])
    # the data ending there changes nothing either, except the trades it cannot close
    short = {k: v.filter(pl.col("date") <= cut) for k, v in data.items() if k != "spx"}
    r = s.panel(short | {"spx": data["spx"]})
    assert s.weights(r) == pytest.approx(s.weights(p)[:seen])
    c = s.vix(short | {"spx": data["spx"]}, r)
    assert c["pos"][: known - 9].equals(a["pos"][: known - 9])


def frame(eq, left, gap=None):
    n = len(eq)
    return pl.DataFrame({"eq": eq, "bond": [0.0] * n, "gap": gap or [False] * n, "left": left})


def test_the_calendar_signal_sells_what_rose_and_reverses_on_the_first_session():
    # stocks fall on the last two sessions, enough to turn the month's sign
    eq = [0.05, 0, 0, 0, 0, 0, 0, -0.06, 0, 0.0, 0.0]
    w = s.weights(frame(eq, [8, 7, 6, 5, 4, 3, 2, 1, 0, 6, 5]))
    quiet = s.weights(frame(eq, [30, 29, 28, 27, 26, 25, 24, 23, 22, 21, 20]))
    calendar = 2 * (w - quiet)
    assert calendar == pytest.approx([0, 0, 0, 0, -1, -1, -1, 1, 1, 1, 0])  # the last 1: fourth
    # from the end, when the month was still up


def test_the_threshold_signal_averages_26_bands():
    w = s.weights(frame([0.01, 0.0], [20, 19]))
    up = 0.6 * 1.01 / (0.6 * 1.01 + 0.4) - 0.6  # 0.238 points: bands 0, 0.1 and 0.2 % rebalance
    assert w == pytest.approx([-up / 0.015 / 2, -up * 23 / 26 / 0.015 / 2])


def test_par_bond_earns_the_coupon_and_loses_with_yields():
    y = np.array([0.04])
    assert s.par(y, y) == pytest.approx([1.0])
    assert s.par(y, y + 0.001)[0] == pytest.approx(1 - 0.0081, abs=1e-4)


def test_late_fills_pay_the_move_after_the_close():
    data = make()
    p = s.panel(data)
    moved = p.with_columns(late=pl.lit(0.002))
    a, b = s.rebalancing(p), s.rebalancing(moved, late=True)
    trade = np.diff(a["pos"].to_numpy(), prepend=0.0)
    assert (a["gross"] - b["gross"]).to_numpy()[1:] == pytest.approx(trade[1:] * 0.002)


def test_the_close_and_ten_minutes_later_are_read_in_new_york_time():
    data = make(date(2011, 1, 3), date(2011, 1, 7))
    at = [datetime(2011, 1, 4, 20, 30), datetime(2011, 1, 4, 21, 0), datetime(2011, 1, 4, 21, 10)]
    spx = pl.DataFrame({"time": at, "close": [100.0, 101.0, 102.01]})
    data["spx"] = spx.with_columns(pl.col("time").dt.replace_time_zone("UTC")).lazy()
    p = s.panel(data)
    assert p["last"].to_list() == pytest.approx([0, 0.01, 0, 0, 0])
    assert p["late"].to_list() == pytest.approx([0, 0.01, 0, 0, 0])


def test_vix_trades_last_five_sessions_and_wait_one_to_open():
    data = make()
    p = s.panel(data)
    v = s.vix(data, p)
    pos = v["pos"].to_numpy()
    runs = np.split(pos, np.flatnonzero(np.diff(pos)) + 1)
    assert {len(r) for r in runs if r[0]} == {s.HOLD}
    assert (v["cost"].to_numpy()[pos == 0] == 0).all()
    late = s.vix(data, p, lag=2)["pos"].to_numpy()
    assert (late[1:-10] == pos[:-11]).all()
    # the side is that of the roll two closes earlier: signal, then a full session until the trade
    first = int(np.flatnonzero(pos)[0])
    assert np.sign(v["roll"][first - 1]) == -pos[first]
    assert abs(v["roll"][first - 1]) > s.ROLL


def test_a_flat_hedge_leaves_the_change_of_the_future():
    data = make()
    p = s.panel(data).with_columns(eq=pl.lit(0.0))  # stocks never move
    v = s.vix(data, p)
    on = v.filter(pl.col("pos") != 0)
    assert on["gross"].abs().max() > 0
    same = (on["gross"] - on["pos"] * on["unit"]).abs() < 1e-9
    assert same.mean() > 0.6  # equal unless the front month changed during the trade


def test_unread_months_earn_nothing_and_close_every_state():
    data = make(skip=(date(2007, 5, 9), date(2007, 9, 30)))
    p = s.panel(data)
    i = p["gap"].to_list().index(True, 1)
    assert p["date"][i] == date(2007, 10, 1)
    assert p["eq"][i] == p["bond"][i] == 0
    assert p["left"][i - 1] == 17  # weekdays left in May, not the end of the month
    assert s.weights(p)[i] == 0
    v = s.vix(data, p)
    j = v["date"].to_list().index(date(2007, 10, 1))
    assert v["pos"][j] == v["pos"][j + 1] == v["unit"][j] == 0


def test_the_book_is_at_equal_risk_and_judged_over_the_average_position():
    days = [date(2006, 12, 29), date(2007, 1, 2), date(2007, 1, 3)]

    def piece(days, pos, unit):
        x = pl.DataFrame({"date": days, "pos": pos, "unit": unit})
        return x.with_columns(gross=pl.col("pos") * pl.col("unit"), cost=pl.lit(0.001))

    pieces = {
        "rebalancing": piece(days, [1.0, 0.0, 2.0], [0.01, 0.01, 0.01]),
        "vix": piece(days[1:], [1.0, -1.0], [0.02, 0.02]),
    }
    r = s.book(pieces)
    root = 2**0.5
    assert r["net"].to_list() == pytest.approx([0.009, 0.018 / root, (0.019 - 0.021) / root])
    assert r["over"].to_list() == pytest.approx([-0.001, 0.008 / root, (0.009 - 0.021) / root])
    fixed = s.book(pieces, {"rebalancing": 0.0, "vix": 0.0}, costs=2)
    assert fixed["over"].equals(fixed["net"]) and fixed["net"][0] == pytest.approx(0.008)


def test_displaced_books_keep_the_positions_and_the_returns():
    data = make()
    pieces = {"vix": s.vix(data, s.panel(data))}
    d = s.displaced(pieces, np.random.default_rng(3))["vix"]
    assert sorted(d["pos"]) == sorted(pieces["vix"]["pos"])
    assert not d["pos"].equals(pieces["vix"]["pos"])
    assert d["gross"].to_list() == pytest.approx((d["pos"] * pieces["vix"]["unit"]).to_list())


def test_a_strong_book_passes_and_an_empty_one_does_not():
    rng = np.random.default_rng(4)
    days = [d for d in pl.date_range(s.START, date(2023, 2, 17), eager=True) if d.weekday() < 5]
    noise = rng.normal(0, 0.006, len(days))
    names = [f"{p}{k}" for p in ("", "rebalancing_", "vix_") for k in ("net", "over")]
    good = pl.DataFrame({"date": days} | {n: noise + 0.0005 for n in names})
    assert all(s.judge(good)["checks"].values())
    empty = pl.DataFrame({"date": days} | {n: noise - noise.mean() for n in names})
    assert not s.judge(empty)["checks"]["sharpe"]


def test_costs_start_with_their_table():
    days = pl.Series([date(1996, 5, 1), date(1997, 5, 1), date(2013, 1, 2) + timedelta(1)])
    assert s.rate(flows.STOCK_BP, days).tolist() == [0.0, 2.5, 1.2]
