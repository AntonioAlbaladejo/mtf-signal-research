from datetime import UTC, date, datetime, timedelta

import numpy as np
import polars as pl
import pytest

from src import cells, figures, level_map
from src import price_map as p


def walk(symbol: str, start: datetime, days: int, seed: int = 0) -> pl.DataFrame:
    """Minutes of a random walk on every weekday."""
    n = days * 1440
    rng = np.random.default_rng(seed)
    close = np.exp(np.cumsum(rng.normal(0, 3e-4, n))) * 100
    opened = np.r_[100, close[:-1]]
    wick = 1 + np.abs(rng.normal(0, 1e-4, n))
    time = pl.datetime_range(start, interval="1m", eager=True, end=start + timedelta(minutes=n - 1))
    return pl.DataFrame({
        "symbol": symbol, "open_time": time, "time": time.dt.offset_by("1m"), "open": opened,
        "high": np.maximum(opened, close) * wick, "low": np.minimum(opened, close) / wick,
        "close": close,
    }).filter(pl.col("open_time").dt.weekday() < 6)  # fmt: skip


def test_random_moments_keep_the_hour_the_weekday_and_the_distances():
    time = pl.Series([datetime(2003, 3, 4, 15, tzinfo=UTC), datetime(2014, 12, 30, 9, tzinfo=UTC)])
    at, steps = p.displaced(time.cast(pl.Datetime("ms", "UTC")), "currencies")
    assert at.shape == (2, p.MAPS) and len(set(steps)) == p.MAPS and steps.min() > 0
    moved = pl.Series(at[0]).cast(pl.Datetime("ms"))
    assert (moved.dt.hour() == 15).all() and (moved.dt.weekday() == 2).all()
    start, step, end = p.SPAN["currencies"]
    assert at.min() >= start.timestamp() * 1000 and at.max() < end.timestamp() * 1000
    lap = (end - start) // step * step.total_seconds() * 1000
    assert len(set((at[1] - at[0]) % lap)) == 1  # every market and signal moves the same


@pytest.fixture
def panel(monkeypatch):
    m1 = walk("EURUSD", datetime(2003, 1, 6, tzinfo=UTC), 330)
    monkeypatch.setitem(p.SPAN, "currencies", (datetime(2003, 1, 6, tzinfo=UTC), timedelta(days=1),
                                               datetime(2003, 12, 2, tzinfo=UTC)))  # fmt: skip
    monkeypatch.setattr(p, "minutes", lambda _: m1)
    for module in (p, figures):  # membership only filters crypto, and needs the universe on disk
        monkeypatch.setattr(module, "member", lambda x: x)
    return m1


def test_random_entries_keep_the_limits_and_avoid_the_signals(panel):
    f = figures.frames(panel)
    found = figures.usable(figures.detect(f, "EURUSD", p.TF), f, "EURUSD").with_row_index("signal")
    out = p.entries(found, f[p.TF], "currencies")
    j = out.join(found, on="signal", suffix="_real")
    assert out.height > 20 * found.height
    side = pl.col("direction") * pl.col("price")
    gaps = j.select(
        a=(pl.col("price") - pl.col("stop_at")) / side - pl.col("stop_real"),
        b=(pl.col("objective_at") - pl.col("price")) / side - pl.col("objective_real"),
    )
    assert gaps["a"].abs().max() < 1e-12 and gaps["b"].abs().max() < 1e-12
    assert out.join(found, on=["figure", "direction", "time"], how="semi").is_empty()
    # the price is the last one known at that moment
    price = out.join(f[p.TF].select(pl.col("time").dt.cast_time_unit("ms"), "close"), on="time")
    assert price.height == out.height and (price["price"] == price["close"]).all()


def test_each_figure_is_measured_against_its_random_entries(panel):
    real, random = p.figure_rows("EURUSD", True), p.figure_rows("EURUSD", False)
    assert real.height > 50 and set(real["cell"]) <= set(p.CELLS)
    # each entry against the others of its signal: no signal adds a mean of its own
    assert abs(random["diff"].mean()) < 1e-9 and random["map"].n_unique() == p.MAPS
    assert random["raw"].std() == pytest.approx(real["raw"].std(), rel=0.3)


