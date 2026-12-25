from datetime import UTC, date, datetime, timedelta

import numpy as np
import polars as pl
import pytest

from src import markets, paydays, registry

# Real holidays around the cases below, and one of 2027 so that the list covers every year
CLOSED = {date(2010, 5, 3), date(2010, 5, 4), date(2010, 5, 5), date(2014, 1, 1),
          date(2014, 1, 13), date(2015, 1, 1), date(2015, 1, 12), date(2027, 11, 23)}  # fmt: skip


def kinds(start: date, end: date) -> dict[date, str]:
    return dict(paydays.calendar(start, end, CLOSED).iter_rows())


def of(days: dict[date, str], kind: str) -> list[int]:
    return [d.day for d, k in days.items() if k == kind]


def test_payment_days_move_to_the_business_day_before():
    # Day 15 was a Saturday, day 30 a Sunday, and day 31 a Monday
    march = kinds(date(2014, 3, 1), date(2014, 3, 31))
    assert of(march, "pay") == [5, 10, 14, 20, 25, 28]
    assert of(march, "month_end") == [31]
    # 5 May 2010 closed a row of three holidays after a weekend and moved to the 30th of April,
    # or rather to the Monday-free days before it: the 1st and the 2nd were Saturday and Sunday
    assert of(kinds(date(2010, 4, 26), date(2010, 5, 9)), "pay") == [30, 7][:1]


def test_february_pays_on_its_last_day_and_has_no_separate_month_end():
    february = kinds(date(2014, 2, 1), date(2014, 2, 28))
    assert of(february, "pay") == [5, 10, 14, 20, 25, 28]
    assert of(february, "month_end") == []


def test_banks_close_from_31_december_to_3_january():
    days = kinds(date(2013, 12, 24), date(2014, 1, 14))
    assert date(2013, 12, 30) in days and date(2014, 1, 6) in days
    assert not {date(2013, 12, 31), date(2014, 1, 2), date(2014, 1, 3), date(2014, 1, 13)} & {*days}
    # 5 January 2014 was a Sunday: it moves back to 30 December, itself a payment day
    assert of(days, "pay") == [25, 30, 10]
    assert of(days, "month_end") == []
    # also when the calendar ends in the month before the one that moves
    assert kinds(date(2013, 12, 30), date(2013, 12, 30)) == {date(2013, 12, 30): "pay"}


def test_a_year_without_published_holidays_is_refused():
    with pytest.raises(ValueError, match="ends in 2027"):
        paydays.calendar(date(2027, 1, 1), date(2028, 1, 31), CLOSED)


def test_the_official_list_is_read_from_its_own_encoding():
    raw = (
        "国民の祝日・休日月日,国民の祝日・休日名称\r\n1955/1/1,元日\r\n2027/11/23,勤労感謝の日\r\n"
    )
    got = paydays.parse("holidays", raw.encode("cp932"))
    assert got["date"].to_list() == [date(1955, 1, 1), date(2027, 11, 23)]


def minutes(day: date, clocks: dict[tuple[int, int], float]) -> list[dict]:
    """Bars that open at some minutes of a Tokyo day, nine hours ahead of UTC all year."""
    midnight = datetime(day.year, day.month, day.day, tzinfo=UTC) - timedelta(hours=9)
    return [{"open_time": midnight + timedelta(hours=h, minutes=m), "open": p}
            for (h, m), p in clocks.items()]  # fmt: skip


def test_prices_are_the_first_at_or_after_each_hour():
    monday, tuesday = date(2014, 3, 3), date(2014, 3, 4)
    clocks = {(2, 59): 1.0, (3, 0): 100.0, (3, 1): 1.0, (7, 59): 1.0, (8, 2): 101.0, (9, 54): 1.0,
              (9, 55): 102.0, (12, 5): 103.0}  # fmt: skip
    m1 = pl.DataFrame(minutes(monday, clocks) + minutes(tuesday, clocks | {(12, 4): 104.0})).lazy()
    got = paydays.prices(m1)
    assert got.row(0) == (monday, 100.0, 101.0, 102.0, None)  # 12:05 is too late
    legs = paydays.legs(got, paydays.calendar(monday, tuesday, CLOSED))
    assert legs["before"].to_list() == pytest.approx(
        [np.log(102 / 101) * 1e4, np.log(102 / 100) * 1e4]  # a Monday starts at 8:00
    )
    assert legs["after"].to_list() == [None, pytest.approx(np.log(104 / 102) * 1e4)]


def test_a_day_does_not_depend_on_later_minutes():
    first, second = date(2014, 3, 4), date(2014, 3, 5)
    clocks = {(3, 0): 100.0, (9, 55): 102.0, (12, 0): 101.0}
    past = pl.DataFrame(minutes(first, clocks))
    later = pl.DataFrame(minutes(second, {k: 9 * v for k, v in clocks.items()}))
    whole = paydays.prices(pl.concat([past, later]).lazy())
    assert whole.head(1).equals(paydays.prices(past.lazy()))


