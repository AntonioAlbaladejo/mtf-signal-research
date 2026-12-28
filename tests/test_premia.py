import hashlib
from datetime import date, timedelta

import numpy as np
import polars as pl
import pytest

from src import bonds, indices, markets, premia, registry

EDGES = [date(2023, 2, 16), date(2023, 2, 17), date(2023, 2, 20), date(2023, 7, 31),
         date(2023, 8, 1), date(2026, 5, 29), date(2026, 6, 1)]  # fmt: skip


def series(days, values) -> pl.DataFrame:
    return pl.DataFrame({"date": days, "value": values}, {"date": pl.Date, "value": pl.Float64})


@pytest.fixture
def files(monkeypatch, tmp_path):
    """The parsed sources, with one price a day at the edges of the sealed period."""
    monkeypatch.setattr(registry, "TRIALS", tmp_path / "trials.jsonl")
    raw = {
        n: series(EDGES, [2.0] * 7)
        for n in [*premia.SOURCES, "NIKKEI225", *(f for f, _, _ in premia.CURRENCIES.values())]
    }
    raw["mark"] = series([date(1998, 12, 29), date(1998, 12, 30)], [1.7, 1.7])
    for names in premia.RATES.values():
        for n in names:
            raw[n] = series([date(1998, 1, 1), date(2022, 1, 1)], [5.0, 5.0])
    curves = {"EUDP3MJPY": series([date(1998, 1, 1)], [5.0])}
    country = pl.DataFrame({"date": EDGES, "yield": [0.04] * 7, "short": [0.03] * 7})
    monkeypatch.setattr(premia, "_raw", lambda: raw)
    monkeypatch.setattr(bonds, "_raw", lambda: curves)
    monkeypatch.setattr(bonds, "_load", lambda _: dict.fromkeys(premia.BONDS, country))
    us = pl.DataFrame({"date": EDGES, "mkt_rf": [0.01] * 7, "rf": [0.0] * 7})
    monkeypatch.setattr(indices, "_read", lambda _: us)
    return raw, curves


def test_research_ends_with_the_other_markets_and_every_market_has_a_cost(files):
    data = premia.load()
    assert set(data) == set(premia.CLASS) and len(data) == 19
    assert all(df["date"].max() == date(2023, 2, 17) for df in data.values())
    assert registry.records() == []
    for m in data:
        costs = [premia.one_way(m, y) for y in (1973, 1992, 1993, 2002, 2003, 2022)]
        assert costs == sorted(costs, reverse=True) and costs[-1] > 0
    assert premia.one_way("US10", 2022) == pytest.approx(1.5e-4)  # of src.bonds, the larger
    assert premia.one_way("US10", 1980) == pytest.approx(6e-4)


def test_the_holdout_opens_once_for_every_market_and_never_past_its_end(files):
    data = premia.load("H21")
    assert all(df["date"].to_list()[-2:] == EDGES[4:6] for df in data.values())
    assert all(EDGES[2] not in df["date"] and EDGES[3] not in df["date"] for df in data.values())
    assert [r["config"]["sample"] for r in registry.records()] == ["markets"]
    with pytest.raises(PermissionError):
        premia.load("H21.b")


def test_no_row_depends_on_later_prices_or_rates(files):
    raw, curves = files
    cut = EDGES[3]
    later = {
        n: df.with_columns(value=pl.when(pl.col("date") > cut).then(9.0).otherwise(pl.col("value")))
        for n, df in raw.items()
    }
    before, after = premia._load(raw, curves), premia._load(later, curves)
    for m in [*premia.CURRENCIES, "NKY", *premia.ENERGY]:
        past = pl.col("date") <= cut
        assert before[m].filter(past).equals(after[m].filter(past)), m
        assert not before[m].equals(after[m]), m


