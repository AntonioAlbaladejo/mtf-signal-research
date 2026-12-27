from datetime import date

import numpy as np
import polars as pl
import pytest

from src import nations
from src.nations import CLEAN, FIRST, FUNDS, NAMES, SEALED, STUDY, Panel

N, MONTHS = len(NAMES), (SEALED - FIRST) * 12


def made_up(seed: int = 0, pull: float = 0.0) -> Panel:
    """Twenty countries whose ratio, and with `pull` also their gain, lasts for years."""
    rng = np.random.default_rng(seed)
    month = np.arange(FIRST * 12, SEALED * 12)
    good = np.repeat(rng.normal(size=(MONTHS // 12, N)), 12, axis=0)
    r = 0.005 + rng.normal(0, 0.04, (MONTHS, 1)) + rng.normal(0, 0.03, (MONTHS, N))
    ratio = np.exp(good)
    ratio[:6] = np.nan
    return Panel(month, r + pull * good, r + pull * good, ratio)


def frame(end: int = 2026) -> pl.DataFrame:
    """A file whose ratio is the year of its row, and whose return says its month."""
    rows = [(c, date(y, m, 1), y * 1e-6 + m * 1e-9, 0.01, float(y))
            for c in NAMES for y in range(FIRST, end) for m in range(1, 13)]  # fmt: skip
    return pl.DataFrame(rows, ["country", "date", "dollar", "local", "ratio"], orient="row")


def table(title: str, rows: list[str]) -> list[str]:
    return ["", f"     {title}", "    -- BE/ME --", "      Mkt   High", *rows]


def test_each_table_is_read_from_its_own_title():
    lines = [
        *table("Value-Weight Dollar Returns      All 4 Data Items Not Reqd", ["200001  1.0 9.0"]),
        *table("Value-Weight Local  Returns      All 4 Data Items Not Reqd", ["200001 -99.99 9.0"]),
        *table("Value-Weight Dollar Returns      All 4 Data Items Required", ["200001  3.0 9.0"]),
        *table("Value-Weight Dollar Returns      All 4 Data Items Not Reqd", ["2000  4.0 9.0"]),
        *table("Average of Annual Value-Weight Averages", ["2000  31 82.9 7.0"]),
    ]
    assert nations._rows(lines, "Value-Weight Dollar", 6, 1) == {200001: 0.01}
    assert np.isnan(nations._rows(lines, "Value-Weight Local", 6, 1)[200001])
    assert nations._rows(lines, "Average of Annual", 4, 2) == {2000: pytest.approx(0.829)}


def test_nothing_from_2021_on_is_returned():
    p = nations.panel(frame())
    assert p.month[-1] == 2020 * 12 + 11 and len(p.dollar) == MONTHS
    assert np.nanmax(p.ratio) == 2020
    changed = frame().with_columns(
        pl.when(pl.col("date") >= date(SEALED, 1, 1)).then(9.0).otherwise(pl.col(c)).alias(c)
        for c in ("dollar", "local", "ratio")
    )
    for a, b in zip(p, nations.panel(changed), strict=True):
        assert np.array_equal(a, b, equal_nan=True)


def test_a_ratio_serves_from_july_of_its_row_to_the_next_june():
    p = nations.panel(frame())
    at = {(y, m): p.ratio[(y - FIRST) * 12 + m - 1, 0] for y in (1975, 2012) for m in (6, 7, 12)}
    assert np.isnan(at[1975, 6]) and at[1975, 7] == 1975
    assert (at[2012, 6], at[2012, 7], at[2012, 12]) == (2011, 2012, 2012)


def test_no_position_sees_the_month_before_nor_the_future():
    p = made_up()
    rng = np.random.default_rng(1)
    for t in (20, 300, 440, MONTHS - 1):
        dollar, ratio = p.dollar.copy(), p.ratio.copy()
        dollar[t - 1 :] = rng.normal(0, 0.2, dollar[t - 1 :].shape)
        ratio[t + 1 :] = rng.random(ratio[t + 1 :].shape)
        (a, e), (b, f) = nations.books(p), nations.books(p._replace(dollar=dollar, ratio=ratio))
        for k in a:
            assert np.array_equal(a[k][: t + 1], b[k][: t + 1])
        assert np.array_equal(e, f)


def test_the_signals_and_the_thirds_are_those_of_the_rules():
    p = made_up()
    t = 200
    grown = np.prod(1 + p.dollar[t - 12 : t - 1], axis=0)
    w, equal = nations.books(p)
    assert set(np.flatnonzero(w["gain"][t])) == set(np.argsort(-grown)[:7])
    assert set(np.flatnonzero(w["value"][t])) == set(np.argsort(-p.ratio[t])[:7])
    assert np.allclose(equal[t], 1 / N) and not equal[:12].any()
    for x in w.values():
        assert np.allclose(x[12:].sum(axis=1), 1)
    # a country without a ratio is in neither third nor in the reference
    p.ratio[:, 0] = np.nan
    w, equal = nations.books(p)
    assert not w["half"][:, 0].any() and not equal[:, 0].any()


def test_exchanging_countries_is_the_gain_of_the_moved_table():
    p = made_up()
    i = nations.span(p)
    w, equal = nations.books(p)
    order = np.random.default_rng(3).permuted(np.tile(np.arange(N), (5, 1)), axis=1)
    out = nations.exchanged(w["half"][i], equal[i], p.dollar[i], 5, 3)
    for k in range(5):
        moved = nations.over(w["half"][i], equal[i], p.dollar[i][:, order[k]])
        assert out[k] == pytest.approx(moved.mean())


def test_the_months_of_each_period():
    p = made_up()
    assert len(nations.span(p)) == 113 and len(nations.span(p, STUDY)) == 33 * 12 + 7
    assert p.month[nations.span(p)[0]] == 2011 * 12 + 7 and CLEAN[1] == (2020, 12)


def test_costs_count_what_is_bought_and_sold():
    w = np.zeros((3, N))
    a, b = NAMES.index("Germany"), NAMES.index("Spain")
    w[:2, a], w[2, b] = 1, 1  # held two months, then sold for the other
    c = nations.costs(w, np.full((3, N), 1 / N), np.full((3, N), 0.1))
    side = [FUNDS[k][0] / 2 + nations.COMMISSION for k in ("Germany", "Spain")]
    assert c["traded"] == pytest.approx(12) and c["trading"] == pytest.approx(sum(side) * 6)
    fees = np.array([f for _, f in FUNDS.values()])
    assert c["fee"] == pytest.approx((2 * fees[a] + fees[b]) / 3 - fees.mean())
    # going back to equal weights after one of two rises is trading too
    w = np.zeros((2, N))
    w[:, [a, b]] = 0.5
    r = np.zeros((2, N))
    r[0, a] = 0.1
    assert nations.traded(w, r).sum() == pytest.approx(2 * (0.55 / 1.05 - 0.5))


def test_random_books_replace_what_they_are_asked_to():
    p = made_up()
    i = nations.span(p)
    live = np.ones((len(i), N), dtype=bool)
    keeps = nations.calibrate((0.2, 0.04), p.month[i], live)
    rng = np.random.default_rng(9)
    made = [nations.random_book(rng, keeps, p.month[i], live) for _ in range(100)]
    share = np.mean([[nations.replaced(x) for x in m] for m in made], axis=0)
    assert share == pytest.approx([0.2, 0.04], abs=0.01)


def test_the_map_tells_a_signal_from_nothing():
    good = nations.evaluate(made_up(1, 0.01), 1000)
    assert good["all"] and good["p"] < 0.01 and good["good_copy"] and len(good["years"]) == 10
    none = nations.evaluate(made_up(1), 1000)
    assert none["p"] > 0.05 and not none["all"]
    assert not nations.evaluate(made_up(1, -0.01), 1000)["answers"]["exists"]


def test_the_validation_accepts_books_that_know_nothing():
    out = nations.validate(made_up(4), 150, 300)
    assert out["rejected"] < 0.12 and abs(out["mean"]) < 0.005


def test_the_map_runs_once_and_only_after_its_validation(monkeypatch):
    monkeypatch.setattr(nations.sys, "argv", ["x", "H31"])
    monkeypatch.setattr(nations, "load", made_up)
    for records in ([], [{"hypothesis": "H31.random", "results": {"passed": False}}],
                    [{"hypothesis": "H31.random", "results": {"passed": True}},
                     {"hypothesis": "H31", "results": {}}]):  # fmt: skip
        monkeypatch.setattr(nations.registry, "records", lambda r=records: r)
        with pytest.raises(SystemExit):
            nations.h31()
