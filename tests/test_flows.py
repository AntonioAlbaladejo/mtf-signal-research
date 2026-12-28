import hashlib
from datetime import UTC, date, datetime

import polars as pl
import pytest

from src import flows, indices, markets, official, registry

HEAD = "Trade Date,Futures,Open,High,Low,Close,Settle,Change,Total Volume,EFP,Open Interest\n"
EDGES = [date(2023, 2, 17), date(2023, 2, 21), date(2023, 7, 31), date(2023, 8, 1),
         date(2026, 5, 29), date(2026, 6, 1)]  # fmt: skip


@pytest.fixture
def root(tmp_path, monkeypatch):
    """Sessions on each side of every limit, in the four sources."""
    monkeypatch.setattr(flows, "ROOT", tmp_path / "flows")
    monkeypatch.setattr(registry, "TRIALS", tmp_path / "trials.jsonl")
    vx = HEAD + "".join(f"{d},M (Jun 2026),20,21,19,20,20.5,0,5,0,9\n" for d in EDGES)
    raws = {
        "VIX": "DATE,OPEN,HIGH,LOW,CLOSE\n" + "".join(f"{d:%m/%d/%Y},18,18,18,18\n" for d in EDGES),
        "VX_2026-06": vx,
    }
    raws = {k: v.encode() for k, v in raws.items()}
    out = indices.store(flows.ROOT / "day", dict.fromkeys(raws, "url"), raws, flows.parse)
    digest = hashlib.sha256((out / "manifest.json").read_bytes()).hexdigest()
    monkeypatch.setattr(flows, "FROZEN", ("day", digest))
    us = pl.DataFrame({"date": EDGES, "mkt_rf": 0.0, "rf": 0.0})
    monkeypatch.setattr(indices, "_read", lambda name: us)
    dgs10 = pl.DataFrame({"date": EDGES, "value": 4.0})
    monkeypatch.setattr(official, "_read", lambda name: dgs10)
    at = [datetime(d.year, d.month, d.day, 15, tzinfo=UTC) for d in EDGES]
    monkeypatch.setattr(markets, "_scan", lambda m: pl.LazyFrame({"time": at}))
    return out


DAILY = ("us", "dgs10", "vix", "vx")


def test_research_ends_with_the_other_markets_in_every_series(root):
    data = flows.load()
    assert set(data) == {*DAILY, "spx"}
    assert all(data[k]["date"].to_list() == EDGES[:1] for k in DAILY)
    assert data["spx"].collect().height == 1
    assert registry.records() == []


def test_the_holdout_opens_once_for_every_series_and_never_past_its_end(root):
    data = flows.load("H20")
    assert all(data[k]["date"].to_list() == [EDGES[0], *EDGES[3:5]] for k in DAILY)
    assert [r["config"]["sample"] for r in registry.records()] == ["markets"]
    with pytest.raises(PermissionError):
        flows.load("H20.b")
    with pytest.raises(PermissionError):
        markets.scan(["SPXUSD"], unseal_for="H20")


def test_a_changed_file_is_refused(root):
    (root / "VIX").chmod(0o644)
    (root / "VIX").write_text("DATE,OPEN,HIGH,LOW,CLOSE\n01/03/2023,1,1,1,1\n")
    with pytest.raises(ValueError, match="changed"):
        flows.load()


def test_early_futures_are_rescaled_and_zeros_are_not_prices():
    rows = (
        "03/23/2007,J (Apr 07),133,134,132,133,133.3,0,369,0,9,\n"
        "03/26/2007,J (Apr 07),0,0,0,0,13.38,0,0,0,9\n"
    )
    df = flows.parse("VX_2007-04", (HEAD + rows).encode())
    assert df["settle"].to_list() == pytest.approx([13.33, 13.38])
    assert df["open"].to_list() == [13.3, None]
    assert df["volume"].to_list() == [369.0, 0.0]


def test_an_error_page_is_not_a_contract():
    with pytest.raises((ValueError, StopIteration, RuntimeError)):
        flows.parse("VX_2020-01", b"<html>not found</html>")


def test_contracts_settle_30_days_before_the_third_friday_of_the_next_month():
    known = {(2020, 1): date(2020, 1, 22), (2015, 12): date(2015, 12, 16)}
    assert {k: flows.scheduled(*k) for k in known} == known


def test_costs_change_with_the_year_and_none_exists_before_the_first():
    assert flows.one_way(flows.STOCK_BP, date(2012, 12, 31)) == 2.5
    assert flows.one_way(flows.STOCK_BP, date(2013, 1, 2)) == 1.2
    with pytest.raises(ValueError):
        flows.one_way(flows.VIX_POINTS, date(2005, 12, 30))


def test_only_moves_taken_back_the_next_session_look_like_misprints():
    prices = pl.DataFrame({"p": [10.0, 10.0, 15.0, 10.0, 10.0, 15.0, 15.0]})
    assert flows.undone(prices, "p", 0.3) == 1
