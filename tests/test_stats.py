import numpy as np
import pytest

from src.stats import (
    block_t,
    bootstrap_difference,
    bootstrap_slope,
    bootstrap_t,
    bootstrap_test,
    dsr,
    expected_max,
    fdr,
    max_drawdown,
    psr,
    psr_z,
    sequential,
    sharpe,
    student_p,
    variance_ratio,
)


def clustered(seed: int, effect: float = 0.0, months: int = 70, per_month: int = 10):
    """Events that share a monthly shock, as events clustered in time and across assets do."""
    rng = np.random.default_rng(seed)
    shock = rng.normal(0, 1, months)
    blocks = np.repeat(np.arange(months), per_month)
    return effect + shock[blocks] + rng.normal(0, 1, blocks.size), blocks


def rejection_rate(blocks_of, seeds: int, effect: float = 0.0) -> float:
    rejected = 0
    for s in range(seeds):
        values, blocks = clustered(s, effect)
        rejected += bootstrap_test(values, blocks_of(blocks), reps=500, seed=s)["p"] < 0.05
    return rejected / seeds


def test_block_bootstrap_is_calibrated_on_clustered_data_without_an_effect():
    assert 0.02 <= rejection_rate(lambda b: b, seeds=200) <= 0.09


def test_treating_clustered_events_as_independent_manufactures_discoveries():
    # Measured at about 22% for a nominal 5%; at least double the nominal rate is the claim.
    assert rejection_rate(lambda b: np.arange(b.size), seeds=100) > 0.10


def test_planted_effect_is_recovered():
    covered = detected = 0
    for s in range(50):
        values, blocks = clustered(s, effect=0.5)
        r = bootstrap_test(values, blocks, reps=500, seed=s)
        detected += r["p"] < 0.05
        covered += r["ci_low"] <= 0.5 <= r["ci_high"]
    assert detected >= 45 and covered >= 42


def test_a_seed_fixes_the_result_whatever_the_row_order():
    values, blocks = clustered(0, effect=0.2)
    order = np.random.default_rng(1).permutation(values.size)
    first = [bootstrap_test(values, blocks, seed=3) for _ in range(3)]
    shuffled = bootstrap_test(values[order], blocks[order], seed=3)
    assert all(r == first[0] for r in first[1:])
    assert shuffled["ci_low"] == pytest.approx(first[0]["ci_low"])
    assert shuffled["p"] == first[0]["p"]
    a, a_blocks, b, b_blocks = two_groups(0, 0.1)
    one, other = (bootstrap_difference(x, xb, b, b_blocks, seed=3)
                  for x, xb in ((a, a_blocks), (a[order], a_blocks[order])))  # fmt: skip
    assert one["p"] == other["p"] and one["ci_low"] == pytest.approx(other["ci_low"])


def two_groups(seed: int, gap: float):
    """Two event groups hit by the same monthly shocks, as touches of nearby levels are."""
    rng = np.random.default_rng(seed)
    shock = rng.normal(0, 1, 70)
    blocks = np.repeat(np.arange(70), 10)
    a = gap + shock[blocks] + rng.normal(0, 1, blocks.size)
    return a, blocks, shock[blocks] + rng.normal(0, 1, blocks.size), blocks


def test_difference_bootstrap_is_calibrated_and_recovers_a_planted_gap():
    rejected = sum(bootstrap_difference(*two_groups(s, 0.0), reps=500, seed=s)["p"] < 0.05
                   for s in range(100))  # fmt: skip
    assert 1 <= rejected <= 10
    found = [bootstrap_difference(*two_groups(s, 0.3), reps=500, seed=s) for s in range(50)]
    assert sum(r["p"] < 0.05 for r in found) >= 45
    assert sum(r["ci_low"] <= 0.3 <= r["ci_high"] for r in found) >= 42


def sloped(seed: int, slope: float):
    """y on x, with a slope that wanders from month to month, as a regime-dependent one does."""
    rng = np.random.default_rng(seed)
    blocks = np.repeat(np.arange(70), 10)
    x = rng.normal(0, 1, blocks.size)
    y = (slope + rng.normal(0, 0.3, 70)[blocks]) * x + rng.normal(0, 1, blocks.size)
    return x, y, blocks


def test_slope_bootstrap_is_calibrated_and_recovers_a_planted_slope():
    rejected = sum(
        bootstrap_slope(*sloped(s, 0.0), reps=500, seed=s)["p"] < 0.05 for s in range(200)
    )
    assert 4 <= rejected <= 18
    found = [bootstrap_slope(*sloped(s, 0.3), reps=500, seed=s) for s in range(50)]
    assert sum(r["p"] < 0.05 for r in found) >= 45
    assert sum(r["ci_low"] <= 0.3 <= r["ci_high"] for r in found) >= 42


def test_fdr_benjamini_hochberg():
    assert fdr([0.001, 0.008, 0.039, 0.041, 0.6], q=0.05) == [True, True, False, False, False]
    assert fdr([0.01, 0.02, 0.03, 0.04], q=0.05) == [True, True, True, True]


def test_metrics():
    assert max_drawdown(np.array([0.1, -0.05, -0.1, 0.2, -0.01])) == pytest.approx(0.15)
    daily = np.random.default_rng(0).normal(0.001, 0.01, 1500)
    assert sharpe(daily) == pytest.approx(daily.mean() / daily.std(ddof=1) * 365**0.5)
    assert 0.5 < psr(daily) <= 1
    deflated = [dsr(daily, n, trial_sr_var=0.02**2) for n in (2, 10, 100)]
    assert psr(daily) > deflated[0] > deflated[1] > deflated[2]


