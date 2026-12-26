from datetime import date

import numpy as np
import pytest

from src import factor_map, factors
from tests.test_factors import library  # noqa: F401

DATES = [date(y, m, 1) for y in range(1994, 2024) for m in range(1, 13)]
W, COST = np.arange(1.0, 8.0), np.full(7, 0.0004)


def gains(effect: float, seed: int = 0) -> np.ndarray:
    x = np.random.default_rng(seed).normal(effect, 0.01, (len(DATES), 7))
    for i, s in enumerate(factors.SIGNALS.values()):
        x[[d.year < s.counts_from for d in DATES], i] = np.nan
    return x


def test_the_random_groups_hold_no_effect_and_nothing_sealed(library):  # noqa: F811
    dates, groups = factor_map.panel()
    assert dates == DATES and [len(g) for g in groups] == [5, 5, 5, 5, 7, 5, 5]
    for g, s in zip(groups, factors.SIGNALS.values(), strict=True):
        assert np.abs(np.nanmean(g, axis=1)).max() < 1e-12
        assert np.isnan(g[0]).sum() == 12 * (max(s.counts_from, 1994) - 1994)


def test_a_group_is_kept_for_its_whole_period():
    for kind, periods in (("quarter", 120), ("year", 31)):
        period = factor_map.held(DATES, kind)
        assert period[-1] + 1 == periods
        # each group gains its own number, so the book shows which one was drawn
        groups = [np.tile(np.arange(5.0)[:, None], len(DATES))]
        book = factor_map.random_book(groups, np.ones(1), period, np.random.default_rng(0))
        assert all(len(set(book[period == k])) == 1 for k in range(periods))
        assert set(book) == set(range(5))
    assert factor_map.held(DATES, "year")[5:7].tolist() == [0, 1]  # June and July


def test_the_validation_accepts_noise_and_rejects_a_drift(monkeypatch):
    monkeypatch.setattr(factor_map, "MAPS", 150)
    monkeypatch.setattr(factor_map, "MAP_REPS", 400)
    monkeypatch.setattr(factor_map, "LIMITS", {"quarter": 0.12, "year": 0.12})
    noise = [np.random.default_rng(i).normal(0, 0.01, (5, len(DATES))) for i in range(7)]
    assert factor_map.validate(DATES, noise, W)["passed"]
    assert not factor_map.validate(DATES, [g + 0.001 for g in noise], W)["passed"]


def test_the_map_finds_a_gain_and_not_its_absence(monkeypatch):
    monkeypatch.setattr(factor_map, "REPS", 500)
    x = gains(0.003)
    out = factor_map.evaluate(DATES, x, x, x, W, COST)
    assert out["all"] and out["years"] == 30 and out["cost"] == pytest.approx(0.0004)
    assert out["effect"] == pytest.approx(factors.combine(x, W).mean())
    assert out["described"]["without the 3 best months"]["effect"] < out["effect"]
    assert out["described"]["from 2009"]["n"] == 180
    assert out["described"]["profitability alone"]["n"] == 120
    assert not factor_map.evaluate(DATES, x * 0 + gains(0.0), x, x, W, COST)["all"]
    against = factor_map.evaluate(DATES, -x, -x, -x, W, COST)
    assert against["p"] < factors.LEVEL and not against["answers"]["found"]


def test_the_real_months_start_when_each_signal_counts(library):  # noqa: F811
    dates, x, m = factor_map.matrices()
    assert dates == DATES and x.shape == m.shape == (360, 7)
    assert np.array_equal(np.isnan(x), np.isnan(factors.us()[1]))
    assert not np.allclose(np.nan_to_num(x), np.nan_to_num(factor_map.matrices((5,))[1]))


def test_the_map_runs_once_and_only_after_its_validation(monkeypatch):
    monkeypatch.setattr(factor_map.sys, "argv", ["x", "H27"])
    monkeypatch.setattr(factors, "weights", lambda: dict.fromkeys(factors.SIGNALS, 1.0))
    for records in ([], [{"hypothesis": "H27.random", "results": {"passed": False}}],
                    [{"hypothesis": "H27.random", "results": {"passed": True}},
                     {"hypothesis": "H27", "results": {}}]):  # fmt: skip
        monkeypatch.setattr(factor_map.registry, "records", lambda r=records: r)
        with pytest.raises(SystemExit):
            factor_map.main()
