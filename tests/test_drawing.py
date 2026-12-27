import numpy as np
import pytest

from src import drawing, sectors
from src.sectors import Panel


def panel(total: np.ndarray, start: str = "1927-01-03") -> Panel:
    dates = np.busday_offset(start, np.arange(len(total)), roll="forward")
    return Panel(dates, [str(i) for i in range(total.shape[1])], total, np.zeros(len(total)))


def market(seed: int, sessions: int = 3900, count: int = 9) -> np.ndarray:
    return sectors.made_up(np.random.default_rng(seed), count, 1, sessions)[:, 0]


def own_future(p: Panel, m):
    return lambda t, j: m.beaten[t, j][:, None]


def test_a_window_is_the_last_closes_from_0_to_1():
    total = market(1, 200, 3)
    price = np.cumprod(1 + total, axis=0)
    x = drawing.windows(total, np.array([59, 150]), np.array([0, 2]))
    for row, t, j in zip(x, (59, 150), (0, 2), strict=True):
        own = price[t - 59 : t + 1, j]
        np.testing.assert_allclose(row, (own - own.min()) / (own.max() - own.min()))
    still = drawing.windows(np.zeros((70, 1)), np.array([65]), np.array([0]))
    assert (still == 0).all()


def test_no_score_depends_on_later_returns():
    total = market(2)
    total[:300, 2], total[2700, 4] = np.nan, np.nan
    p = panel(total)
    m = drawing.market(p)
    score, used = drawing.scores(p, own_future(p, m), m.at)
    assert np.isfinite(score[m.live]).all() and np.isnan(score[~m.live]).all()
    for cut in (m.at[0], m.at[7], m.at[14] + 3):
        other = total.copy()
        other[cut + 1 :] = market(99)[cut + 1 :] * 3
        q = panel(other)
        n = drawing.market(q)
        again, _ = drawing.scores(q, own_future(q, n), n.at)
        same = m.at <= cut
        np.testing.assert_array_equal(again[same], score[same])
        a, b = drawing.books(m, score[..., 0]), drawing.books(n, again[..., 0])
        for name in a:
            np.testing.assert_array_equal(a[name][same], b[name][same])
        assert not np.allclose(again[~same], score[~same], equal_nan=True)


def test_the_last_sessions_of_a_year_are_not_learnt_until_the_next():
    p = panel(market(3))
    m, year = drawing.market(p), sectors.years_of(p.dates)
    first = np.flatnonzero(year == drawing.FIRST)[0]
    score, _ = drawing.scores(p, own_future(p, m), m.at)
    in_first = year[m.at] == drawing.FIRST
    # last session of its horizon: LAG + HORIZON - 1 after the decision
    assert first - drawing.GAP - 1 + drawing.LAG + drawing.HORIZON - 1 < first
    for t, changes in ((first - drawing.GAP, False), (first - drawing.GAP - 1, True)):
        m2 = m._replace(beaten=m.beaten.copy())
        m2.beaten[t] *= -1
        again, _ = drawing.scores(p, own_future(p, m2), m.at)
        assert np.array_equal(again[in_first], score[in_first]) != changes


def test_the_target_is_the_median_of_the_others():
    rng = np.random.default_rng(4)
    for count in (6, 7):
        g = rng.normal(size=(200, count))
        g[rng.random(g.shape) < 0.1] = np.nan
        y = drawing.beats(g)
        for t in range(200):
            for j in range(count):
                others = np.delete(g[t], j)
                if np.isnan(g[t, j]) or (~np.isnan(g[t])).sum() < 3:
                    assert y[t, j] == 0
                else:
                    assert (y[t, j] > 0) == (g[t, j] > np.nanmedian(others))


def test_the_regression_is_the_penalised_one():
    rng = np.random.default_rng(5)
    x = np.column_stack([np.ones(400), rng.normal(2, 3, (400, 4))])
    y = x @ rng.normal(size=(5, 2)) + rng.normal(size=(400, 2))
    beta = drawing.solved(x.T @ x, x.T @ y)
    z = (x[:, 1:] - x[:, 1:].mean(axis=0)) / x[:, 1:].std(axis=0)
    for b, k in zip(beta, drawing.PENALTIES, strict=True):
        own = np.linalg.solve(z.T @ z / 400 + k * np.eye(4), z.T @ (y - y.mean(axis=0)) / 400)
        np.testing.assert_allclose(x @ b, z @ own + y.mean(axis=0))


def test_books_hold_a_third_and_the_rest_ignores_past_gains():
    p = panel(market(6, 3900, 12))
    m = drawing.market(p)
    rng = np.random.default_rng(6)
    score = rng.normal(size=(len(m.at), 12))
    had = np.prod(1 + p.total[m.at[5] - 19 : m.at[5] + 1], axis=0)
    w = drawing.books(m, score)
    best = np.argsort(-score[5])[:4]
    assert np.flatnonzero(w["whole"][5] > 0).tolist() == sorted(best.tolist())
    np.testing.assert_allclose(w["whole"].sum(axis=1), 0, atol=1e-12)
    np.testing.assert_allclose(w["whole"][5].max(), 1 / 4 - 1 / 12)
    moved = score.copy()
    moved[5] += 50 * had
    np.testing.assert_array_equal(drawing.books(m, moved)["rest"][5], w["rest"][5])
    assert not np.array_equal(drawing.books(m, moved)["whole"][5], w["whole"][5])


