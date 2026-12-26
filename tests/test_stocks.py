from datetime import date, timedelta

import polars as pl
import pytest

from src import stocks
from src.stocks import adjust, alike, one_class, owned, ratio, symbol


def test_symbols_as_the_price_files_write_them():
    raw = ["NYSE: CO", "BRK.A", "dcbf.ob", "(PAHC)", "MOGA/MOGB", '"""RGLS"""', "OB:KRED", "NONE"]
    assert [symbol(r) for r in raw] == ["CO", "BRKA", "DCBF", "PAHC", "MOGA", "RGLS", "KRED", ""]
    assert symbol("CATS:OTC") == "CATS" and symbol(None) == ""


def test_splits_need_the_number_of_shares_or_a_new_cusip():
    assert ratio(0.142, 7.02, False, 700) == 7
    assert ratio(0.5, 1.02, False, 60) == 1  # a crash
    assert ratio(0.501, None, False, 60) == 2
    assert ratio(0.501, None, False, 8) == 1
    assert ratio(9.8, 0.1, True, 4.5) == pytest.approx(0.1)
    assert ratio(9.8, None, True, 0.4) == pytest.approx(0.1)
    assert ratio(2.4, None, False, 3) == 1  # good news


def rows(prices, cusip="A", start=date(2012, 1, 2)):
    days = [start + timedelta(days=i) for i in range(len(prices))]
    return pl.DataFrame({"cik": 1, "session": days, "cusip": cusip, "price": prices})


def test_adjusted_prices_do_not_change_when_later_rows_arrive():
    counts = pl.DataFrame(
        {"cik": 1, "end": [date(2011, 9, 30), date(2012, 3, 1)], "shares": [1e6, 2e6]}
    )
    full = rows([40.0, 41.0, 20.5, 21.0, 22.0])
    out = adjust(full, counts)
    assert out["adjusted"].to_list() == [40, 41, 41, 42, 44]
    assert adjust(full.head(4), counts)["adjusted"].to_list() == [40, 41, 41, 42]


def test_one_class_of_share_at_a_time():
    a, b = rows([10.0] * 5), rows([99.0] * 3, "B")
    later = rows([1.0] * 4, "C", date(2012, 1, 6))
    out = one_class(pl.concat([a, b, later])).sort("session")
    assert out["cusip"].to_list() == ["A"] * 5 + ["C"] * 3


def test_a_security_belongs_to_the_company_that_used_its_symbol_then():
    assert alike("Roundy's, Inc.", "ROUNDYS INC COM") and not alike("Alcoa Inc", "BANK OF AMERICA")
    old, new = (date(2010, 1, 1), date(2010, 9, 1)), (date(2014, 1, 1), date(2015, 1, 1))
    life = ["first", "last"]
    spans = pl.DataFrame([("X", "ABC", "ABC CORP", *old), ("Y", "ABC", "ABC CORP", *new)],
                         schema=["cusip", "symbol", "text", *life], orient="row")  # fmt: skip
    forms = pl.DataFrame([(1, "ABC Corp", "ABC", *old), (2, "ABC Corp", "ABC", *new)],
                         schema=["cik", "name", "symbol", *life], orient="row")  # fmt: skip
    assert dict(owned(spans, forms).iter_rows()) == {"X": 1, "Y": 2}


def test_sealed_prices_cannot_be_asked_for(tmp_path, monkeypatch):
    with pytest.raises(ValueError):
        stocks.load(date(2024, 1, 2))
    data = pl.DataFrame({"session": [date(2016, 12, 30), date(2017, 1, 3), date(2024, 1, 2)],
                         "day": None, "price": 1.0})  # fmt: skip
    data.write_parquet(tmp_path / "prices.parquet")
    monkeypatch.setattr(stocks, "ROOT", tmp_path)
    assert stocks.load().height == 1 and stocks.load(stocks.SEALED).height == 2
