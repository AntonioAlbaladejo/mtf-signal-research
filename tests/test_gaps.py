from datetime import UTC, date, datetime, timedelta

import numpy as np
import polars as pl
import pytest

from src import gaps
from src.markets import CURRENCIES
from tests.causality import assert_causal


def utc(*a):
    return datetime(*a, tzinfo=UTC)


def bars(prices: dict[datetime, float], symbol: str = "EURUSD") -> pl.DataFrame:
    """Minutes by opening, each at one price from its open to its close."""
    opened = pl.Series(list(prices), dtype=pl.Datetime("us", "UTC"))
    p = list(prices.values())
    return pl.DataFrame(
        {"symbol": symbol, "open_time": opened, "time": opened + timedelta(minutes=1)}
        | dict.fromkeys(["open", "high", "low", "close", "volume"], p)
    ).sort("time")


# Friday 6 March 2020 in winter time, Sunday 8 March in summer time
WEEKEND = {
    utc(2020, 3, 6, 21, 59): 1.0,  # 16:59, the reference
    utc(2020, 3, 6, 22, 0): 9.0,
    utc(2020, 3, 8, 22, 4): 9.0,
    utc(2020, 3, 8, 22, 6): 1.01,  # 18:06, no quote at 18:05
    utc(2020, 3, 8, 22, 59): 9.0,
    utc(2020, 3, 8, 23, 0): 1.02,  # 19:00
    utc(2020, 3, 9, 6, 59): 9.0,
    utc(2020, 3, 9, 7, 2): 1.03,  # 3:02 on Monday
}


def test_panel_follows_daylight_saving_and_missing_minutes():
    row = gaps.panel(bars(WEEKEND).lazy()).row(0, named=True)
    assert row["sunday"] == date(2020, 3, 8)
    assert [row[k] for k in ("ref", "signal", "entry", "exit")] == [1.0, 1.01, 1.02, 1.03]


def test_holidays_are_skipped_and_an_order_without_price_is_cancelled():
    no_friday = {t: p for t, p in WEEKEND.items() if t.day != 6}
    assert gaps.panel(bars(no_friday).lazy()).is_empty()
    no_entry = {t: p for t, p in WEEKEND.items() if t != utc(2020, 3, 8, 23, 0)}
    rows = gaps.positions(gaps.panel(bars(no_entry).lazy()))
    assert rows["entry"].item() is None and rows["weight"].item() == 0
    no_exit = {t: p for t, p in WEEKEND.items() if t != utc(2020, 3, 9, 7, 2)}
    late = gaps.positions(gaps.panel(bars(no_exit | {utc(2020, 3, 9, 21, 0): 1.02}).lazy()))
    on_time = gaps.positions(gaps.panel(bars(WEEKEND).lazy()))
    extra = gaps.arrays(late)[1]["cost"] - gaps.arrays(on_time)[1]["cost"]
    assert extra[0].tolist() == pytest.approx([0.01 / 365] + [0] * 6)  # a night of financing
    rows = gaps.positions(gaps.panel(bars(no_exit).lazy()))
    with pytest.raises(ValueError):  # never dropped in silence
        gaps.arrays(rows)


def test_positions_go_against_the_gap_from_the_threshold_to_the_cap(monkeypatch):
    monkeypatch.setattr(gaps, "FALSE_GAP_BP", dict.fromkeys(CURRENCIES, 2.0))
    bp = [19.0, 30.0, -30.0, 500.0, -21.0]
    rows = pl.DataFrame({"symbol": "EURUSD", "sunday": date(2010, 1, 3), "ref": 1.0, "entry": 1.0,
                         "signal": np.exp(np.array(bp) / 1e4)})  # fmt: skip
    got = gaps.positions(rows)["weight"] * 7
    assert got.to_list() == pytest.approx([0, -0.5, 0.5, -1, 0.35])
    # from 2014 the gap is corrected to the one between mid prices
    got = gaps.positions(rows.with_columns(sunday=date(2015, 1, 4)))["weight"] * 7
    assert got.to_list() == pytest.approx([-0.35, -32 / 60, 28 / 60, -1, 0])


def test_the_gap_and_the_weight_never_use_what_follows_the_signal():
    rng = np.random.default_rng(0)
    # the week after, whose Friday is already in summer time
    summer = [t - timedelta(hours=t.day == 6) for t in WEEKEND]
    summer = [t + timedelta(weeks=1) for t in summer]
    prices = {t + timedelta(weeks=w): 1 + rng.normal(0, 0.004) for w in range(12) for t in summer}

    def fn(b: pl.DataFrame) -> pl.DataFrame:
        # an order without a price is cancelled after the signal, so every one is taken as filled
        rows = gaps.positions(gaps.panel(b.lazy()).with_columns(entry=1.0))
        known = pl.col("sunday").cast(pl.Datetime("us", "UTC")) + pl.duration(hours=22, minutes=30)
        return rows.with_columns(time=known)

    assert fn(bars(prices))["weight"].abs().sum() > 0
    assert_causal(fn, bars(prices), ["gap", "weight"], cuts=40)


