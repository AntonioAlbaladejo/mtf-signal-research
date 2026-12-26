from datetime import date, timedelta

import numpy as np
import polars as pl
import pytest

from src.insiders import (
    compared,
    entries,
    events,
    matched,
    outcomes,
    qualified,
    spread_by_clustering,
)


def trade(accession, traded, filed, person="p", n=1000.0, price=20.0):
    return {"ACCESSION_NUMBER": accession, "cik": 1, "traded": traded, "filed": filed,
            "person": person, "n": n, "price": price}  # fmt: skip


def test_which_forms_count():
    monday = date(2012, 3, 5)
    out = qualified(
        pl.DataFrame(
            [
                trade("small", monday, monday, n=100.0),
                trade("cheap", monday, monday, n=90000.0, price=1.5),
                trade("late", monday, monday + timedelta(days=9)),
                trade("fund", monday, monday + timedelta(days=2), "a", 5000.0),
                trade("director", monday, monday + timedelta(days=2), "b", 5000.0),
                trade("parts", monday, monday, "c", 300.0),
                trade("parts", monday, monday, "c", 400.0),
            ]
        )
    )
    assert sorted(out["person"].to_list()) == ["a", "c"]  # the same trade twice is one purchase
    assert out.filter(pl.col("person") == "c")["usd"].item() == 14000


def test_events_open_once_and_two_people_count():
    d = date(2012, 3, 5)
    days = [(0, "a"), (10, "a"), (20, "b"), (45, "a"), (120, "a")]
    out = events(
        pl.DataFrame([{"cik": 1, "filed": d + timedelta(days=k), "person": p} for k, p in days])
    )
    found = [(c, (f - d).days) for c, _, f in out.iter_rows()]
    assert found == [("any", 0), ("together", 20), ("any", 120)]


def prices(n=400, seed=0, companies=40):
    rng = np.random.default_rng(seed)
    days = [date(2012, 1, 2) + timedelta(days=i) for i in range(n)]
    parts = []
    for cik in range(1, companies + 1):
        p = 20 * np.exp(np.cumsum(rng.normal(0, 0.02, n)))
        keep = rng.random(n) < 0.7
        parts.append(pl.DataFrame({"cik": cik, "session": days, "price": p, "adjusted": p,
                                   "shares": 1e6 * cik}).filter(pl.Series(keep)))  # fmt: skip
    return pl.concat(parts).cast({"cik": pl.Int64})


def test_the_entry_is_after_the_day_of_the_form():
    p = prices(companies=1)
    day = p["session"][50]
    opened = pl.DataFrame({"cell": ["any"], "cik": [1], "filed": [day]})
    assert entries(opened, p)["session"].item() == p["session"][51]


def test_groups_of_a_day_use_nothing_later():
    p, keys = prices(), ["cik", "session"]
    bought = pl.DataFrame({"cik": [3], "filed": [date(2012, 6, 1)]})
    known = [*keys, "past", "cover", "since", "past_bin", "price_bin", "size_bin", "bought"]
    cut = date(2012, 9, 1)
    full = matched(outcomes(p), bought).filter(pl.col("session") < cut).select(known).sort(keys)
    part = matched(outcomes(p.filter(pl.col("session") < cut)), bought).select(known).sort(keys)
    assert full.equals(part)


def test_a_share_that_disappears_ends_at_its_last_price():
    p = prices(companies=2)
    gone = p.filter((pl.col("cik") == 2) | (pl.col("session") < date(2012, 6, 1)))
    out = outcomes(gone).filter(pl.col("cik") == 1).sort("session")
    row, last = out.row(-10, named=True), gone.filter(pl.col("cik") == 1).sort("session")[-1]
    assert row["1m_end"] == "last"
    assert row["1m"] == pytest.approx(last["adjusted"].item() / row["adjusted"] - 1)
    assert outcomes(p).filter(pl.col("session") > date(2013, 1, 25))["1m"].is_null().all()


def test_bought_shares_are_never_controls():
    rows = pl.DataFrame({"session": date(2012, 5, 2), "month": date(2012, 5, 1), "past_bin": 0,
                         "price_bin": 0, "size_bin": 0, "cover_bin": 0, "since_bin": 0,
                         "bought": [True] + [False] * 6, "1m": [0.5] + [0.1] * 6,
                         "3m": [0.5] + [0.1] * 6})  # fmt: skip
    out = compared(rows)
    assert out["1m_d"][0] == pytest.approx(0.4) and out["1m_d"][1] == pytest.approx(0)


def test_round_prices_give_the_spread():
    rng = np.random.default_rng(0)
    cents = rng.integers(1000, 3000, 200_000)
    assert spread_by_clustering(cents) == pytest.approx(0.01, abs=0.002)
    dimes = np.where(rng.random(200_000) < 0.5, cents, cents // 10 * 10)
    assert spread_by_clustering(dimes) == pytest.approx(0.055, abs=0.005)
