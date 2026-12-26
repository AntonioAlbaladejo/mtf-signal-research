import numpy as np
import pytest

from src import seasons
from src.seasons import CLEAN, FIRST, PICK, SEALED, Cell

NAMES = [f"{k} {i + 1}" for k in seasons.FILES for i in range(17 if k == "industry" else 10)]
YEARS = SEALED - FIRST


def made_up(seed: int = 0) -> np.ndarray:
    return np.random.default_rng(seed).normal(0.01, 0.03, (YEARS, 12, len(NAMES)))


def repeating(x: np.ndarray, size: float) -> np.ndarray:
    """In each calendar month, six portfolios of its own gain `size` more."""
    x = x.copy()
    for m in range(12):
        x[:, m, 4 * m : 4 * m + PICK] += size
    return x


def gain(x: np.ndarray, cell: Cell = seasons.CELLS["all"]) -> float:
    return seasons.seasonal(seasons.relative(NAMES, x, cell)[1], CLEAN, cell.january).mean()


def test_the_tables_hold_the_portfolios_of_the_rules():
    if not (seasons.ROOT / seasons.FROZEN[0]).exists():
        pytest.skip("the copy is not on this machine")
    names, x = seasons.load()
    assert names == NAMES and x.shape == (YEARS, 12, 57)
    assert not np.isnan(x[2:]).any() and np.isnan(x[0, :6]).all()
    # each size, value and yield tenth differs from the next: no third or fifth was read instead
    assert (np.abs(np.diff(x[2:], axis=2)).max(axis=(0, 1)) > 0).all()
    assert len(seasons.relative(names, x, seasons.CELLS["tradable"])[0]) == 44


def test_the_signals_are_the_means_of_the_rules():
    rel = seasons.relative(NAMES, made_up(), Cell())[1]
    same, other = seasons.signal(rel, CLEAN), seasons.other_signal(rel, CLEAN)
    flat = rel.reshape(-1, 57)
    for year in (1938, 1945, 1962, 2012, 2023):
        for month in (0, 5, 11):
            t = (year - FIRST) * 12 + month
            lags = [k for k in range(12, 241) if t - k >= 0]
            i = np.flatnonzero(CLEAN == year)[0]
            mine = [t - k for k in lags if k % 12 == 0]
            rest = [t - k for k in lags if k % 12]
            assert same[i, month] == pytest.approx(flat[mine].mean(axis=0))
            assert other[i, month] == pytest.approx(flat[rest].mean(axis=0))


def test_no_signal_sees_the_last_eleven_months_nor_the_future():
    x = made_up()
    rel = seasons.relative(NAMES, x, Cell())[1]
    for year, month in ((1938, 0), (1950, 7), (2012, 3), (2023, 11)):
        cut = (year - FIRST) * 12 + month - 11
        later = x.reshape(-1, 57).copy()
        later[cut:] = 9 * np.random.default_rng(year).normal(size=later[cut:].shape)
        changed = seasons.relative(NAMES, later.reshape(x.shape), Cell())[1]
        for f in (seasons.signal, seasons.other_signal):
            a, b = f(rel, np.array([year])), f(changed, np.array([year]))
            assert np.allclose(a[0, month], b[0, month])


def test_only_what_belongs_to_the_month_counts():
    assert gain(repeating(made_up(), 0.02)) > 0.012  # some picks are wrong
    always = made_up()
    always[:, :, :PICK] += 0.02  # good in every month: plain gain, no seasonal gain
    rel = seasons.relative(NAMES, always, Cell())[1]
    plain, season = seasons.gains(rel, CLEAN, seasons.book(seasons.signal(rel, CLEAN)))
    assert plain.mean() > 0.01 and abs(season.mean()) < 0.003
    january = made_up()
    january[:, 0, :PICK] += 0.2
    assert gain(january) > 0.01
    # nor does it reach the cell without January, not even through its control
    a, b = (gain(v, seasons.CELLS["no_january"]) for v in (january, made_up()))
    assert abs(a) < 0.003 and abs(b) < 0.003


