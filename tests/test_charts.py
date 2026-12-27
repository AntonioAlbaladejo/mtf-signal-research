import numpy as np
import pytest

from src import charts, sectors
from src.charts import ALIKE, FAR, LAG
from src.sectors import Panel
from src.stats import bootstrap_test


def market(seed: int = 0, sessions: int = 1500, count: int = 9) -> np.ndarray:
    return sectors.made_up(np.random.default_rng(seed), count, 1, sessions)[:, 0]


def panel(total: np.ndarray, start: str = "1957-01-01") -> Panel:
    dates = np.busday_offset(start, np.arange(len(total)), roll="forward")
    return Panel(dates, [str(i) for i in range(total.shape[1])], total, np.zeros(len(total)))


def test_nothing_known_at_a_close_depends_on_later_ones():
    total = market(1)
    total[:300, 2], total[700, 4] = np.nan, np.nan
    full, gained, book = charts.signals(total), charts.past(total), charts.near(panel(total))
    assert all((s.side != 0).any() for s in full.values())
    for cut in (420, 777, 1203):
        other = total.copy()
        other[cut + 1 :] = market(99)[cut + 1 :] * 3
        np.testing.assert_array_equal(charts.past(other)[: cut + 1], gained[: cut + 1])
        for cell, s in charts.signals(other).items():
            np.testing.assert_array_equal(s.side[: cut + 1], full[cell].side[: cut + 1])
            for way in (1, -1):
                np.testing.assert_array_equal(
                    s.recent[way][: cut + 1], full[cell].recent[way][: cut + 1]
                )
        p = panel(total)
        known = book.held <= p.dates[cut].astype("datetime64[M]")  # decided the month before
        again = charts.near(panel(other))
        for name in ("weight", "equal", "rest"):
            np.testing.assert_array_equal(getattr(again, name)[known], getattr(book, name)[known])


def test_levels_and_average_are_those_of_the_rules():
    total = market(2, 900, 4)
    price, found = np.cumprod(1 + total, axis=0), charts.signals(total)

    def met(cell, t, j):
        x = price[:, j]
        kind, n = cell.split()
        if kind == "average":
            now, old = (x[i] - x[i - 199 : i + 1].mean() for i in (t, t - 1))
            return now > 0 >= old if n == "up" else now < 0 <= old
        before = x[t - int(n) : t]
        return x[t] > before.max() if kind == "high" else x[t] < before.min()

    for cell in charts.SIGNALS[:6]:
        gap, side = charts.GAPS.get(cell, 20), -1 if cell[:3] == "low" or "down" in cell else 1
        for j in range(4):
            # a condition is only looked at once there are 252 sessions
            all_met = [t >= 252 and met(cell, t, j) for t in range(900)]
            first = [m and not any(all_met[max(t - gap, 0) : t]) for t, m in enumerate(all_met)]
            np.testing.assert_array_equal(
                found[cell].side[:, j] * (np.arange(900) >= 252), side * np.array(first)
            )


def test_a_double_bottom_is_drawn_on_closes_and_its_mirror_is_a_top():
    turns = [(0, 104), (18, 90), (30, 100), (60, 80), (75, 90), (90, 80), (115, 100)]
    price = np.interp(np.arange(116), *zip(*turns, strict=True))
    line = int(np.flatnonzero((price > 90) & (np.arange(116) > 90))[0])
    assert np.flatnonzero(charts.drawn(price)["double", 1]).tolist() == [line]
    assert np.flatnonzero(charts.drawn(200 - price)["double", -1]).tolist() == [line]


def test_a_signal_earns_from_two_sessions_later_and_over_the_others():
    total = np.zeros((40, 3))
    total[12, 0], total[11, 0], total[17, 0] = 0.10, 0.5, 0.5
    total[13, 1] = 0.02
    g = charts.ahead(total, 5)
    assert g[10, 0] == pytest.approx(0.10)  # sessions 12 to 16
    assert LAG == 2
    assert charts.relative(g)[10, 0] == pytest.approx(0.10 - 0.01)
    total[14, 2] = np.nan
    r = charts.relative(charts.ahead(total, 5))
    assert np.isnan(r[10, 2]) and r[10, 0] == pytest.approx(0.08)
    assert np.isnan(g[34:]).all() and not np.isnan(g[33]).any()


def test_displacing_is_rolling_the_signals():
    rng = np.random.default_rng(3)
    side = rng.choice([-1.0, 0, 0, 1], (700, 5))
    gain = np.where(rng.random((700, 5)) < 0.1, np.nan, rng.normal(size=(700, 5)))
    null = charts.displaced(side, gain)
    assert len(null) == 700 - 2 * FAR + 1
    for k in (0, 57, len(null) - 1):
        moved = np.roll(side, k + FAR, axis=0)
        use = (moved != 0) & ~np.isnan(gain)
        assert null[k] == pytest.approx((moved * gain)[use].mean())


