from datetime import date, timedelta

import numpy as np
import polars as pl
import pytest

from src import auctions, bonds, indices, registry
from src.auctions import BACK, SIDE, YEARS


def weekdays(start=date(1986, 12, 1), end=date(2021, 1, 1)) -> list[date]:
    days = [start + timedelta(k) for k in range((end - start).days)]
    return [d for d in days if d.weekday() < 5]


@pytest.fixture(scope="module")
def made():
    """Invented yields, the 30-year one from September 1999, and one auction a month of each."""
    days = weekdays()
    rng = np.random.default_rng(0)
    y = 0.03 + np.cumsum(rng.normal(0, 2e-5, (len(days), 4)), axis=0)
    d = pl.DataFrame({"date": days} | {str(k): y[:, j] for j, k in enumerate(YEARS)})
    d = d.with_columns(pl.when(pl.col("date") >= date(1999, 9, 1)).then("30").alias("30"))
    p = auctions.panel(d, YEARS, 2)
    months = np.unique(p.dates[p.dates >= np.datetime64("1989-04-01")].astype("datetime64[M]"))
    starts = np.searchsorted(p.dates, months)
    held = [(p.dates[s + 4 * j + rng.integers(0, 6)].astype(date), k)
            for s in starts for j, k in enumerate(YEARS)]  # fmt: skip
    a = pl.DataFrame(held, {"date": pl.Date, "years": pl.Int64}, orient="row")
    m, i, ok = auctions.held(p, a)
    return p, m[ok], i[ok], auctions.outside(p, m, i)


def test_nothing_from_2021_is_served(monkeypatch):
    days = weekdays(end=date(2026, 12, 1))
    head = "Date," + ",".join(f"{y}Y" for y in YEARS)
    raw = "\n".join([head, *(f"{d.year}/{d.month}/{d.day},1,1.5,2,2.5" for d in days)]).encode()
    lists = pl.DataFrame({"date": days, "years": [10] * len(days)})
    monkeypatch.setattr(indices, "verified", lambda *_: {"mof": raw, "japan": b"", "germany": b""})
    monkeypatch.setattr(auctions, "parse", lambda *_: lists)
    p, a = auctions.load()
    assert p.dates[-1] == np.datetime64("2020-12-31")
    assert (a["date"].min(), a["date"].max()) == (date(1989, 4, 3), date(2020, 12, 31))
    germany = pl.DataFrame({"date": days, "yield": [0.01] * len(days)})
    monkeypatch.setattr(bonds, "load", lambda: {"DE": germany})
    p, a = auctions.load("germany")
    assert p.dates[-1] == np.datetime64("2020-12-31") and a["date"].max() == date(2020, 12, 31)


def test_a_bond_loses_its_duration_when_its_yield_rises():
    d = pl.DataFrame({"date": weekdays()[:3], "10": [0.02, 0.0201, 0.0201]})
    p = auctions.panel(d, (10,), 2)
    assert p.r[0, 1] == pytest.approx(-9.02e-4, abs=2e-6)  # duration of 9.02 years at 2 %
    assert p.r[0, 2] == pytest.approx(0) and p.cost[0, 0] == pytest.approx(auctions.COST)
    with pytest.raises(ValueError):
        auctions.panel(d.with_columns(pl.Series("10", [0.02, None, 0.02])), (10,), 2)


def test_costs_follow_the_duration(made):
    p, *_ = made
    five, ten, twenty, _ = p.cost[:, 100]
    assert ten == pytest.approx(1.5e-4)
    assert 0.4 * ten < five < 0.6 * ten and 1.6 * ten < twenty < 2 * ten


def test_the_day_of_the_auction_counts_as_before():
    r = np.random.default_rng(0).normal(0, 1, (1, 200))
    k = 100
    before, after, vol = auctions.sides(r)
    assert before[0, k] == pytest.approx(r[0, 96:101].sum())
    assert after[0, k] == pytest.approx(r[0, 101:106].sum())
    assert vol[0, k] == pytest.approx(r[0, 96 - BACK : 96].std())
    assert auctions.gains(r)[0, k] == pytest.approx(
        (r[0, 101:106].sum() - r[0, 96:101].sum()) / (r[0, 33:96].std() * 10**0.5)
    )
    before, after, vol = auctions.sides(r, shift=1)
    assert before[0, k] == pytest.approx(r[0, 95:100].sum())
    assert after[0, k] == pytest.approx(r[0, 100:105].sum())
    assert vol[0, k] == pytest.approx(r[0, 95 - BACK : 95].std())


def test_only_the_window_and_the_volatility_before_it_count():
    r = np.random.default_rng(1).normal(0, 1, (1, 300))
    k = 150
    used = slice(k - SIDE - BACK + 1, k + SIDE + 1)
    changed = np.full_like(r, 7.0)
    changed[:, used] = r[:, used]
    assert auctions.gains(changed)[0, k] == pytest.approx(auctions.gains(r)[0, k])
    # the scale is known before the first of the ten sessions
    later = r.copy()
    later[:, k - SIDE + 1 :] *= 5
    assert auctions.sides(later)[2][0, k] == pytest.approx(auctions.sides(r)[2][0, k])
    assert auctions.gains(r[:, : k + SIDE + 1])[0, k] == pytest.approx(auctions.gains(r)[0, k])


def test_auctions_without_a_yield_or_a_history_are_left_out(made):
    p, *_ = made
    a = pl.DataFrame({"date": [date(1999, 9, 3), date(2000, 2, 3), date(2000, 2, 5)],
                      "years": [30, 30, 30]})  # fmt: skip
    m, i, ok = auctions.held(p, a)  # the last one is a Saturday
    assert len(i) == 2 and ok.tolist() == [False, True]
    assert (p.dates[i] == a["date"].to_numpy()[:2]).all()