def test_a_currency_earns_its_move_and_the_difference_in_rates_known_before(files):
    days = [date(2020, 1, 31), date(2020, 2, 3), date(2020, 2, 4)]
    price = series(days, [1.0, 1.01, 1.01])
    raw = {"X": series([date(2019, 12, 1), date(2020, 1, 1)], [6.0, 9.6])}
    paid = premia.known({"X": series([date(2019, 1, 1)], [2.4])}, ("X",))
    out = premia.financed(price, premia.known(raw, ("X",)), paid)
    # January's average, 9.6 %, is known from 1 February: the weekend still earns December's
    assert out["excess"].to_list() == pytest.approx([0.01 + 0.036 * 3 / 360, 0.072 / 360])
    assert out["carry"].to_list() == pytest.approx([0.072, 0.072])


def test_the_call_rate_only_fills_the_months_without_a_3_month_rate():
    raw = {
        "A": series([date(2000, 2, 1), date(2000, 3, 1)], [2.0, 3.0]),
        "B": series([date(2000, m, 1) for m in (1, 2, 3, 4)], [9.0, 9.0, 9.0, 4.0]),
    }
    assert premia.known(raw, ("A", "B")).rows() == [
        (date(2000, m, 1), pytest.approx(r))
        for m, r in ((2, 0.09), (3, 0.02), (4, 0.03), (5, 0.04))
    ]


def test_contracts_expire_on_the_days_the_exchange_set():
    days = [date(2019, 12, 2) + timedelta(k) for k in range(150)]
    holidays = {date(2019, 12, 25), date(2020, 1, 1), date(2020, 1, 20), date(2020, 2, 17),
                date(2020, 4, 10)}  # fmt: skip
    days = [d for d in days if d.weekday() < 5 and d not in holidays]
    crude = premia.expiries("CL", days)
    assert crude == [date(2019, 12, 19), date(2020, 1, 21), date(2020, 2, 20), date(2020, 3, 20)]
    assert premia.expiries("HO", days)[:2] == [date(2019, 12, 31), date(2020, 1, 31)]
    assert premia.expiries("NG", days)[:2] == [date(2019, 12, 27), date(2020, 1, 29)]


def test_a_roll_never_books_the_gap_between_two_contracts():
    days = [d for d in (date(2001, 1, 1) + timedelta(k) for k in range(300)) if d.weekday() < 5]
    last = premia.expiries("HO", days)
    # every contract gains 0.1 % a day, and each is 10 % dearer than the one before it
    n = np.searchsorted(np.array(last), np.array(days))
    price = 1.001 ** np.arange(len(days)) * 1.1**n
    front, second = series(days, price), series(days, price * 1.1)
    out = premia.rolled(front, second, last)
    assert out["excess"].to_list() == pytest.approx([0.001] * (len(days) - 1))
    assert out["roll"].sum() == len(last)
    # sessions missing around an expiry change nothing; a gap with two of them has no return
    at = days.index(last[2])
    keep = [d for i, d in enumerate(days) if not at - 1 <= i <= at + 2]
    some = premia.rolled(front.filter(pl.col("date").is_in(keep)), second, last)
    assert some["excess"].max() == pytest.approx(1.001**5 - 1)
    far = pl.col("date").is_between(last[2], last[3])
    assert premia.rolled(front.filter(~far), second, last)["excess"].max() < 0.0011


def test_the_mark_joins_the_euro_without_a_step(files):
    raw, curves = files
    raw["DEXUSEU"] = series([date(1999, 1, 4), date(1999, 1, 5)], [premia.MARK / 1.7] * 2)
    raw["IR3TIB01DEM156N"] = raw["IR3TIB01USM156N"]
    euro = premia._load(raw, curves)["EUR"]
    assert euro["date"].to_list() == [date(1998, 12, 30), date(1999, 1, 4), date(1999, 1, 5)]
    assert euro["excess"].abs().max() < 1e-12


def test_the_frozen_copy_is_the_one_measured():
    folder = premia.ROOT / premia.FROZEN[0]
    if not folder.exists():
        pytest.skip("the snapshot is not on this machine")
    assert hashlib.sha256((folder / "manifest.json").read_bytes()).hexdigest() == premia.FROZEN[1]
    assert markets.RESEARCH_END.date() == date(2023, 2, 18)
