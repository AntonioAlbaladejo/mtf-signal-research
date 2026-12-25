from datetime import date

import numpy as np
import polars as pl
import pytest

from src import level_map as m
from src.levels import DAY
from tests.test_levels import state, whole  # noqa: F401


def test_the_return_starts_at_the_next_open_in_units_known_before_the_bar():
    x = {"close": np.full(8, 100.0), "atr": np.arange(1.0, 9.0)}
    opens = np.array([100, 100, 100, 110, 121, 100, 100, 100.0])
    got = m.forward(x, opens, 1)
    # touch at bar 2: in at the open of bar 3, out at that of bar 4, ATR of bar 1 (2 %)
    assert got[2] == pytest.approx(0.1 / 0.02)
    assert np.isnan(got[0]) and np.isnan(got[-2:]).all() and np.isfinite(got[1:-2]).all()


def test_the_first_close_an_atr_away_decides_between_bounce_and_break():
    x = {"close": np.array([102, 100.5, 99.5, 98.9, 105.0]), "atr": np.ones(5)}
    assert m.first_exit(x, 1, 100.0, 1) == 0  # price came from above and closed below
    assert m.first_exit(x, 1, 100.0, -1) == 1
    assert np.isnan(m.first_exit({"close": np.full(40, 100.0), "atr": np.ones(40)}, 1, 100.0, 1))


@pytest.fixture
def market(whole, monkeypatch):  # noqa: F811
    h1, x, _, found, real = whole
    opens = h1["open"].to_numpy()
    returns = [m.forward(x, opens, h) for h in m.HORIZONS]
    months = h1["time"].dt.truncate("1mo").dt.date()
    monkeypatch.setattr(m, "CRYPTO_COST", {"X": 0.001})
    monkeypatch.setattr(m, "prepare", lambda *_: (x, found, real, returns, months))
    return x, found, returns


def test_random_maps_never_read_what_follows_a_real_touch(market, monkeypatch):
    _, found, returns = market
    kept = m.wanted("X", found)
    assert set(kept["type"]) <= {t for s, t, _ in m.CELLS if s == "crypto"} | {"base"}
    x, _, real, _, months = m.prepare("X")
    for i in (0, kept.height // 2):
        one = kept[i : i + 1]
        monkeypatch.setattr(m, "prepare", lambda *_, one=one: (x, one, real, returns, months))
        before = m.random_map("X", 0)
        assert before["map"].n_unique() == m.DRAWN
        t = one["bar"][0]
        saved = [y.copy() for y in returns]
        for y in returns:
            y[t - DAY + 1 : t + DAY] = 1e9
        assert m.random_map("X", 0).equals(before, null_equal=True)
        for y, old in zip(returns, saved, strict=True):
            y[:] = old


def test_the_real_map_measures_each_touch_against_its_controls(market):
    x, found, returns = market
    rows = m.real_map("X")
    assert 0 < rows.height <= m.wanted("X", found).height
    r = rows.row(0, named=True)
    assert {"d4", "d24", "r4", "r24", "gap", "bounce", "bounce_control", "cost"} <= r.keys()
    for column in returns:
        column += 0.5  # the same drift everywhere cancels against the controls, and not in `r`
    moved = m.real_map("X")
    assert np.allclose(moved["d4"], rows["d4"], equal_nan=True)
    assert np.allclose(moved["r4"], rows["r4"] + 0.5 * rows["side"], equal_nan=True)


def rows(effect: float, cost: float = 0.1) -> pl.DataFrame:
    """Every cell with noise around zero, but for the first one, which gets `effect`."""
    rng = np.random.default_rng(1)
    months = [date(y, k, 1) for y in range(2005, 2011) for k in range(1, 13)]
    out = []
    for group, kind in dict.fromkeys(c[:2] for c in m.CELLS):
        n = 2880
        d = rng.normal(0, 1, n) + (effect if (group, kind) == m.CELLS[0][:2] else 0)
        out.append(pl.DataFrame({
            "sample": group, "type": kind, "symbol": ["A", "B", "C", "D"] * (n // 4),
            "month": pl.Series(months).repeat_by(n // 72).explode(),
            "d4": d, "d24": rng.normal(0, 1, n), "r4": d, "r24": d,
            "gap": 0.0, "bounce": 1.0, "bounce_control": 0.5, "side": 1, "touch": 1,
            "cost": cost,
        }))  # fmt: skip
    return pl.concat(out)


@pytest.mark.parametrize("effect", [0.3, -0.3])
def test_a_planted_reaction_is_found_in_either_direction_and_nothing_else_is(effect):
    out = m.evaluate(rows(effect), dict.fromkeys(m.CELLS, 0.0))
    assert [r["all_three"] for r in out] == [True] + [False] * (len(m.CELLS) - 1)
    assert out[0]["effect"] == pytest.approx(effect, abs=0.06)


def test_an_effect_below_costs_or_explained_by_the_bias_does_not_pass():
    dear = m.evaluate(rows(0.3, cost=0.5), dict.fromkeys(m.CELLS, 0.0))[0]
    assert dear["differs"] and dear["stable"] and not dear["pays"]
    assert not m.evaluate(rows(0.3), dict.fromkeys(m.CELLS, 0.3))[0]["differs"]


def test_an_effect_that_needs_unbalanced_controls_is_not_stable():
    d = rows(0.3)
    half = pl.int_range(pl.len()) % 8 < 4
    d = d.with_columns(gap=pl.when(half).then(0.0).otherwise(1.0),
                       d4=pl.when(half).then(pl.col("d4") - 0.3).otherwise("d4"))  # fmt: skip
    first = m.evaluate(d, dict.fromkeys(m.CELLS, 0.0))[0]
    assert first["differs"] and not first["stable"]


def test_displaced_levels_keep_their_shape_and_leave_their_place():
    x = {"atr": np.array([2.0, 4.0, 9.0])}
    found = [("swing", 1, 1, np.array([100.0, 101.0])), ("day", -1, 0, np.array([50.0]))]
    moved = m.displace(x, found, 3)
    assert [line[:3] for line in moved] == [line[:3] for line in found]
    shift = moved[0][3] - found[0][3]
    assert shift[0] == pytest.approx(shift[1])
    assert m.SHIFT[0] * 2 <= abs(shift[0]) <= m.SHIFT[1] * 2  # the ATR known before it is born


def test_the_comparison_with_displaced_levels_finds_a_planted_difference():
    real, moved = rows(0.5), rows(0.0).with_columns(map=pl.lit(0))
    extra = {c: pl.lit(0.0) for c in ("depth", "depth_control")}
    got = m.compare(real.with_columns(**extra), moved.with_columns(**extra))
    assert got[0]["differs"] and got[0]["excess"] == pytest.approx(0.5, abs=0.1)
    assert not got[-1]["differs"]
