from datetime import date, timedelta

import numpy as np
import polars as pl
import pytest

from src import indices, paycycle, registry
from src.paycycle import CELLS, FALL


def weekdays(start=date(1926, 7, 1), end=date(1980, 1, 1)) -> pl.Series:
    days = [start + timedelta(k) for k in range((end - start).days)]
    return pl.Series("date", [d for d in days if d.weekday() < 5])


@pytest.fixture
def made():
    dates = weekdays()
    t, after = paycycle.month_ends(dates)
    r = np.random.default_rng(0).normal(0, 0.01, len(dates))
    return dates, r, t, after, dates.dt.year().to_numpy()[t]


def test_only_the_years_of_each_part_are_served(monkeypatch):
    d = pl.DataFrame({"date": weekdays(end=date(2026, 3, 31))})
    d = d.with_columns(mkt_rf=pl.lit(0.02), rf=pl.lit(0.01))
    monkeypatch.setattr(indices, "research", lambda: d)
    assert paycycle.load()["date"].max() == date(1979, 12, 31)
    copy = paycycle.load("copy")
    assert (copy["date"].min().year, copy["date"].max().year) == (1980, 2013)
    assert copy["total"][0] == pytest.approx(0.03)
    with pytest.raises(KeyError):
        paycycle.load("after")


def test_windows_are_those_of_the_study(made):
    dates, _, t, after, _ = made
    assert dates[int(t[0])] == date(1927, 1, 31) and dates[int(t[-1])] == date(1979, 11, 30)
    assert len(t) == 635 and dates[int(after[-1])] == date(1979, 12, 31)
    i = int(t[0])
    r = np.zeros(len(dates))
    r[i - 8 : i - 3] = -1  # 19 to 25 January
    r[i - 3 : i] = 2
    r[i : i + 4] = 4  # until 3 February
    assert dates[i - 8] == date(1927, 1, 19) and dates[i + 3] == date(1927, 2, 3)
    assert paycycle.gap(r, t[:1], "cycle")[0] == pytest.approx((3 * 2 + 4 * 4) / 7 + 1)
    assert paycycle.gap(r, t[:1], "before")[0] == pytest.approx(3)


@pytest.mark.parametrize("cell", CELLS)
def test_nothing_outside_the_windows_counts(made, cell):
    _, r, t, _, _ = made
    k = 300
    last = CELLS[cell][0][1]
    changed = np.full(len(r), 9.0)
    window = slice(t[k] + FALL[0], t[k] + last + 1)
    changed[window] = r[window]
    assert paycycle.gap(changed, t[k : k + 1], cell) == pytest.approx(
        paycycle.gap(r, t[k : k + 1], cell)
    )
    # nor does it need the sessions that come later
    cut = paycycle.gap(r[: t[k] + last + 1], t[k : k + 1], cell)
    assert cut == pytest.approx(paycycle.gap(r, t[k : k + 1], cell))


def test_an_open_month_has_no_end_and_a_window_never_leaves_the_data():
    dates = weekdays(date(1927, 1, 3), date(1927, 3, 17))
    t, _ = paycycle.month_ends(dates)
    assert [dates[int(i)] for i in t] == [date(1927, 1, 31), date(1927, 2, 28)]
    with pytest.raises(ValueError):
        paycycle.gap(np.zeros(t[-1] + 3), t, "cycle")
    with pytest.raises(ValueError):
        paycycle.gap(np.zeros(99), np.array([5]), "cycle")


def test_the_real_calendar_holds_the_closure_of_march_1933():
    if not (indices.ROOT / indices.FROZEN[0]).exists():
        pytest.skip("the copy is not on this machine")
    dates = paycycle.load()["date"]
    t, after = paycycle.month_ends(dates)
    assert (after - t - 12).min() >= 1  # no session belongs to two months
    i = next(int(k) for k in t if dates[int(k)] == date(1933, 2, 28))
    # the banks closed after T+3: the next session is eleven days later and is an ordinary one
    assert dates[i + 3] == date(1933, 3, 3) and dates[i + 4] == date(1933, 3, 15)
    j = int(after[list(t).index(i)])
    assert dates[j] == date(1933, 3, 31) and dates[j - 8] > date(1933, 3, 15)


def test_the_delivery_moves_the_windows(made):
    dates, _, t, after, years = made
    assert paycycle.delay(np.array([1932, 1933, 1952, 1953, 1962, 1968])).tolist() == [
        1, 2, 2, 3, 4, 5]  # fmt: skip
    r = np.zeros(len(dates))
    for i, n in zip(t, paycycle.delay(years), strict=True):
        r[i - n - 5 : i - n] = -1
    r += np.random.default_rng(0).normal(0, 1e-6, len(r))
    d = paycycle.described(dates, r, t, after, years, "cycle")
    assert d["windows moved with the delivery"]["effect"] == pytest.approx(1, abs=1e-3)
    # the volatility of a month comes from before its fall: nothing later moves the scale
    later = r.copy()
    later[t[-1] + FALL[0] :] = 0
    early = paycycle.described(dates, r, t[-1:], after[-1:], years[-1:], "cycle")
    flat = paycycle.described(dates, later, t[-1:], after[-1:], years[-1:], "cycle")
    k = "in daily volatilities"
    scale = paycycle.gap(r, t[-1:], "cycle")[0] / early[k]["effect"]
    assert scale == pytest.approx(np.sqrt((r[t[-1] - 71 : t[-1] - 8] ** 2).mean()))
    assert flat[k]["effect"] == 0


