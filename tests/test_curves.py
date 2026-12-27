from datetime import date

import numpy as np
import pytest

from src import curves
from src.curves import AGED, NODES, Curve

local = pytest.mark.skipif(not curves.ROOT.exists(), reason="needs the downloaded curves")


def made(months: int = 90, par: bool = False, seed: int = 0) -> Curve:
    rng = np.random.default_rng(seed)
    level = 0.06 + np.cumsum(rng.normal(size=(months, 1)) * 0.002, axis=0)
    slope = 0.001 + np.cumsum(rng.normal(size=(months, 1)) * 0.0002, axis=0)
    bend = rng.normal(size=(months, 5)) * 0.0003
    now = level + slope * NODES + bend
    return Curve(1950 * 12 + np.arange(months), now, now - slope / 12, level[:, 0] - 0.005, par)


@pytest.mark.parametrize("par", [False, True])
def test_positions_do_not_see_the_future(par):
    c = made(par=par)
    before = curves.positions(c)
    for cut in (30, 47, 71):
        rng = np.random.default_rng(cut)
        future = np.arange(len(c.month)) > cut
        noise = np.where(future, rng.uniform(0.5, 1.5, len(future)), 1.0)
        other = c._replace(now=c.now * noise[:, None], aged=c.aged * noise[:, None],
                           short=c.short * noise)  # fmt: skip
        after = curves.positions(other)
        for name, x in before.items():
            assert np.isfinite(x[cut]).all()
            np.testing.assert_array_equal(x[: cut + 1], after[name][: cut + 1])
            assert not np.allclose(x[cut + 2 :], after[name][cut + 2 :], equal_nan=True)


@local
def test_nothing_from_2000_on():
    for name, c in curves.load().items():
        assert c.month[-1] == 1999 * 12 + 11, name
        assert np.isfinite(c.now[-1]).all()
        assert np.isnan(curves.returns(c)[-1]).all()  # it would need January 2000


@local
def test_months_are_the_calendar_ones():
    data = curves.load()
    for name, c in data.items():
        assert (np.diff(c.month) == 1).all(), name
    # published yield of 30 December 1999
    assert data["JP"].now[-1, 0] == pytest.approx(0.00360)


def test_weights_are_the_best_ones_without_duration():
    rng = np.random.default_rng(3)
    for _ in range(20):
        signal = rng.normal(size=5)
        w = curves.neutral(signal, NODES)
        assert w @ NODES == pytest.approx(0, abs=1e-12) and np.abs(w).max() <= 1 + 1e-12
        # no other allowed book adds up more signal
        tries = rng.uniform(-1, 1, size=(4000, 5))
        tries[:, 4] = -(tries[:, :4] @ NODES[:4]) / NODES[4]
        tries = tries[np.abs(tries[:, 4]) <= 1]
        assert (tries @ signal).max() <= w @ signal + 1e-12


def test_gains_of_a_month():
    now, short = np.full((2, 5), 0.05), np.full(2, 0.05)
    flat = Curve(np.array([0, 1]), now, now, short, False)
    # a flat curve that does not move earns its own rate
    assert np.abs(curves.returns(flat)[0]).max() < 1e-4
    assert np.abs(curves.carry(flat._replace(par=True))).max() < 1e-4
    up = flat._replace(now=now + [[0], [0.01]], aged=now + [[0], [0.01]])
    np.testing.assert_allclose(curves.returns(up)[0], -0.01 * AGED, rtol=0.06)
    par = up._replace(par=True)
    np.testing.assert_allclose(curves.returns(par)[0], -0.01 * curves.duration(par)[0], rtol=0.06)


def test_momentum_skips_the_last_month():
    r = np.arange(30.0)[:, None] * np.ones((1, 5))
    m = curves.momentum(r)
    # at the end of month 20 the last return known is the one that began in month 19: skipped
    assert m[20, 0] == np.mean(np.arange(8, 19))
    assert np.isnan(m[11]).all()