def test_the_bootstrap_and_its_error_are_those_of_the_project():
    rng = np.random.default_rng(4)
    block = np.sort(rng.integers(0, 60, 500))
    g = rng.normal(0.08, 1, 500) + rng.normal(0, 0.5, 60)[block]
    t = bootstrap_test(g, block, "two-sided", 10_000)
    assert charts.boot_p(g, block, 60, 10_000) == pytest.approx(t["p"], abs=0.02)
    width = (t["ci_high"] - t["ci_low"]) / 3.92
    assert charts.block_error(g, block, (1,)) == pytest.approx(width, rel=0.06)
    assert charts.block_error(g + 5, block) == pytest.approx(charts.block_error(g, block))


def test_the_cases_compared_are_the_most_alike_without_the_signal():
    p = panel(market(5, 1100))
    s, gained = charts.signals(p.total)["high 60"], charts.past(p.total)
    c = charts.cases(p, s, 20, gained)
    g, year = charts.relative(charts.ahead(p.total, 20)), sectors.years_of(p.dates)
    for e in range(0, len(c.t), 25):
        t, j = c.t[e], c.j[e]
        pool = [(a, b) for a in np.flatnonzero(year == year[t]) for b in range(9)
                if not (s.recent[1][a, b] or np.isnan(g[a, b] + gained[a, b].sum()))]  # fmt: skip
        spread = np.std([gained[a, b] for a, b in pool], axis=0)
        others = [(((gained[a, b] - gained[t, j]) / spread) ** 2).sum() if b != j else np.inf
                  for a, b in pool]  # fmt: skip
        best = np.argsort(others)[:ALIKE]
        assert c.twin[e] == pytest.approx(g[t, j] - np.mean([g[pool[i]] for i in best]))


def test_near_holds_the_mean_of_six_thirds_from_the_second_session_of_the_month():
    p = panel(market(6, 1200))
    b, price = charts.near(p), np.cumprod(1 + p.total, axis=0)
    month = p.dates.astype("datetime64[M]")
    m = 20
    ends = [np.flatnonzero(month < b.held[m] - np.timedelta64(i, "M"))[-1] for i in range(6)]
    hand = np.zeros(9)
    for e in ends:
        ratio = price[e] / price[e - 251 : e + 1].max(axis=0)
        hand[np.argsort(-ratio, kind="stable")[:3]] += 1 / 18
    np.testing.assert_allclose(b.weight[m], hand)
    np.testing.assert_allclose(b.weight.sum(axis=1), 1)
    np.testing.assert_allclose(b.equal[m], 1 / 9)
    after = np.flatnonzero(month == b.held[m])[-1]
    gain = np.prod(1 + p.total[ends[0] + 2 : after + 2], axis=0) - 1
    np.testing.assert_allclose(b.returns[m], gain)
    assert (np.diff(b.held).astype(int) == 1).all()


def test_the_unexplained_part_has_nothing_of_past_gains():
    rng = np.random.default_rng(7)
    gained, live = rng.normal(size=(4, 12, 3)), np.ones((4, 12), bool)
    live[1, :3] = False
    extra = rng.normal(size=(4, 12))
    left = charts.unexplained(gained.sum(axis=2) + extra, gained, live)
    assert np.isnan(left[1, :3]).all()
    for m in range(4):
        np.testing.assert_allclose(gained[m, live[m]].T @ left[m, live[m]], 0, atol=1e-10)


def test_the_answers_tell_an_effect_from_a_fading_one():
    rng, n = np.random.default_rng(8), 4000
    year = np.sort(rng.integers(1928, 2000, n))
    month, j, null = (year - 1928) * 12, rng.integers(0, 40, n), rng.normal(0, 1e-4, 900)
    g = 0.006 + rng.normal(0, 0.01, n)
    keys = ("exists", "years", "sectors", "later", "since_1963", "pays")
    r = charts.answers(g, g, null, year, month, 864, j, 2000)
    assert all(r[k] for k in keys)
    r = charts.answers(-g, -g, null, year, month, 864, j, 2000)  # the chart is wrong
    assert all(r[k] for k in keys)
    fading = np.where(year < 1963, g, g - 0.006)
    r = charts.answers(fading, fading * 0.3, null, year, month, 864, j, 2000)
    assert r["exists"] and not r["since_1963"] and not r["later"]


