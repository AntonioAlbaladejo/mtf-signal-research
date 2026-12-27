from datetime import date

import numpy as np
import pytest

from src import sectors
from src.sectors import CELLS, FAR, LAG, Cell, Panel

HAVE = (sectors.ROOT / sectors.FROZEN[0]).exists()
needs_copy = pytest.mark.skipif(not HAVE, reason="the copy is not on this machine")


def market(seed: int = 0, sessions: int = 900, count: int = 6) -> np.ndarray:
    return sectors.made_up(np.random.default_rng(seed), count, 1, sessions)[:, 0]


def panel(total: np.ndarray, start: str = "1995-01-01") -> Panel:
    dates = np.datetime64(start) + np.arange(len(total))
    return Panel(dates, [str(i) for i in range(total.shape[1])], total, np.full(len(total), 1e-4))


def by_hand(total: np.ndarray):
    """The rule of PROTOCOL §26, one sector and one day at a time."""
    n, k = total.shape
    price = np.cumprod(1 + total, axis=0)
    move = np.abs(np.diff(price, axis=0, prepend=price[:1]))

    def ema(x, m):
        e = x[0]
        for v in x[1:]:
            e = 2 / (m + 1) * v + (1 - 2 / (m + 1)) * e
        return e

    def band(t, j, m, side):
        middle = ema(price[: t + 1, j], m)
        width = 2 * 1.4 * move[t - m + 1 : t + 1, j].mean()
        window = price[t - m + 1 : t + 1, j]
        return min(window.max(), middle + width) if side > 0 else max(window.min(), middle - width)

    held, stop, out = np.zeros(k), [None] * k, np.zeros((n, k))
    for t in range(1, n):
        held = held * (1 + total[t])
        goal = np.zeros(k)
        for j in range(k):
            if stop[j] is None:
                if t >= 59 and price[t, j] >= band(t - 1, j, 20, 1):
                    stop[j] = band(t, j, 40, -1)
            elif price[t, j] < stop[j]:
                stop[j] = None
            else:
                stop[j] = max(stop[j], band(t, j, 40, -1))
            if stop[j] is not None:
                goal[j] = 0.015 / k / total[t - 13 : t + 1, j].std(ddof=1)
        goal /= max(goal.sum(), 1)
        new = np.array([g if abs(h - g) > 0.1 * g else h for h, g in zip(held, goal, strict=True)])
        held = goal if new.sum() > 1 else new
        out[t] = held
    return out


def test_the_rule_is_the_one_written():
    total = market(1, 400, 4)
    held, traded, orders = sectors.rule(total)
    assert np.allclose(held, by_hand(total))
    assert (held > 0).any() and (held == 0).all(axis=1)[:59].all()
    assert held.sum(axis=1).max() <= 1 + 1e-12
    before = np.vstack([np.zeros(4), held[:-1]]) * (1 + total)
    assert np.allclose(traded, np.abs(held - before)) and np.array_equal(orders, traded > 0)


def test_no_position_sees_the_future():
    total = market(2)
    whole = sectors.rule(total)
    for cut in (100, 401, 733):
        later = total.copy()
        later[cut:] = 5 * market(cut)[cut:]
        for a, b in zip(whole, sectors.rule(later), strict=True):
            assert np.array_equal(a[:cut], b[:cut])


def test_it_earns_from_two_sessions_after_the_decision():
    total = market(3, 1096)
    p = panel(total, "1998-01-01")
    held = sectors.rule(total)
    s = sectors.study(p, Cell(6, 1999, 1999), held)
    i = int(np.flatnonzero(p.dates == np.datetime64("1999-01-01"))[0])
    mine = held[0][i - LAG : i + 365 - LAG]
    assert s.years == 1 and len(s.dates) == 365
    assert np.allclose(s.average, mine.mean(axis=0))
    assert np.allclose(
        s.position * s.excess, (mine - mine.mean(axis=0)) * (total[i : i + 365] - 1e-4)
    )
    one_more = sectors.study(p, Cell(6, 1999, 1999), held, LAG + 1)
    assert np.allclose((one_more.position + one_more.average)[1:], mine[:-1])


def test_a_sector_that_starts_later_waits_and_one_that_stops_is_sold():
    total = market(4)
    total[:300, 0] = np.nan
    total[700:, 1] = np.nan
    held = sectors.rule(total)[0]
    assert (held[:359, 0] == 0).all() and (held[359:, 0] > 0).any() and (held[700:, 1] == 0).all()


def test_markets_side_by_side_do_not_mix():
    a, b = market(5), market(6)
    both = sectors.rule(np.stack([a, b], axis=1))
    for i, x in enumerate((a, b)):
        for one, two in zip(sectors.rule(x), both, strict=True):
            assert np.allclose(one, two[:, i])