def test_interpolation_and_whole_curves():
    years = np.arange(1.0, 11.0)
    cubic = 3 + 0.4 * years - 0.03 * years**2 + 0.001 * years**3
    x = AGED[2]
    assert curves.between(years, cubic, x) == pytest.approx(
        3 + 0.4 * x - 0.03 * x**2 + 0.001 * x**3
    )
    assert np.isnan(curves.between(years[1:], cubic[1:], AGED[0]))
    full = dict(zip(years, cubic, strict=True))
    part = {k: v for k, v in full.items() if k != 5}
    days = [(date(1990, 1, 30), full), (date(1990, 1, 31), part), (date(1990, 2, 20), full)]
    got = curves.last_curves(days)
    assert list(got) == [1990 * 12] and got[1990 * 12][0] == date(1990, 1, 30)


def test_risk_is_the_same_in_each_country():
    c = made(400)
    x = curves.positions(c)["carry"]
    g = (x * curves.returns(c)).sum(axis=1)
    assert np.nanstd(g) * 12**0.5 == pytest.approx(curves.TARGET, rel=0.2)
    month, total, each = curves.together({"a": (c.month, g), "b": (c.month, g)})
    np.testing.assert_allclose(total, 2 * each[0])
    assert len(month) == np.isfinite(g).sum()


def test_costs_count_orders_and_changes_of_contract():
    x = np.zeros((2, 5))
    x[0] = [1, 0, 0, 0, -1]
    x[1] = [1, 0, 0, 0, -1]
    month = np.array([1995 * 12, 1995 * 12 + 1])
    side = 2.2e-4  # the larger of both tables for the United Kingdom
    np.testing.assert_allclose(curves.charged("UK", month, x), [(2 + 2 / 3) * side, 2 / 3 * side])


def test_a_bad_fit_invents_carry_and_a_month_of_delay_removes_it():
    c = made(200)
    assert not np.any(curves.invented(c, 0, 0.0, 2)["half"])
    for prompt, delayed in curves.invented(c, 5, 0.0, 30).values():
        assert prompt > 0.1 and abs(delayed) < prompt / 4


def test_validation_accepts_noise_and_rejects_a_bad_test(monkeypatch):
    rng = np.random.default_rng(0)
    month = np.arange(1975 * 12, 2000 * 12)
    total = rng.normal(size=len(month))
    monkeypatch.setattr(curves, "_gains", lambda: dict.fromkeys(curves.CELLS, (month, total, None)))
    assert curves.validate(150, 300)["all_cells"] < 0.12
    monkeypatch.setattr(curves, "test", lambda *a: {"p": 0.01})
    assert not curves.validate(5, 10)["passed"]


def test_answers_split_the_gain_and_add_up():
    month = 1975 * 12 + np.arange(300)
    data = {c: made(300, c == "JP", k)._replace(month=month)
            for k, c in enumerate(("US", *curves.COUNTRIES))}  # fmt: skip
    out = curves.evaluate(data, 300)
    parts = out["described"]
    split = parts["average positions"]["effect"] + parts["what changes"]["effect"]
    assert split == pytest.approx(out["effect"])
    assert out["effect"] - out["cost"] == pytest.approx(parts["after costs"]["effect"])
    assert out["effect"] == pytest.approx(
        sum(out["years"].values()) / parts["average positions"]["n"] * 12
    )
    assert out["positive_years"][1] == 23  # 1977 to 1999: the first year is not complete
    late = parts["a month later"]["effect"]
    assert out["a_month_later"] == pytest.approx(late)


def test_the_map_runs_once_and_only_after_its_validation(monkeypatch):
    monkeypatch.setattr(curves, "load", lambda: pytest.fail("it read the curves"))
    seen = []
    monkeypatch.setattr(curves.registry, "records", lambda: seen)
    with pytest.raises(SystemExit, match="did not pass"):
        curves.h34()
    seen.append({"hypothesis": "H34.random", "results": {"passed": True}})
    with pytest.raises(SystemExit, match="already run"):
        curves.random()
    seen.append({"hypothesis": "H34", "results": {}})
    with pytest.raises(SystemExit, match="already run"):
        curves.h34()
