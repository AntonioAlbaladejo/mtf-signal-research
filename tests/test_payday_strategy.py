import json
from datetime import date

import numpy as np
import polars as pl
import pytest

from src import payday_strategy as s
from src import paydays, registry
from tests.test_paydays import CLOSED, minutes


def served(pay: float = 0.0, other: float = 0.0, stretch: str = "strategy") -> pl.DataFrame:
    """Noise of 20 bp in each half, with a gain on payment days and another on the rest."""
    days = paydays.calendar(*paydays.STRETCHES[stretch], CLOSED)
    noise = np.random.default_rng(0).normal(0, 20, (2, days.height))
    lift = pl.when(s.PAY).then(pay / 2).otherwise(other / 2)
    return days.with_columns(before=pl.Series(noise[0]) + lift, after=pl.Series(noise[1]) - lift)


def hidden(days: pl.DataFrame) -> pl.DataFrame:
    return days.with_columns(pl.when(~s.PAY).then(c).alias(c) for c in ("before", "after"))


def test_gain_and_cost_of_a_day_by_hand():
    days = pl.DataFrame({
        "day": [date(2016, 1, 25), date(2016, 3, 10), date(2023, 1, 25), date(2015, 12, 25)],
        "kind": ["pay"] * 4, "before": [10.0] * 4, "after": [-4.0] * 4,
    })  # fmt: skip
    d = s.book(days)  # without 25 December
    assert d["both"].to_list() == [14.0] * 3
    night = 200 / 360  # 2 % a year
    # a Monday pays no night, a Thursday three and a Wednesday one; 2023 has the spread of 2022
    assert d["cost"].to_list() == pytest.approx([2.11, 2.11 + 3 * night, 1.89 + night])


def test_a_later_day_does_not_change_the_ones_before():
    days = served(5)
    cut = date(2019, 6, 14)
    past = s.book(days.filter(pl.col("day") <= cut))
    columns = ["day", "both", "cost"]
    assert s.book(days).filter(pl.col("day") <= cut).select(columns).equals(past.select(columns))


def test_a_gain_of_payment_days_passes_and_one_of_every_day_does_not():
    def met(days):
        d = s.book(days)
        return s.criteria(s.figures(d, s.by_dates(d, 500), 500))

    assert all(met(served(20)).values())
    every = met(served(20, 20))
    assert every["deflated"] and not every["other_days"]
    assert not met(served(-20))["other_days"]
    assert not any(met(served(-20)).values())


def test_a_delay_moves_every_hour():
    day = date(2014, 3, 4)
    m1 = pl.DataFrame(minutes(day, {(3, 0): 1.0, (3, 5): 2.0, (9, 55): 3.0, (10, 0): 4.0,
                                    (12, 0): 5.0, (12, 6): 6.0})).lazy()  # fmt: skip
    assert paydays.prices(m1, 5).select("start", "fix", "end").row(0) == (2.0, 4.0, 6.0)


def test_simulated_payment_days_use_only_the_noise_of_the_others():
    d, pools, pay = s.simulated(hidden(served(1000)))
    x = s.history(d, pools, pay, 0.0, 0.0, 1.0, np.random.default_rng(0))["both"].to_numpy()
    assert np.isin(abs(x[pay]), abs(x[~pay])).all()
    assert abs(x).max() < 200


def test_validation_stays_quiet():
    got = s.validate(hidden(served()), histories=150)
    assert max(got["rejected"].values()) < 0.13


def test_the_commands_run_once_and_in_order(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(registry, "TRIALS", tmp_path / "trials.jsonl")
    monkeypatch.setattr(s, "REPS", 300)
    monkeypatch.setattr(s, "HISTORIES", 5)
    monkeypatch.setattr(s, "validate", lambda _: {"passed": True})
    monkeypatch.setattr(paydays, "load", lambda stretch, name=None: (
        served(20, stretch=stretch) if name else hidden(served(20))))  # fmt: skip
    monkeypatch.setattr(s.markets, "scan", lambda *_: None)
    monkeypatch.setattr(paydays, "prices", lambda *_: None)
    monkeypatch.setattr(paydays, "legs", lambda *_: served(18))
    for early in ("H23", "holdout"):
        with pytest.raises(SystemExit, match="has not passed"):
            s.run(early)
    for command in ("random", "H23", "holdout"):
        capsys.readouterr()
        s.run(command)
        assert json.loads(capsys.readouterr().out)["passed"]
    for command in ("H23", "holdout"):
        with pytest.raises(SystemExit, match="runs once"):
            s.run(command)