def test_displacing_is_rolling_the_positions():
    total = market(7, 1096)
    s = sectors.study(panel(total, "1997-01-01"), Cell(6, 1998))
    moved = sectors.displaced(s)
    assert len(moved) == len(s.dates) - 2 * FAR + 1
    for k in (FAR, 300, len(s.dates) - FAR):
        assert moved[k - FAR] == pytest.approx(
            (np.roll(s.position, k, axis=0) * s.excess).sum() / 2
        )


def test_the_monthly_test_is_that_of_the_project():
    daily = np.random.default_rng(0).normal(0.05, 1, (1500, 2))
    months = np.arange(1500) // 21
    mine = sectors.bootstrap_p(daily, months, 4000)
    theirs = [sectors.bootstrap_test(x, months, "two-sided", 4000)["p"] for x in daily.T]
    assert np.allclose(mine, theirs, atol=0.03)
    error = sectors.month_error(daily, months, 1.0)[0] / 1500
    assert error == pytest.approx(sectors.bootstrap_test(daily[:, 0], months)["ci_high"] / 1.96
                                  - daily[:, 0].mean() / 1.96, rel=0.15)  # fmt: skip


@needs_copy
def test_the_years_kept_apart_stay_closed():
    for k in sectors.FILES:
        p = sectors.load(k)
        assert p.dates[-1] == np.datetime64("1999-12-31") and p.total.shape[1] == k
    assert sectors._read(12, date(2030, 1, 1)).dates[-1] == np.datetime64("2023-12-29")
    for shift in (None, 0, 5, -5, FAR - 1, 10**6):
        with pytest.raises(ValueError):
            sectors.reserved(shift)
    s = sectors.reserved(FAR)
    assert sectors.years_of(s.dates)[[0, -1]].tolist() == [2000, 2023]
    with pytest.raises(ValueError):
        sectors.study(sectors.load(12), sectors.STRATEGY)


def trending(seed: int, sessions: int) -> np.ndarray:
    """A drift that lasts months, up or down, in each sector."""
    rng = np.random.default_rng(seed)
    drift = np.repeat(rng.choice([-1, 1], (sessions // 120 + 1, 6)), 120, axis=0)[:sessions]
    return market(seed, sessions) + 0.0015 * drift


def test_the_validation_passes_without_a_trend_and_the_test_sees_one(monkeypatch):
    monkeypatch.setitem(sectors.CELLS, "12", Cell(12, 1994))
    total = trending(8, 2400)
    p = panel(total, "1993-06-06")
    assert p.dates[-1] == np.datetime64("1999-12-31")
    out = sectors.validate(("12",), 200, reps=500, panels={12: p})["cells"]["12"]
    assert out["rejected"] < 0.10 and abs(out["mean"]) < 6 * out["error"] + 0.005
    s = sectors.study(p, Cell(12, 1994))
    gain = (s.position * s.excess).sum() / s.years
    assert gain > 0 and (np.abs(sectors.displaced(s)) >= gain).mean() < 0.01
    daily = (s.position * s.excess).sum(axis=1, keepdims=True)
    assert sectors.bootstrap_p(daily, sectors.months_of(s.dates), 500)[0] < 0.05


def test_unpredictable_markets_keep_size_and_what_sectors_share():
    p = panel(market(9))
    fake = sectors.unpredictable(p, np.random.default_rng(0), 3)
    away = p.total - p.total.mean(axis=0)
    assert np.allclose(np.abs(fake - p.total.mean(axis=0)), np.abs(away)[:, None])
    side = np.sign((fake - p.total.mean(axis=0)) / away[:, None])
    assert (side == side[:, :, :1]).all() and not (side[:, 0] == side[:, 1]).all()


def test_the_smaller_effect_is_assumed_and_the_criteria_need_a_gain():
    assert sectors.PUBLISHED == pytest.approx(0.0344, abs=1e-4)
    assert sectors.assumed(1.0) == pytest.approx(0.0229, abs=1e-4)
    assert sectors.assumed(0.02) == pytest.approx(0.01)
    assert len(CELLS) == 4 and pytest.approx(12.95e-4) == sectors.ONE_WAY
    dates = np.arange(np.datetime64("2000-01-01"), np.datetime64("2024-01-01"))
    g = np.random.default_rng(0).normal(0, 1e-4, (len(dates), 12))
    cost = np.full(g.shape, 1e-6)
    good, bad = (sectors.criteria(g + d, g + d, cost, (g + d).sum(axis=1), dates)
                 for d in (3e-5, -3e-5))  # fmt: skip
    assert all(good.values()) and not any(v for k, v in bad.items() if k != "drawdown")
