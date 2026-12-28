import json
from datetime import timedelta

import numpy as np
import polars as pl
import pytest
from test_reversal import T0, noise

from src import exam as E


@pytest.mark.parametrize("symbol", ["BTCUSDT", "EURUSD"])
def test_what_is_shown_does_not_depend_on_later_minutes(symbol):
    m1 = noise(200, symbol)
    for hours in (150 * 24, 150 * 24 + 7, 151 * 24 + 22):
        time = T0 + timedelta(hours=hours)
        later = pl.col("time") > time
        other = m1.with_columns(pl.when(later).then(pl.col(c) * 1.3).otherwise(c) for c in E.BARS)
        seen, last, unit = E.visible(m1, time)
        assert (seen, last, unit) == E.visible(other, time) == E.visible(m1.filter(~later), time)
        assert len(seen["1d"]) >= 150 and [len(seen[tf]) for tf in ("4h", "1h")] == [250, 200]
        assert all(b[-1][3] == 100 for b in seen.values())
        # what follows starts at the next minute, and only it changes
        after = E.hidden(m1, time, last)["1h"]
        first = m1.filter(pl.col("open_time") == time)["open"][0]
        assert after[0][0] == pytest.approx(100 * first / last, abs=1e-5)
        assert after != E.hidden(other, time, last)["1h"]


def pool() -> pl.DataFrame:
    rng = np.random.default_rng(0)
    rows = [
        (f, f"{g}{m}", T0 + timedelta(hours=int(rng.integers(0, 60_000))), g)
        for g in ("a", "b")
        for m in range(6)
        for f in [*E.FIGURES, "play", *["random"] * 4]
        for _ in range(8)
    ]
    return pl.DataFrame(rows, schema=["figure", "symbol", "time", "group"], orient="row")


def test_moments_are_balanced_apart_and_in_order_within_a_market(monkeypatch):
    monkeypatch.setattr(E, "SIGNALS", 40)
    shown = E.choose(pool())
    assert shown["id"].to_list() == list(range(1, 81))
    kinds = shown.group_by("group").agg(n=(pl.col("figure") == "random").sum(), all=pl.len())
    assert (2 * kinds["n"] == kinds["all"]).all()
    gaps = shown.sort("id").select(d=pl.col("time").diff().over("symbol"))["d"].drop_nulls()
    assert gaps.min() > E.LIMIT  # also says that dates rise with the place
    assert not shown["time"].is_sorted()


def exam(monkeypatch) -> pl.DataFrame:
    """Four charts of one market that rises 1 % a day without noise."""
    days = 400
    close = 100 * np.exp(np.arange(days * 1440) * 0.01 / 1440)
    m1 = noise(days).with_columns(open=close, high=close, low=close, close=close)
    monkeypatch.setattr(E, "minutes", lambda symbol: m1)
    times = pl.Series([T0 + timedelta(days=d) for d in (20, 100, 200, 300)])
    price = [m1.filter(time=t)["close"][0] for t in times]
    return pl.DataFrame(
        {"id": [1, 2, 3, 4], "symbol": "BTCUSDT", "group": "crypto", "figure": "random",
         "direction": None, "cost": 0.001, "price": price, "unit": 0.01, "time": times}
    ).with_columns(pl.col("time").cast(pl.Datetime("ms", "UTC"))).with_columns(
        until=pl.col("time") + E.LIMIT
    )  # fmt: skip


def answers(**changes) -> pl.DataFrame:
    row = {"side": "buy", "stop": 98.0, "objective": 104.0, "confidence": 2, "recognised": False}
    return pl.DataFrame([{"id": i, **row, **changes} for i in range(1, 5)])


def test_buying_everything_that_rises_gains_nothing_over_its_control(monkeypatch):
    key = exam(monkeypatch)
    own = E.against(key, E.bets(key, answers()))
    assert own["r"].to_numpy() == pytest.approx(2, abs=0.01)
    assert own["net"].to_numpy() == pytest.approx(own["r"].to_numpy() - 0.05)
    assert own["gap"].to_numpy() == pytest.approx(0, abs=0.001)
    sold = E.against(key, E.bets(key, answers(side="sell", stop=102.0, objective=96.0)))
    assert sold["r"].to_numpy() == pytest.approx(-1, abs=0.01)
    assert not sold["hit"].any()


def test_answers_out_of_the_rules_are_refused(monkeypatch):
    key = exam(monkeypatch)
    for wrong in ({"stop": 99.5}, {"stop": 102.0}, {"objective": 101.0}, {"side": "up"}):
        with pytest.raises(ValueError):
            E.bets(key, answers(**wrong))
    with pytest.raises(ValueError, match="not finished"):
        E.bets(key, answers()[:3])
    assert E.bets(key, answers(recognised=True)).is_empty()
    twice = pl.concat([answers(), answers(side="none")])
    assert E.bets(key, twice).height == 4


def test_verdict():
    assert E.verdict(49, {"p": 0.001, "ci_high": 1}) == "cannot be known"
    assert E.verdict(100, {"p": 0.04, "ci_high": 0.5}) == "sees something"
    assert E.verdict(100, {"p": 0.4, "ci_high": 0.19}) == "no sign of it"
    assert E.verdict(100, {"p": 0.4, "ci_high": 0.21}) == "cannot be known"


@pytest.mark.skipif(not (E.DIR / "key.json").exists(), reason="the exam is not built")
def test_the_files_shown_carry_nothing_else():
    paths = sorted((E.DIR / "visible").glob("*.json"))
    assert len(paths) == 200
    for path in paths:
        chart = json.loads(path.read_text())
        assert set(chart) == {"id", "least_stop", "bars"}
        assert set(chart["bars"]) == set(E.SEEN)
        assert all(b[-1][3] == 100 for b in chart["bars"].values())


def test_answers_are_read_after_a_long_run_without_trades(monkeypatch, tmp_path):
    none = {"side": "none", "stop": None, "objective": None, "confidence": None}
    trade = {"side": "buy", "stop": 95.0, "objective": 110.0, "confidence": 2}
    rows = [{"id": n, **(none if n <= 150 else trade), "recognised": False} for n in range(1, 201)]
    (tmp_path / "answers.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    monkeypatch.setattr(E, "DIR", tmp_path)
    read = E.load_answers()
    assert read.height == 200 and read["stop"].drop_nulls().to_list() == [95.0] * 50
