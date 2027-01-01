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
    assert why == "no stop or no objective" and np.isfinite(x["move"])


def test_a_market_that_closed_keeps_its_last_price():
    p = walk(days=130)
    n, last = p.n, p.close[-1]
    A.closed(p, p.first + n + 200 * DAY)
    assert p.real == n and p.n == n + 60 * DAY and (p.low[n:] == last).all()
    near = walk(days=130)
    A.closed(near, near.first + n + 10 * DAY)
    assert near.n == n + 10 * DAY  # never beyond the sealed date


def test_each_position_has_one_voice():
    trades = [trade(d, position=k) for d, k in ((10, 0), (100, 0), (101, 2))]
    v, b = A.voices([1.0, 3.0, 5.0], trades, "positions", "quarters")
    assert v.tolist() == [2, 5] and b == ["2022Q1", "2022Q2"]
    assert A.voices([1.0, 3.0, 5.0], trades, "trades", "months")[1] == [
        "2022-01", "2022-04", "2022-04"]  # fmt: skip


def test_maps_move_a_half_year_together():
    trades = [trade(d) | {"own": o, "gap": np.arange(700.0)} for d, o in ((10, 5), (20, 15))]
    for seed in range(5):
        a, b = A.moved(trades, "gap", np.random.default_rng(seed))
        assert (b - a) % 700 == 10 and (a - 5) % 7 == 0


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
        x = dict.fromkeys(("first objective", "last objective", "daily close", "move"), 0.1 * k)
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
    monkeypatch.setattr(A.registry, "records", lambda: log)
    monkeypatch.setattr(A.registry, "log", lambda kind, h, config, results: log.append(
        {"kind": kind, "hypothesis": h, "results": results}))  # fmt: skip
    with pytest.raises(SystemExit):
        A.score()  # not before the validation
    A.random()
    assert log[0]["results"]["alarms"] < 0.1
    log[0]["results"]["passed"] = True
    A.score()
    out = log[1]["results"]
    assert out["answer"].startswith(answer) and out["useful"]["pays"] == (better > 0)
    assert all(out["useful"].values()) == (better > 0)
    with pytest.raises(SystemExit):
        A.score()  # only once