def test_the_answers_tell_a_cycle_from_one_of_its_halves(made):
    _, r, t, after, years = made
    d = paycycle.draws(years, 500, 0)
    full = paycycle.planted(r, t, 3)
    a = paycycle.answers(full, t, after, years, "cycle")
    assert all(a["answers"].values())
    assert paycycle.p_value(paycycle.around(full, t, "cycle"), years, d) < 0.01
    # planted: three times the published gain of T-3 to T+3 over an average day
    assert a["rise"] - a["other"] == pytest.approx(3 * 48e-4 / 7, abs=6e-4)
    only_rise = r * 0.01
    only_rise[(t[:, None] + np.arange(-3, 4)).ravel()] += 0.001
    only_rise[(t[:, None] + np.arange(-8, -3)).ravel()] += 0.0005
    b = paycycle.answers(only_rise, t, after, years, "cycle")
    assert b["answers"] == {"stable": True, "both_parts": False, "pays": True}
    assert not paycycle.answers(-full, t, after, years, "cycle")["answers"]["pays"]


def test_the_noise_does_not_depend_on_the_effect_nor_on_its_sign(made):
    _, r, t, _, years = made
    d = paycycle.draws(years, 2000, 0)
    g = paycycle.around(r, t, "cycle")
    moved = g.copy()
    moved[:, 0] += 0.01
    for k in ("months", "years"):
        a, b, c = (paycycle.spreads(x, years, d)[k] for x in (g, moved, -g))
        assert a == pytest.approx(b) and a == pytest.approx(-c)
        assert a.std() == pytest.approx(g[:, 0].std() / 635**0.5, rel=0.25)


def test_made_up_markets_keep_the_days_together_and_lose_the_calendar(made):
    _, r, t, _, _ = made
    tied = r.copy()
    for i in range(1, len(r)):
        tied[i] += 0.3 * tied[i - 1]
    x = paycycle.planted(tied, t, 5)
    rng = np.random.default_rng(1)
    maps = [paycycle.made_up(x, rng) for _ in range(150)]
    link = np.mean([np.corrcoef(m[1:], m[:-1])[0, 1] for m in maps])
    assert link == pytest.approx(np.corrcoef(x[1:], x[:-1])[0, 1], abs=0.03)
    # 72 bp a day were planted, and they are gone
    assert abs(np.mean([paycycle.gap(m, t, "cycle").mean() for m in maps])) < 2e-4


def test_the_validation_accepts_noise_and_notices_a_broken_test(made, monkeypatch):
    _, r, t, _, years = made
    out = paycycle.validate(r, t, years, 60)
    assert set(out) == {"passed", "signs", "markets"}
    assert max(v["any_discovery"] for v in (out["signs"], out["markets"])) < 0.15
    monkeypatch.setattr(paycycle, "p_value", lambda *_: 0.01)
    assert not paycycle.validate(r, t, years, 5)["passed"]


def test_the_map_needs_its_validation_and_runs_once(made, monkeypatch):
    monkeypatch.setattr(paycycle, "data", lambda: made)
    monkeypatch.setattr(paycycle.sys, "argv", ["paycycle", "H35"])
    for past in ([], [("H35.random", False)], [("H35.random", True), ("H35", True)]):
        rows = [{"hypothesis": h, "results": {"passed": p}} for h, p in past]
        monkeypatch.setattr(registry, "records", lambda rows=rows: rows)
        with pytest.raises(SystemExit):
            paycycle.main()


def test_the_ceiling_of_a_strategy(made):
    _, r, t, after, _ = made
    # an average day gives nothing over holding, and a planted cycle gives its gain
    assert paycycle.over_holding(np.ones(len(r)), t, after) == pytest.approx(0)
    x = paycycle.over_holding(paycycle.planted(np.zeros(len(r)), t, 1), t, after)
    # its days add 11 bp to the whole cycle, which holding earns too
    assert x == pytest.approx(48e-4 - 7 * 11e-4 / (after - t))
    one = paycycle.ceiling(30.8e-4, 0.02, (100, 0, 0), 0.6)
    assert one["net_bp"] == pytest.approx(28)
    assert one["sharpe"] == pytest.approx(0.14 * 12**0.5)
    assert one["chance"] == pytest.approx(paycycle.N.cdf(1.4 - 3.22), abs=1e-3)
    # markets that move as one add nothing but their cost; apart, they add
    same = paycycle.ceiling(30.8e-4, 0.02, (0, 100, 0), 1)
    assert same["net_bp"] == pytest.approx(25.2) and same["chance"] < one["chance"]
    assert paycycle.ceiling(30.8e-4, 0.02, (0, 100, 0), 0)["chance"] > one["chance"]