def test_costs_are_fractions_and_a_flat_market_loses_them():
    rows = pl.DataFrame({"symbol": "EURUSD", "sunday": date(2020, 3, 8), "ref": 1.0,
                         "signal": 1.01, "entry": 1.01, "exit": 1.01, "night": False})  # fmt: skip
    days, a = gaps.arrays(gaps.positions(rows))
    net = a["weight"] * a["move"] - abs(a["weight"]) * a["cost"]
    paid = 1.5 * (0.4 + gaps.SPREAD_BP["EURUSD"][1]) / 1e4 / 7
    assert days == [date(2020, 3, 8)] and net.sum() == pytest.approx(-paid)


def test_criteria_accept_a_steady_gain_and_refuse_noise_or_one_currency():
    days = [date(2003, 1, 5) + timedelta(weeks=2 * i) for i in range(520)]
    rng = np.random.default_rng(1)
    noise = rng.normal(0, 1, (520, 7))
    assert all(gaps.criteria(noise + 0.5, days).values())
    assert not gaps.criteria(noise - noise.mean(), days)["deflated"]
    one = np.full((520, 7), -0.1)
    one[:, 0] = 2 + noise[:, 0]
    got = gaps.criteria(one, days)
    assert got["deflated"] and not got["currencies"]


def test_tick_spreads_measure_the_false_gap():
    stamps = {"20200306 165900000": (1.0, 1.0002), "20200308 180500000": (0.9999, 1.0003),
              "20200308 190100000": (1.0, 1.0002), "20200309 030100000": (1.0, 1.0001)}  # fmt: skip
    # the source counts from London in 2020: an hour behind New York on that Sunday and Monday
    shift = {
        "20200308 18": "20200308 17",
        "20200308 19": "20200308 18",
        "20200309 03": "20200309 02",
    }
    ticks = pl.DataFrame(
        [(shift.get(s[:11], s[:11]) + s[11:], str(b), str(a), "0") for s, (b, a) in stamps.items()],
        ["stamp", "bid", "ask", "volume"],
        orient="row",
    )
    row = gaps.tick_spreads(ticks).row(0, named=True)
    assert row["sunday"] == date(2020, 3, 8)
    assert row["gap_bid"] == pytest.approx(-1, abs=0.01)
    assert row["gap_mid"] == pytest.approx(0, abs=0.01)
    assert row["gap_mid"] - row["gap_bid"] == pytest.approx(
        (row["signal"] - row["ref"]) / 2, abs=0.01
    )
    assert (row["entry"], row["exit"]) == pytest.approx((2, 1), abs=0.01)


def test_the_dollar_is_removed_and_a_later_entry_uses_its_own_price():
    weight = np.zeros((1, 7))
    weight[0, CURRENCIES.index("EURUSD")], weight[0, CURRENCIES.index("USDJPY")] = 0.1, 0.04
    side = np.array([-1 if m.startswith("USD") else 1 for m in CURRENCIES])
    left = gaps.without_dollar({"weight": weight})["weight"] * side
    assert left.sum() == pytest.approx(0)  # as many dollars bought as sold
    # a common move of the dollar earns nothing
    assert left[0, 0] - left[0, 1] == pytest.approx((weight * side)[0, 0] - (weight * side)[0, 1])
    late = WEEKEND | {utc(2020, 3, 9, 0, 0): 1.05}  # 20:00 on Sunday
    row = gaps.panel(bars(late).lazy(), gaps.DELAYED).row(0, named=True)
    assert (row["signal"], row["entry"]) == (1.01, 1.05)


def book(days: int, undone: float) -> tuple[list, dict]:
    """One currency with gaps of 40 and 80 bp, of which a share is undone, plus noise."""
    rng = np.random.default_rng(3)
    gap = np.zeros((days, 7))
    gap[:, 0] = rng.choice([-80, -40, 40, 80], days) / 1e4
    weight = -np.clip(gap, -gaps.CAP, gaps.CAP) / gaps.CAP / 7
    move = -undone * gap + rng.normal(0, 1e-3, (days, 7)) * (gap != 0)
    label = [date(2003, 1, 5) + timedelta(weeks=2 * i) for i in range(days)]
    return label, {"gap": gap, "weight": weight, "move": move, "cost": np.full((days, 7), 1e-4)}


def test_validation_hides_a_real_gain_and_the_parts_add_up():
    days, a = book(520, undone=0.3)
    got = gaps.validate(days, a, books=300)
    assert max(got["rejected"].values()) < 0.1 and abs(got["mean"]) < 4 * got["se"]
    exams, parts = gaps.describe(days, a, (days, a))
    assert parts["all"]["undone"] == pytest.approx(0.3, abs=0.03)
    for split in (("gap_up_to_60", "gap_over_60"), ("until_2012", "since_2013")):
        for k in ("positions", "gross", "net"):
            assert sum(parts[s][k] for s in split) == pytest.approx(parts["all"][k])
    assert exams["one_hour_later"]["effect"] > exams["double_costs"]["effect"] > 0


def test_the_test_and_the_sealed_period_wait_for_what_comes_before(monkeypatch):
    read = pytest.fail  # nothing may be read
    monkeypatch.setattr(gaps.markets, "scan", lambda *a, **k: read("data were read"))
    records = []
    monkeypatch.setattr(gaps.registry, "records", lambda: records)
    for command in ("H21", "holdout"):
        with pytest.raises(SystemExit):
            gaps.run(command)
    records.append({"hypothesis": "H21", "results": {"passed": True, "examined": False}})
    with pytest.raises(SystemExit):
        gaps.run("holdout")