def test_random_dates_keep_the_year_and_the_time_of_the_month(made):
    p, m, i, _ = made
    d = auctions.draws(p, m, i, 50, 0)
    k, j = np.divmod(d.dates, len(p.dates))
    assert (k == m).all()
    assert (p.dates[j].astype("datetime64[Y]") == p.dates[i].astype("datetime64[Y]")).all()
    assert auctions.usable(p, k, j).all()
    month = p.dates.astype("datetime64[M]")
    place = np.arange(len(month)) - np.searchsorted(month, month)
    for x in range(4):
        assert set(place[j[:, m == x]].ravel()) <= set(place[i[m == x]])


def test_an_effect_is_found_with_its_size_and_random_dates_do_not_make_one(made):
    p, m, i, free = made
    r = auctions.planted(p.r, m, i, 0.5)
    real, new = auctions.gains(p.r), auctions.gains(r)
    d = auctions.draws(p, m, i, 500, 0)
    assert new[m, i].mean() - real[m, i].mean() == pytest.approx(0.5, abs=0.05)
    assert auctions.p_value(new[m, i], new, d) < 0.01
    a = auctions.answers(p, r, m, i, free)
    assert a["effect"] == pytest.approx(new[m, i].mean())
    assert a["answers"] == {"stable": True, "both_parts": True, "pays": a["effect"] > a["cost"]}
    noise = auctions.sides(r)[2][m, i] * 10**0.5
    assert a["cost"] == pytest.approx((4 * p.cost[m, i] / noise).mean())
    assert not any(auctions.answers(p, -r, m, i, free)["answers"].values())
    # an effect of the time of the month, the same every month, is not one of the auctions
    month = p.dates.astype("datetime64[M]")
    place = np.arange(len(month)) - np.searchsorted(month, month)
    still = p.r.copy()
    still[1, (place > 2) & (place < 8)] += 1e-3
    ten = m == 1
    fixed = np.searchsorted(month, month[i[ten]]) + 2
    g = auctions.gains(still)
    e = auctions.draws(p, m[ten], fixed, 500, 0)
    assert g[1, fixed].mean() > 0.3 and auctions.p_value(g[1, fixed], g, e) > 0.2


def test_the_other_days_are_out_of_every_window(made):
    p, m, i, free = made
    for k in range(1 - SIDE, SIDE + 1):
        assert not free[m, i + k].any()
    assert free[1, i[m == 1][5] + SIDE + 1] or free[1, i[m == 1][5] - SIDE]
    assert not free[3, : p.first[3] + SIDE + BACK - 1].any()


def test_made_up_markets_keep_the_noise_and_lose_the_dates(made):
    p, m, i, _ = made
    r = auctions.made_up(p, np.random.default_rng(0))
    assert (r[3, : p.first[3]] == 0).all() and (r[:, 0] == 0).all()
    assert r.std(axis=1) == pytest.approx(p.r.std(axis=1), rel=0.05)


def test_the_book_agrees_with_independent_auctions(made):
    p, m, i, _ = made
    one = m == 1  # windows of one maturity, on yields drawn day by day
    assert auctions.book(p.r, m[one], i[one]) == pytest.approx(one.sum() ** -0.5, rel=0.15)


def test_the_validation_measures_both_kinds(made):
    p, m, i, _ = made
    out = auctions.validate(p, m, i, maps=10)
    assert set(out) == {"passed", "signs", "markets"}
    assert abs(out["markets"]["drift"]) < 0.05


def test_the_map_needs_its_validation_and_runs_once(made, monkeypatch):
    monkeypatch.setattr(auctions, "data", lambda *_: made)
    monkeypatch.setattr("sys.argv", ["auctions", "H36"])
    monkeypatch.setattr(registry, "records", list)
    with pytest.raises(SystemExit, match="did not pass"):
        auctions.main()
    good = {"hypothesis": "H36.random", "results": {"passed": True}}
    monkeypatch.setattr(registry, "records", lambda: [good, {"hypothesis": "H36"}])
    with pytest.raises(SystemExit, match="already run"):
        auctions.main()


def test_a_registered_run_gives_every_answer(made, monkeypatch):
    p, m, i, free = made
    logged = []
    monkeypatch.setattr(auctions, "REPS", 200)
    planted = p._replace(r=auctions.planted(p.r, m, i, 0.5))
    monkeypatch.setattr(auctions, "data", lambda *_: (planted, m, i, free))
    monkeypatch.setattr("sys.argv", ["auctions", "H36"])
    good = {"hypothesis": "H36.random", "results": {"passed": True}}
    monkeypatch.setattr(registry, "records", lambda: [good])
    monkeypatch.setattr(registry, "log", lambda *a: logged.append(a))
    auctions.main()
    out = logged[0][3]
    assert out["answers"]["found"] and set(out["answers"]) == {
        "found", "stable", "both_parts", "pays"}  # fmt: skip
    assert out["described"]["10 years"]["n"] == (m == 1).sum()
    assert out["described"]["its day counted as after"]["effect"] < out["effect"]


def test_the_lists_give_dates_alone():
    folder = auctions.ROOT / auctions.FROZEN[0]
    if not folder.exists():
        pytest.skip("the copy is not on this machine")
    a = auctions.parse("japan", indices.verified(folder, auctions.FROZEN[1])["japan"])
    assert a.columns == ["date", "years"] and set(a["years"]) == set(YEARS)
    assert a.filter(pl.col("years") == 30)["date"].min() == date(1999, 9, 2)
    assert a.is_unique().all()
