import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import numpy as np
import polars as pl
import pytest

from src import announced as A
from src.forecasts import DAY, Prices, alike

T0 = datetime(2022, 1, 1, tzinfo=UTC)
DAYS = 300


def walk(seed: int = 0, days: int = DAYS) -> Prices:
    n = days * DAY
    close = 100 * np.exp(np.cumsum(np.random.default_rng(seed).normal(0, 0.003, n)))
    open_ = np.r_[100, close[:-1]] * (1 + np.random.default_rng(seed + 1).normal(0, 3e-4, n))
    p = Prices(pl.DataFrame({
        "open_time": [T0 + timedelta(minutes=5 * i) for i in range(n)], "open": open_,
        "high": np.maximum(open_, close) * 1.0005, "low": np.minimum(open_, close) * 0.9995,
        "close": close,
    }).with_columns(pl.col("open_time").dt.cast_time_unit("ms")))  # fmt: skip
    return A.closed(p, p.first + p.n)


P = walk()


def trade(day: float = 100.3, **changes) -> dict:
    at = int((T0 + timedelta(days=day)).timestamp()) + 61
    own = -(-at // 300) - P.first
    return {
        "id": 0, "at": at, "asset": "X", "crypto": True, "side": 1, "shown": P.open[own],
        "order": None, "stop": P.open[own] * 0.95, "objectives": [P.open[own] * 1.05],
        "value": False, "kind": "new", "prior": None, "position": 0, "approx": False,
        "on_close": False, "late": False,
    } | changes  # fmt: skip


def slow(p, i, side, stop, goals, size, close_only) -> float:
    """The rules of PROTOCOL §45, bar by bar."""
    price, left = p.open[i], dict.fromkeys(range(len(goals)))
    for t in range(i, i + size):
        near, far = (p.low[t], p.high[t]) if side > 0 else (p.high[t], p.low[t])
        stopped = None
        if close_only:
            if p.ends[t] and side * (p.close[t] - stop * price) <= 0:
                stopped = p.close[t]
        elif side * (near - stop * price) <= 0:
            stopped = side * min(side * p.open[t], side * stop * price)
        for k, g in enumerate(goals):
            if left[k] is not None:
                continue
            reached = side * (far - g * price) >= 0
            if stopped is not None and not (close_only and reached):
                left[k] = stopped
            elif reached:
                left[k] = side * max(side * p.open[t], side * g * price)
        if stopped is not None:
            break
    out = [p.close[i + size - 1] if v is None else v for v in left.values()]
    return side * (np.mean(out) / price - 1) / abs(1 - stop)


@pytest.mark.parametrize("side", [1, -1])
@pytest.mark.parametrize("close_only", [False, True])
def test_results_follow_the_rules_bar_by_bar(side, close_only):
    at = np.random.default_rng(3).integers(0, 200 * DAY, 25)
    for risk, goals in ((0.02, [0.03, 0.08]), (0.1, [0.05, 0.1, 0.4])):
        levels = (1 - side * risk, [1 + side * g for g in goals])
        got = A.results(P, at, side, *levels, 20 * DAY, close_only)
        want = [slow(P, i, side, *levels, 20 * DAY, close_only) for i in at]
        assert got == pytest.approx(want, rel=1e-9)


def test_stop_first_in_the_same_bar_and_gaps_fill_at_the_open():
    def bars(o, h, low, c):
        return SimpleNamespace(open=np.array(o), high=np.array(h), low=np.array(low),
                               close=np.array(c))  # fmt: skip

    both = bars([100.0, 100], [100.0, 120], [100.0, 80], [100.0, 100])
    assert A.results(both, [0], 1, 0.9, [1.1], 2)[0] == pytest.approx(-1)
    gap = bars([100.0, 80], [100.0, 80], [100.0, 80], [100.0, 80])
    assert A.results(gap, [0], 1, 0.9, [1.1], 2)[0] == pytest.approx(-2)
    assert A.results(gap, [0], -1, 1.1, [0.9], 2)[0] == pytest.approx(2)


def test_levels_say_why_a_trade_is_left_out():
    t = trade(shown=100.0, stop=95.0, objectives=[110.0, 120.0])
    why, stop, goals = A.levels(t, 101.0)
    assert (
        why == "scored" and stop == pytest.approx(95 / 101) and goals[1] == pytest.approx(120 / 101)
    )
    for changes, price, reason in (
        ({"order": 90.0}, 100.0, "waiting order"),
        ({"stop": None}, 100.0, "no stop or no objective"),
        ({"objectives": []}, 100.0, "no stop or no objective"),
        ({"shown": None}, 100.0, "no price on the chart"),
        ({}, 106.0, "another price on the chart"),
        ({"stop": 99.5}, 99.0, "stop or objective already passed"),
        ({"objectives": [101.0]}, 102.0, "stop or objective already passed"),
        ({"stop": 99.5}, 100.0, "stop too near"),
    ):
        assert A.levels(t | changes, price)[0] == reason
    # market value: another unit, the same proportions
    why, stop, goals = A.levels(t | {"value": True}, 0.002)
    assert why == "scored" and stop == pytest.approx(0.95) and goals[0] == pytest.approx(1.1)
    why, stop, _ = A.levels(t | {"asset": "CAT"}, 100_000.0)
    assert why == "scored" and stop == pytest.approx(0.95)


@pytest.fixture
def cheap(monkeypatch):
    monkeypatch.setattr(A, "round_trip", lambda asset: 0.001)


def test_the_trade_starts_after_publication_and_its_control_is_the_mean_of_days_alike(cheap):
    t = trade()
    why, x = A.place(t, lambda _: P)
    own = -(-t["at"] // 300) - P.first
    assert why == "scored" and P.first + own > t["at"] / 300
    r = A.results(P, [own], 1, 0.95, [1.05], 60 * DAY)[0]
    assert x["r"] == pytest.approx(r) and x["cost"] == pytest.approx(0.001 / 0.05)
    at = np.arange(own % DAY + 28 * DAY, P.n - 60 * DAY + 1, DAY)
    every = A.results(P, at, 1, 0.95, [1.05], 60 * DAY)
    daily = np.log(P.open[own % DAY :: DAY])
    vol = np.array([np.std(np.diff(daily[i - 28 : i + 1]), ddof=1) for i in at // DAY])
    assert x["gap"] == pytest.approx(every - alike(every, vol))
    assert at[x["own"]] == own


def test_nothing_after_the_end_of_a_trade_changes_its_result(cheap):
    t, other = trade(), walk()
    end = -(-t["at"] // 300) - P.first + 60 * DAY
    for c in ("open", "high", "low", "close"):
        x = getattr(other, c)
        setattr(other, c, np.r_[x[:end], x[end:] * 3])
    assert A.place(t, lambda _: other)[1]["r"] == A.place(t, lambda _: P)[1]["r"]


def test_trades_without_sample_are_left_out(cheap):
    assert A.place(trade(), lambda _: None) == ("no price", None)
    assert A.place(trade(20), lambda _: P)[0] == "no history"
    assert A.place(trade(250), lambda _: P)[0] == "ends in the sealed period"
    why, x = A.place(trade(stop=None), lambda _: P)
    assert why == "no stop or no objective" and np.isfinite(x["move"]).all()


def test_a_market_that_closed_keeps_its_last_price():
    p = walk(days=130)
    n, last = p.n, p.close[-1]
    A.closed(p, p.first + n + 200 * DAY)
    assert p.real == n and p.n == n + 60 * DAY and (p.low[n:] == last).all()
    near = walk(days=130)
    A.closed(near, near.first + n + 10 * DAY)
    assert near.n == n + 10 * DAY  # never beyond the sealed date


def test_each_position_has_one_voice():
    gaps = (1.0, 3.0, 5.0)
    trades = [trade(d, position=k) | {"own": 0, "gap": np.full(700, g)}
              for d, k, g in ((10, 0, gaps[0]), (100, 0, gaps[1]), (101, 2, gaps[2]))]  # fmt: skip
    out = A.one_voice(trades)
    assert out["effect"] == pytest.approx(3.5) and (out["n"], out["blocks"]) == (2, 2)


def test_maps_move_a_half_year_together():
    trades = [trade(d) | {"own": o, "gap": np.arange(700.0)} for d, o in ((10, 5), (20, 15))]
    later = trade(200) | {"own": 5, "gap": np.arange(700.0)}
    a, b, c = A.elsewhere([*trades, later], "gap", 50, 0).T
    assert ((b - a) % 700 == 10).all() and ((a - 5) % 7 == 0).all()
    assert (a != c).any()


@pytest.mark.parametrize("way", A.WAYS)
def test_chance_compares_with_the_maps(way):
    rng = np.random.default_rng(6)
    maps, blocks = rng.normal(0, 1, (4000, 160)), [str(k // 10) for k in range(160)]
    own = rng.normal(0, 1, 160)
    own -= own.mean()
    none, some, much = A.chance(own, maps, blocks, way, (0.0, 0.16, 0.5))
    assert none["p"] > 0.9 and 0.02 < some["p"] < 0.1 and much["p"] < 0.001
    assert some["ci_low"] < some["ci80_low"] < 0.16 < some["ci80_high"] < some["ci_high"]
    # the interval leaves out zero when the test rejects it
    assert all((x["ci_low"] > 0) == (x["p"] < 0.05) for x in (none, some, much))
    assert A.chance(-own - 0.5, maps, blocks, way)[0]["ci_high"] < 0


@pytest.fixture
def market(monkeypatch):
    monkeypatch.setattr(A, "prices", lambda _: P)
    return A.coarse("X")


def test_a_market_upside_down(market):
    days = np.ones(3000)
    same = A.turned(market, days)
    bars = P.n // A.SPAN
    assert same.open == pytest.approx(P.open[:: A.SPAN] / P.open[0])
    assert same.high.max() == pytest.approx(P.high.max() / P.open[0])
    mirror = A.turned(market, -days)
    assert mirror.open == pytest.approx(1 / same.open) and len(mirror.low) == bars
    assert mirror.low == pytest.approx(1 / same.high)
    days[10] = -1
    one = A.turned(market, days)
    k = 11 * A.PER_DAY  # only that day changes, and the later ones keep their moves
    assert one.open[: k - A.PER_DAY + 1] == pytest.approx(same.open[: k - A.PER_DAY + 1])
    assert np.diff(np.log(one.open[k:])) == pytest.approx(np.diff(np.log(same.open[k:])))


@pytest.mark.parametrize("side", [1, -1])
def test_outcomes_are_the_results_of_every_row(market, side):
    p = A.turned(market, np.random.default_rng(7).choice([-1.0, 1.0], 3000))
    at = np.arange(3, p.n - 360, 6)
    for risk, goals in ((0.02, [0.03, 0.08]), (0.1, [0.05, 0.1, 0.4])):
        plan = (1 - side * risk, [1 + side * g for g in goals])
        got = A.outcomes(A.windows(p, at, 360), side, *plan)
        assert got == pytest.approx(A.results(p, at, side, *plan, 360), rel=1e-9)


def test_a_market_without_direction_is_read_as_the_real_one(market, cheap, monkeypatch):
    """Without tosses, each trade gets the gaps of `place` with bars of four hours."""
    seen = {}
    monkeypatch.setattr(A, "elsewhere", lambda made, *_: seen.update(made=made) or np.zeros((9, 2)))
    monkeypatch.setattr(A, "chance", lambda *_: [{"p": 1.0}])
    monkeypatch.setattr(A.np.random, "default_rng", lambda _: SimpleNamespace(
        choice=lambda _, n: np.ones(n)))  # fmt: skip
    trades = [trade(d) | {"plan": (0.95, [1.05])} for d in (100.3, 150.6)]
    A.ready(trades, {"X": market})
    A.without_direction((0, 0))
    for t, made in zip(trades, seen["made"], strict=True):
        four = -(-t["at"] // 14400) - market.first
        day = A.calendar(A.turned(market, np.ones(3000)), four, 360, 6)
        assert day[0][made["own"]] == four and len(made["gap"]) == len(day[0])
        # entries a few hours apart: close, not equal
        assert np.corrcoef(made["gap"], A.place(t, lambda _: P)[1]["gap"])[0, 1] > 0.5


def test_answers():
    def t(effect, p, high):
        return {"effect": effect, "p": p, "ci_high": high}

    assert A.verdict(t(0.5, 0.01, 0.9)) == "better than chance"
    assert A.verdict(t(-0.5, 0.01, -0.1)) == "worse than chance"
    assert A.verdict(t(0.0, 0.9, 0.19)) == "no sign of it"
    assert A.verdict(t(0.1, 0.5, 0.5)) == "cannot be known"


def made_up(better: float) -> tuple[list[dict], list[dict], A.Counter]:
    """Trades of 2022 to 2025 on random results, with `better` R more than their controls."""
    rng = np.random.default_rng(5)
    out = []
    for k in range(200):
        gap = rng.normal(0, 1.5, 900)
        own = int(rng.integers(0, 900))
        gap[own] += better
        x = dict.fromkeys(("first objective", "last objective", "daily close", "move"), gap)
        at = int((T0 + timedelta(days=float(rng.uniform(100, 1400)))).timestamp())
        out.append(trade() | x | {"at": at,
            "asset": "AB"[k % 2], "why": "scored", "own": own, "gap": gap, "gap_trend": gap,
            "r": gap[own], "hit": gap[own] > 0, "hit_control": 0.5, "cost": 0.02, "position": k,
        })  # fmt: skip
    extra = out[0] | {"why": "no stop or no objective"}
    return out, [*out, extra, extra | {"at": out[1]["at"]}], A.Counter(scored=200)


@pytest.mark.parametrize("better, answer", [(1.0, "better than chance"), (-1.0, "worse than")])
def test_validation_and_score_from_end_to_end(monkeypatch, better, answer):
    log = []
    monkeypatch.setattr(A, "every", lambda: made_up(better))
    monkeypatch.setattr(A, "REPS", 500)
    monkeypatch.setattr(A, "workers", lambda _: SimpleNamespace(
        map=lambda _, jobs: ({w: [(k + 0.5) % 20 / 20] for w in A.WAYS} for _, k in jobs),
        shutdown=lambda **_: None))  # fmt: skip
    monkeypatch.setattr(A.registry, "records", lambda: log)
    monkeypatch.setattr(A.registry, "log", lambda kind, h, config, results: log.append(
        {"kind": kind, "hypothesis": h, "results": json.loads(json.dumps(results))}))  # fmt: skip
    with pytest.raises(SystemExit):
        A.score()  # not before the validation
    A.random()
    assert log[0]["results"]["passed"] and log[0]["results"]["alarms"] == pytest.approx(
        0.05, abs=0.01
    )
    with pytest.raises(SystemExit):
        A.random()  # only once
    A.score()
    out = log[1]["results"]
    assert out["answer"].startswith(answer) and out["useful"]["pays"] == (better > 0)
    assert all(out["useful"].values()) == (better > 0)
    with pytest.raises(SystemExit):
        A.score()  # only once