def test_shuffling_keeps_the_year_and_breaks_the_calendar():
    rel = seasons.relative(NAMES, repeating(made_up(), 0.02), Cell())[1]
    rng = np.random.default_rng(0)
    out = seasons.shuffled(rel, rng)
    assert np.allclose(out.sum(axis=1), rel.sum(axis=1)) and not np.allclose(out, rel)
    assert np.allclose(np.sort(out[5], axis=0), np.sort(rel[5], axis=0))
    assert np.array_equal(seasons.shuffled(rel, rng, january=False)[:, 0], rel[:, 0])
    null = seasons.null(rel, True, 60, 0).mean(axis=1)
    assert abs(null.mean()) < 0.001 and seasons.extreme(0.015, null) == pytest.approx(1 / 61)


def test_a_new_portfolio_pays_by_its_size_and_momentum_also_inside():
    names = ["size 1", "size 9", *(f"industry {i}" for i in range(1, 8)), "momentum 1"]
    top = np.tile(np.arange(2, 8), (2, 12, 1))
    top[0, 5] = [0, 1, 2, 3, 4, 9]
    fee, trip = seasons.factors.FEE, seasons.factors.ROUND_TRIP
    share, cost = seasons.costs(names, top, np.array([1938, 1939]))
    # one month brings three portfolios in, and the next one takes the old ones back
    assert share == pytest.approx(2 * 0.5 / 23)
    entries = 270e-4 + trip + trip + seasons.INSIDE + 3 * trip
    assert cost == pytest.approx(fee + entries / 6 / 23)
    # 1962 and 2012 are not consecutive
    assert seasons.costs(names, top, np.array([1962, 2012]))[0] == pytest.approx(1 / 22)


def test_the_smallest_figure_is_assumed():
    assert seasons.assumed(seasons.CELLS["all"], 1.0, 1.0) == pytest.approx(130e-4 / 3)
    assert seasons.assumed(seasons.CELLS["all"], 0.003, 1.0) == pytest.approx(0.002)
    assert seasons.assumed(seasons.CELLS["tradable"], 1.0, 0.002) == pytest.approx(0.004)


def test_the_validation_accepts_noise_and_rejects_a_drift():
    rng = np.random.default_rng(0)
    reference = {"all": rng.normal(0, 0.01, (2000, 37))}
    noise = rng.normal(0, 0.01, (1000, 37))
    assert seasons.validate({"all": noise}, reference)["cells"]["all"]["rejected"] < 0.07
    assert not seasons.validate({"all": noise + 0.002}, reference)["passed"]


def test_the_map_tells_a_season_from_nothing(monkeypatch):
    monkeypatch.setattr(seasons, "REPS", 500)
    for size, found in ((0.02, True), (0.0, False)):
        x = repeating(made_up(3), size)
        for c in ("all", "no_january"):
            v = seasons.CELLS[c]
            null = seasons.null(seasons.relative(NAMES, x, v)[1], v.january, 200, 0)
            out = seasons.evaluate(NAMES, x, c, null)
            assert (out["p"] < 0.01) is found and all(out["answers"].values()) is found
            assert out["effect"] == pytest.approx(gain(x, v)) and out["years"] == 37


def test_the_map_runs_once_and_only_after_its_validation(monkeypatch):
    monkeypatch.setattr(seasons.sys, "argv", ["x", "H28"])
    monkeypatch.setattr(seasons, "load", lambda: (NAMES, made_up()))
    monkeypatch.setattr(seasons, "REGISTERED", ("all",))
    for records in ([], [{"hypothesis": "H28.random", "results": {"passed": False}}],
                    [{"hypothesis": "H28.random", "results": {"passed": True}},
                     {"hypothesis": "H28", "results": {}}]):  # fmt: skip
        monkeypatch.setattr(seasons.registry, "records", lambda r=records: r)
        with pytest.raises(SystemExit):
            seasons.main()