def test_variance_ratio_drops_the_last_block_and_detects_persistence():
    x = np.array([1.0, 1.0, -1.0, -1.0, 5.0])
    assert variance_ratio(x, 2) == pytest.approx(8 / (2 * x.var(ddof=1)))
    e = np.random.default_rng(0).normal(0, 1, 28 * 2000)
    assert variance_ratio(e) == pytest.approx(1, abs=0.1)
    assert variance_ratio(e[1:] + e[:-1]) == pytest.approx(2, abs=0.2)


def test_psr_z_matches_its_formula():
    x = np.random.default_rng(1).gamma(2, 1, 500) - 1.9
    sr, u = x.mean() / x.std(ddof=1), (x - x.mean()) / x.std()
    g3, g4 = np.mean(u**3), np.mean(u**4)
    z = sr * 499**0.5 / (1 - g3 * sr + (g4 - 1) / 4 * sr**2) ** 0.5
    assert psr_z(x) == pytest.approx(z)


def test_expected_max_matches_the_registered_deflations():
    assert [round(expected_max(n), 2) for n in (1, 2, 3)] == [0.0, 0.52, 0.85]


def test_student_p_matches_the_tables():
    for t, df, p in ((12.706, 1, 0.05), (2.045, 29, 0.05), (-3.659, 29, 0.001), (1.96, 1e5, 0.05)):
        assert student_p(t, df) == pytest.approx(p, rel=0.01)


def test_block_t_with_blocks_that_move_together():
    rng, k = np.random.default_rng(0), 20
    blocks = np.repeat(np.arange(12), k)
    p, q = [], []
    for _ in range(1000):
        x, y = (np.repeat(rng.normal(size=12), k) + rng.normal(size=12 * k) for _ in range(2))
        p.append(block_t([(x, blocks)]))
        q.append(block_t([(x + 1, blocks), (y, blocks)], (1, -1)))
    assert np.mean(np.array(p) < 0.05) == pytest.approx(0.05, abs=0.02)
    assert np.mean(np.array(q) < 0.05) > 0.4


def uneven(seed: int, effect: float = 0.0):
    """24 months, three of which hold two thirds of the events."""
    rng = np.random.default_rng(seed)
    blocks = np.repeat(np.arange(24), [60] * 3 + [4] * 21)
    return effect + rng.normal(0, 0.5, 24)[blocks] + rng.standard_normal(blocks.size), blocks


def test_bootstrap_t_keeps_its_level_when_few_months_hold_the_events():
    old, new = (
        np.mean([f(*uneven(s), "two-sided", reps=400, seed=s)["p"] < 0.05 for s in range(400)])
        for f in (bootstrap_test, bootstrap_t)
    )
    assert new <= 0.075 and old > new + 0.03


def test_bootstrap_t_recovers_a_planted_effect_and_its_interval_agrees_with_its_p_value():
    found = covered = 0
    for s in range(50):
        r = bootstrap_t(*clustered(s, effect=0.5), "two-sided", reps=400, seed=s)
        found += r["p"] < 0.05
        covered += r["ci_low"] <= 0.5 <= r["ci_high"]
        assert (r["p"] < 0.05) == (r["ci_low"] > 0 or r["ci_high"] < 0)
    assert found >= 45 and covered >= 42


def test_bootstrap_t_with_every_sign_matches_the_exact_test():
    values, blocks = [1.0, 2.0, 0.5, 3.0, 1.5, 0.7, 2.2], list("abcdefg")
    r = bootstrap_t(values, blocks, reps=20_000)
    assert r["p"] == pytest.approx(2 / 2**7, abs=0.003)  # only every sign or none
    assert bootstrap_t(values, blocks, "greater", 20_000)["p"] == pytest.approx(1 / 2**7, abs=0.002)
    assert bootstrap_t(values, blocks, "less", 20_000)["p"] == pytest.approx(1, abs=0.01)
    few = bootstrap_t(values[:5], blocks[:5])
    assert (few["ci_low"], few["ci_high"]) == (-np.inf, np.inf) and few["p"] > 0.05
    assert bootstrap_t([0.0, 0.0, 0.0], [1, 2, 3])["p"] == 1


def test_bootstrap_t_does_not_depend_on_the_order_or_the_scale():
    values, blocks = clustered(0, effect=0.2)
    order = np.random.default_rng(1).permutation(values.size)
    first = bootstrap_t(values, blocks, seed=3)
    assert bootstrap_t(values[order], blocks[order], seed=3) == pytest.approx(first)
    scaled = bootstrap_t(values * 1e-6, blocks, seed=3)
    assert scaled["p"] == first["p"] and scaled["ci_low"] == pytest.approx(first["ci_low"] * 1e-6)


def test_sequential_validation_tells_5_from_7_and_a_half():
    def passes(rate):
        rng = np.random.default_rng(0)
        return [sequential(rng.random(6000) < rate) for _ in range(300)]

    good, bad = passes(0.05), passes(0.075)
    assert np.mean([r["passed"] for r in good]) >= 0.95
    assert np.mean([r["passed"] for r in bad]) <= 0.05
    assert 500 < np.mean([r["maps"] for r in good]) < 1000
    assert not sequential([False] * 100)["passed"]  # too few to decide
    drawn = iter([False] * 6000)
    maps = sequential(drawn)["maps"]
    assert maps < 200 and sum(1 for _ in drawn) == 6000 - maps  # it stops drawing