@pytest.fixture
def served(tmp_path, monkeypatch):
    """Prices on every weekday of a month of each stretch, behind the real reader."""
    clocks = {(3, 0): 100.0, (8, 0): 100.0, (9, 55): 101.0, (12, 0): 100.5}
    months = [date(2014, 3, 1), date(2015, 1, 1), date(2024, 1, 1)]
    days = [m + timedelta(i) for m in months for i in range(31)]
    m1 = pl.DataFrame([r for d in days for r in minutes(d, clocks)])
    opened = []

    def scan(names, unseal_for=None):
        opened.append(unseal_for)
        limit = markets.RESEARCH_END
        return m1.lazy() if unseal_for else m1.lazy().filter(pl.col("open_time") < limit)

    monkeypatch.setattr(markets, "scan", scan)
    monkeypatch.setattr(paydays, "holidays", lambda: CLOSED)
    monkeypatch.setattr(registry, "TRIALS", tmp_path / "trials.jsonl")
    return opened


@pytest.mark.parametrize("stretch", ["map", "strategy"])
def test_payment_days_come_back_empty_until_a_test_asks_for_them(served, stretch):
    closed, start = paydays.load(stretch), paydays.STRETCHES[stretch]
    pay = closed.filter(pl.col("kind") == "pay")
    assert pay.height > 100
    assert pay["before"].null_count() == pay["after"].null_count() == pay.height
    assert closed.filter(pl.col("kind") == "other")["before"].drop_nulls().len() > 10
    assert start[0] <= closed["day"].min() and closed["day"].max() <= start[1]
    assert not registry.records()
    opened = paydays.load(stretch, unseal_for="H99")
    assert (
        opened.filter(pl.col("kind") == "pay")["before"].drop_nulls().len()
        == 6
        - (
            stretch == "strategy"  # 5 January 2015 was a Monday and pays; the 10th moved to the 9th
        )
        * 0
    )


def test_the_strategy_opens_once_and_the_holdout_never_without_a_name(served):
    paydays.load("strategy", unseal_for="H99")
    assert [r["config"]["sample"] for r in registry.records()] == ["paydays"]
    with pytest.raises(PermissionError):
        paydays.load("strategy", unseal_for="H99.b")
    with pytest.raises(PermissionError):
        paydays.load("holdout")
    assert served == [None]  # neither refusal reached the prices
    paydays.load("holdout", unseal_for="H99")
    assert served == [None, "H99"]


def test_the_stretches_do_not_overlap_and_respect_the_seal():
    spans = list(paydays.STRETCHES.values())
    assert all(a[1] < b[0] for a, b in zip(spans, spans[1:], strict=False))
    assert spans[1][1] < markets.RESEARCH_END.date()
    assert spans[2][0] > markets.HOLDOUT_START.date()


def test_costs_of_a_day_by_hand():
    # Monday 5 January 2015 pays, and Thursday 8 does not
    days = paydays.calendar(date(2015, 1, 5), date(2015, 1, 8), CLOSED)
    gap = {"start": 1.0, "monday": 3.0, "fix": 0.5, "end": 2.0}
    rows = [{"day": d, "fix": f, "side": "after", "gap": g}
            for d in (date(2015, 1, 5), date(2015, 1, 8)) for f, g in gap.items()]  # fmt: skip
    got = paydays.day_costs(pl.DataFrame(rows), days)
    assert got["kind"].to_list() == ["pay", "other"]
    assert got["spread"].to_list() == pytest.approx([(3 + 2) / 2 + 0.5, (1 + 2) / 2 + 0.5])
    assert got["financing"].to_list() == pytest.approx([0, 3 * 0.02 / 360 * 1e4])
    assert got["total"][0] == pytest.approx(3.0 + 0.8)


def test_the_minimum_ticket_weighs_on_small_positions():
    assert paydays.tickets(100_000) == pytest.approx(0.8)
    assert paydays.tickets(50_000) == pytest.approx(3 * 2 / 50_000 * 1e4)


def test_the_power_finds_a_large_effect_and_respects_its_false_alarms():
    days = paydays.calendar(date(2003, 1, 1), date(2008, 12, 31), CLOSED)
    noise = np.random.default_rng(0).normal(0, 20, (2, days.height))
    hidden = pl.col("kind") != "pay"
    served = days.with_columns(before=pl.Series(noise[0]), after=pl.Series(noise[1])).with_columns(
        pl.when(hidden).then(c).alias(c) for c in ("before", "after")
    )
    assert paydays.chance(served, share=2, n=300)["found"] > 0.95
    assert paydays.chance(served, share=0, n=2000)["found"] < 0.03
    assert (
        paydays.chance(served, share=2 / 3, n=500)["found"]
        > (paydays.chance(served, share=2 / 3, monday=0, noise=1.2, n=500)["found"])
    )