def test_an_effect_of_every_sector_is_not_one_of_the_signal():
    rng = np.random.default_rng(9)
    null = rng.normal(0.004, 1e-4, 900)
    g, month = rng.normal(0.004, 0.01, 4000), np.arange(4000) // 10
    t = charts.test(g, null, month, 400, 2000)
    assert t["p_bootstrap"] < 0.01 < t["p_displaced"]


def test_markets_without_direction_never_lose_everything():
    total = market(11, 600, 5)
    total[300, 2], total[:50, 1] = 1.7, np.nan
    fake = charts.sideless(panel(total), np.random.default_rng(0))
    assert np.nanmin(fake) > -1
    np.testing.assert_array_equal(np.isnan(fake), np.isnan(total))
    x, y = (np.log1p(v) - np.nanmean(np.log1p(total), axis=0) for v in (total, fake))
    same = np.isclose(x[:, 0], y[:, 0])
    np.testing.assert_allclose(x[same], y[same])
    np.testing.assert_allclose(x[~same], -y[~same])
    assert 0.4 < same.mean() < 0.6


@pytest.mark.parametrize("name", ["near", "high 60"])
def test_the_validation_runs_on_markets_without_direction(name, monkeypatch):
    monkeypatch.setattr(charts, "NEAR", ((1959, 1), (1961, 12)))
    p = panel(market(10, 1400))
    cell = (name, 0 if name == "near" else 20)
    rows = np.array([charts.one_map(p, [cell], 300, i)[0] for i in range(25)])
    assert (rows[:, 0] >= rows[:, 1]).all()
    assert (rows[:, 0] < 0.05).mean() <= 0.2
    assert len(set(rows[:, 2])) == 25


def test_the_map_sees_a_planted_effect_and_nothing_without_one(monkeypatch):
    monkeypatch.setattr(charts, "ODD", ("0", "1"))
    total = market(12, 4000, 12)
    planted, s = total.copy(), charts.signals(total)["average up"]
    for t, j in zip(*np.nonzero(s.side), strict=True):
        planted[t + LAG : t + LAG + 5, j] += 0.004
    cell = [("average up", 5)]
    twelve = panel(planted[:, :5])
    r = charts.evaluate(panel(planted), twelve, cell, 500)["average up 5"]
    c = charts.cases(panel(planted), charts.signals(planted)["average up"], 5)
    assert r["effect"] == pytest.approx(c.gain.mean()) and r["cases"] == len(c.t)
    assert r["exists"] and r["pays"] and r["not_momentum"] and r["effect"] > 2 * charts.COST
    assert r["without_3_best_years"] < r["effect"]
    # a sector out: signals of the rest, over the mean of the rest
    one = charts.without(panel(planted), [3])
    again = charts.cases(one, charts.signals(one.total)["average up"], 5)
    assert r["one_sector_out"]["3"] == pytest.approx(again.gain.mean())
    nothing = charts.evaluate(panel(total), panel(total[:, :5]), cell, 500)["average up 5"]
    assert not nothing["all"]


def test_the_map_runs_once_and_only_after_its_validation(monkeypatch):
    monkeypatch.setattr(charts.sys, "argv", ["x", "H32"])
    passed = {"hypothesis": "H32.random", "results": {"passed": True}}
    for records in ([], [{"hypothesis": "H32.random", "results": {"passed": False}}],
                    [passed, {"hypothesis": "H32", "results": {}}]):  # fmt: skip
        monkeypatch.setattr(charts.registry, "records", lambda r=records: r)
        with pytest.raises(SystemExit):
            charts.h32()
    monkeypatch.setattr(charts.sys, "argv", ["x", "random"])
    monkeypatch.setattr(charts.registry, "records", lambda: [passed])
    with pytest.raises(SystemExit):
        charts.h32()


def test_the_years_kept_only_come_with_displaced_positions(monkeypatch):
    p = panel(market(13, 1500, 12), "1999-01-01")
    monkeypatch.setattr(sectors, "_read", lambda n, end: p)
    n = int((sectors.years_of(p.dates) >= 2000).sum())
    for shift in (0, FAR - 1, n - FAR + 1, n):
        with pytest.raises(ValueError):
            charts.kept(shift)
    q, gain, held, legs = charts.kept(FAR)
    assert len(q.dates) == len(gain) == len(held) == n and (held <= 0).all()
    t = np.flatnonzero(charts.signals(p.total)["low 60"].side[:, 0])
    t = t[(t + LAG >= len(p.dates) - n) & (t + LAG + 20 <= len(p.dates))]
    at = (t + LAG - (len(p.dates) - n) + FAR) % n
    assert (held[at, 0] == -1 / 12).all() and (legs[at, 0] > 0).all()