def test_random_figures_never_read_the_result_of_a_signal(panel, monkeypatch):
    seen = []
    outcome = figures.outcome
    monkeypatch.setattr(figures, "outcome", lambda m, x: seen.append(x) or outcome(m, x))
    p.figure_rows("EURUSD", False)
    f = figures.frames(panel)
    found = figures.usable(figures.detect(f, "EURUSD", p.TF), f, "EURUSD")
    assert len(seen) == 1
    assert seen[0].join(found, on=["figure", "direction", "time"], how="semi").is_empty()


def test_the_side_of_a_gap_does_not_depend_on_what_follows_the_opening(monkeypatch):
    m1 = walk("SPXUSD", datetime(2012, 1, 2, tzinfo=UTC), 120)
    zone, opening, _ = cells.session("SPXUSD")
    wall = pl.col("open_time").dt.convert_time_zone(zone)
    monkeypatch.setattr(cells.markets, "scan", lambda *_: m1.lazy())
    before = cells.openings("SPXUSD", cells.sessions("SPXUSD", "indices"))
    day = before.filter(pl.col("side") != 0)["day"][-3]
    later = (wall.dt.date() > day) | (
        (wall.dt.date() == day)
        & (wall.dt.hour().cast(pl.Int32) * 60 + wall.dt.minute() >= opening + 5)
    )
    changed = m1.with_columns(
        pl.when(later).then(pl.col(c) * 1.1).otherwise(c) for c in ("open", "high", "low", "close")
    )
    monkeypatch.setattr(cells.markets, "scan", lambda *_: changed.lazy())
    after = cells.openings("SPXUSD", cells.sessions("SPXUSD", "indices"))
    known = ["day", "side", "unit"]
    until = pl.col("day") <= day
    assert after.filter(until).select(known).equals(before.filter(until).select(known))


def test_a_drift_cancels_against_the_other_sessions_of_the_year():
    days = [date(2012, 1, 1) + timedelta(k) for k in range(40)]
    rows = pl.DataFrame({"symbol": "A", "day": days, "side": [1.0, 0, -1, 0] * 10, "r": 0.5,
                         "cost": 0.1})  # fmt: skip
    events = rows.filter(pl.col("side") != 0).select("symbol", "day", "side")
    out = p.contrast(rows, events)
    assert out.height == 20 and out["diff"].abs().max() < 1e-12
    assert (out["r"] == 0.5 * out["side"]).all()


def test_a_window_next_to_an_expiry_is_left_out():
    days = np.array(["2012-03-12", "2012-03-14", "2012-03-15", "2012-03-16", "2012-03-17",
                     "2012-03-18", "2012-03-19"], dtype="datetime64[D]")  # fmt: skip
    got = level_map.crosses(days, {date(2012, 3, 16)}, 0)
    # the entry is on the day after each bar here, and the last bar has none
    assert got.tolist() == [False, True, True, True, False, False, False]


def table(effect: float) -> pl.DataFrame:
    rng = np.random.default_rng(1)
    months = [date(y, k, 1) for y in range(2005, 2011) for k in range(1, 13)]
    n = 72 * 40
    return pl.concat([
        pl.DataFrame({
            "cell": c, "symbol": ["A", "B", "C", "D"] * (n // 4),
            "month": pl.Series(months).repeat_by(n // 72).explode(),
            "diff": (d := rng.normal(effect if c == p.CELLS[0] else 0, 1, n)), "raw": d,
            "cost": 0.1, "direction": 1, "gap": 0.0, "detail": 1.0,
        })
        for c in p.CELLS
    ])  # fmt: skip


@pytest.mark.parametrize("effect", [0.3, -0.3])
def test_a_planted_effect_is_found_with_its_sign_and_nothing_else_is(effect):
    none = dict.fromkeys(p.CELLS, 0.0)
    out = p.evaluate(table(effect), none)
    assert [r["all_three"] for r in out] == [True] + [False] * (len(p.CELLS) - 1)
    assert out[0]["effect"] == pytest.approx(effect, abs=0.06)
    assert not p.evaluate(table(effect), none | {p.CELLS[0]: effect})[0]["differs"]


def test_few_complete_years_are_split_in_halves():
    d = table(0.0).filter(pl.col("cell") == p.CELLS[0])
    assert p.periods(d)["period"].n_unique() == 6
    short = d.filter(pl.col("month") >= date(2008, 3, 1))
    assert p.periods(short).drop_nulls("period")["period"].n_unique() == 5