def test_displacing_is_rolling_the_book():
    rng = np.random.default_rng(7)
    w, g = rng.normal(size=(2, 90, 5))
    null = drawing.displaced(w, g)
    for i in (0, 20, len(null) - 1):
        own = (np.roll(w, i + drawing.FAR, axis=0) * g).sum(axis=1).mean()
        assert null[i] == pytest.approx(own)
    assert len(null) == 90 - 2 * drawing.FAR + 1


def test_no_session_keeps_a_future_near_its_own():
    n = 19612
    known = n - drawing.LAG - drawing.HORIZON + 1
    for seed in range(20):
        s = drawing.shuffled(n, np.random.default_rng(seed))
        far = np.abs(s[:known] - np.arange(known))
        assert np.minimum(far, known - far).min() >= drawing.BLOCK - 2
        assert (s[known:] == np.arange(known, n)).all() and s[:known].max() < known
        assert len(np.unique(s[:known])) > known - 100


def test_it_finds_a_shape_that_does_say_something_in_made_up_prices():
    """The price is made day by day: a sector whose close is low in its window rises later."""

    def made(effect: float) -> dict:
        rng, count = np.random.default_rng(8), 12
        total = rng.normal(0, 0.007, (6000, count))
        price = np.ones((6001, count))
        for t in range(6000):
            if t > 62:
                x = price[t - 61 : t - 1]  # known at the close of two sessions before
                low, high = x.min(axis=0), x.max(axis=0)
                total[t] += effect * (0.5 - (x[-1] - low) / (high - low))
            price[t + 1] = price[t] * (1 + total[t])
        p = panel(total)
        m = drawing.market(p)
        score, _ = drawing.scores(p, own_future(p, m), m.at)
        w = drawing.books(m, score[..., 0])["whole"]
        return drawing.test(w, m.gain[m.at], 2000) | {"gain": (w * m.gain[m.at]).sum(axis=1).mean()}

    found, nothing = made(0.001), made(0.0)
    assert found["p"] < 0.01 and found["gain"] > 20e-4
    assert nothing["p"] > 0.05


def test_the_validation_runs_whole():
    panels = {k: panel(market(k, 4600, k)) for k in drawing.CELLS}
    out = drawing.validate(panels, maps=4, reps=50)
    assert set(out["cells"]) == {"49 whole", "49 rest", "12 whole", "12 rest"}


def test_the_map_sees_a_planted_shape_and_nothing_without_one(monkeypatch):
    monkeypatch.setattr(drawing.charts, "OLD", 1945)  # the made-up sessions end in 1949
    rng, count = np.random.default_rng(8), 12
    noise = rng.normal(0, 0.007, (6000, count))
    total, price = noise.copy(), np.ones((6001, count))
    for t in range(6000):
        if t > 62:
            x = price[t - 61 : t - 1]
            low, high = x.min(axis=0), x.max(axis=0)
            total[t] += 0.001 * (0.5 - (x[-1] - low) / (high - low))
        price[t + 1] = price[t] * (1 + total[t])
    p = panel(total)
    r = drawing.evaluate(p, 1000)
    m = drawing.market(p)
    score, _ = drawing.scores(p, own_future(p, m), m.at)
    w = drawing.books(m, score[..., 0])["whole"]
    # by hand: what the chosen third earned in each period over all of them, a day later too
    by_hand = {
        lag: np.mean([
            (lambda x: x[w[i] > 0].mean() - x.mean())(
                np.prod(1 + total[t + lag : t + lag + 20], axis=0)
            )
            for i, t in enumerate(m.at)
        ])
        for lag in (2, 3)
    }  # fmt: skip
    assert r["effect"] == pytest.approx(by_hand[2]) and r["later_mean"] == pytest.approx(by_hand[3])
    assert r["ci_low"] < r["effect"] < r["ci_high"] and r["p"] < 0.01 and r["later"]
    assert r["without_3_best_years"] < r["effect"] and len(r["one_sector_out"]) == count
    assert r["cost"] == pytest.approx(r["traded"] * sectors.ONE_WAY) and 0 < r["traded"] < 2
    assert drawing.decided({"a": r, "b": dict.fromkeys(r, False) | {"p": 1.0}})["a"]["exists"]
    nothing = drawing.decided({"a": drawing.evaluate(panel(noise), 1000)})["a"]
    assert not nothing["exists"] and not nothing["all"]


def test_every_answer_is_needed_and_the_two_cells_are_corrected():
    good = dict.fromkeys(("stable", "later", "since_1963", "not_momentum", "pays"), True)
    out = drawing.decided({"49": {"p": 0.001} | good, "12": {"p": 0.04} | good | {"pays": False}})
    assert out["49"]["all"] and out["12"]["exists"] and not out["12"]["all"]
    out = drawing.decided({"49": {"p": 0.03} | good, "12": {"p": 0.6} | good})
    assert not out["49"]["exists"] and not out["49"]["all"]


def test_the_map_runs_once_and_only_after_its_validation(monkeypatch):
    def never(*args):
        raise AssertionError("it read the data")

    monkeypatch.setattr(sectors, "load", never)
    passed = {"hypothesis": "H33.random", "results": {"passed": True}}
    for records in ([], [{"hypothesis": "H33.random", "results": {"passed": False}}],
                    [passed, {"hypothesis": "H33", "results": {}}]):  # fmt: skip
        monkeypatch.setattr(drawing.registry, "records", lambda r=records: r)
        with pytest.raises(SystemExit):
            drawing.h33()
