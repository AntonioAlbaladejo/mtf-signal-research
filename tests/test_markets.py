import io
import json
import zipfile
from datetime import UTC, date, datetime, timedelta

import polars as pl
import pytest

from src import markets, registry


def published(rows: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr("report.txt", "never read")
        z.writestr("DAT.csv", rows)
    return buffer.getvalue()


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setattr(markets, "ROOT", tmp_path)
    monkeypatch.setattr(registry, "TRIALS", tmp_path / "trials.jsonl")
    monkeypatch.setattr(markets, "FIRST", {"EURUSD": 2023, "XAUUSD": 2023})
    monkeypatch.setattr(markets, "RESEARCH", ["EURUSD", "XAUUSD"])
    for market in markets.FIRST:
        folder = tmp_path / "raw" / market
        folder.mkdir(parents=True)
        # 18:58 and 18:59 in New York are 23:58 and 23:59 UTC: the second bar closes at the seal
        old = "20231231 185800;1;2;0.5;1.5;0\n20231231 185900;2;2;2;2;0\n"
        (folder / "2023.zip").write_bytes(published(old))
        (folder / "2024.zip").write_bytes(published("20231231 190000;3;3;3;3;0\n"))
    markets.build()
    return tmp_path


def test_scan_never_serves_the_holdout(root):
    assert markets.scan().collect()["close"].to_list() == [1.5, 1.5]
    last = markets.scan(["EURUSD"]).collect()["time"].max()
    assert last < markets.HOLDOUT_START


def test_the_holdout_opens_once_per_family_and_is_counted_apart(root):
    registry.unseal("H20", "crypto access")
    assert markets.scan(["EURUSD"], unseal_for="H20.a").collect().height == 3
    with pytest.raises(PermissionError, match="markets"):
        markets.scan(["XAUUSD"], unseal_for="H20.b")
    assert [r["config"]["sample"] for r in registry.records()] == ["crypto", "markets"]


def test_rejected_markets_are_refused_before_anything_is_logged(root):
    with pytest.raises(ValueError, match="WTIUSD"):
        markets.scan(["WTIUSD"], unseal_for="H20")
    assert registry.records() == []


def test_stamps_are_new_york_time_and_bars_are_indexed_by_close():
    raw = published("20230110 083000;1.5   ;2;1;1.5;0\n20230711 083000;1;2;1;1;0\n")
    bars = markets.to_utc(markets.parse(raw))
    assert bars["time"].to_list() == [
        datetime(2023, 1, 10, 13, 31, tzinfo=UTC),
        datetime(2023, 7, 11, 12, 31, tzinfo=UTC),
    ]
    assert bars["open"].to_list() == [1.5, 1.0]


def test_a_minute_with_two_different_bars_is_refused(root):
    (root / "raw" / "EURUSD" / "2025.zip").write_bytes(published("20231231 190000;4;4;4;4;0\n"))
    with pytest.raises(ValueError, match="EURUSD"):
        markets.build()


def test_download_keeps_what_it_has_and_never_stores_an_error_page(root, monkeypatch):
    monkeypatch.setattr(markets, "PERIODS", ["2023", "2025"])
    monkeypatch.setattr(markets.time, "sleep", lambda s: None)
    good = published("20250102 100000;1;1;1;1;0\n")
    monkeypatch.setattr(
        markets, "fetch", lambda m, p: good if m == "EURUSD" else b"<html>unavailable</html>"
    )
    before = (root / "raw" / "EURUSD" / "2023.zip").read_bytes()
    markets.download()
    assert (root / "raw" / "EURUSD" / "2023.zip").read_bytes() == before
    lines = [json.loads(x) for x in (root / "sources.jsonl").read_text().splitlines()]
    assert [(x["market"], x["period"], x["rows"]) for x in lines] == [("EURUSD", "2025", 1)]
    assert not (root / "raw" / "XAUUSD" / "2025.zip").exists()


def minutes(start: datetime, n: int, busy: int) -> pl.DataFrame:
    """`n` narrow minutes; each day, the one `busy` minutes after its start is ten times wider."""
    t = [start + timedelta(minutes=i) for i in range(n)]
    wide = [0.01 if i % 1440 == busy else 0.001 for i in range(n)]
    return pl.DataFrame({"open_time": t, "range": wide}).select(
        "open_time",
        time=pl.col("open_time").dt.offset_by("1m"),
        open=pl.lit(1.0),
        high=1 + pl.col("range"),
        low=pl.lit(1.0),
        close=1 + pl.int_range(pl.len()) % 2 * 1e-4,
        symbol=pl.lit("EURUSD"),
    )


def test_the_clock_check_catches_an_hour_of_error():
    start = datetime(2023, 7, 10, tzinfo=UTC)  # in summer 08:30 New York is 12:30 UTC
    right = minutes(start, 5 * 1440, busy=12 * 60 + 30)
    wrong = minutes(start, 5 * 1440, busy=13 * 60 + 30)
    assert markets.structure(right)["clock"].to_list() == [True]
    assert markets.structure(wrong)["clock"].to_list() == [False]


def test_structure_counts_misprints_and_impossible_bars():
    bars = minutes(datetime(2023, 7, 10, tzinfo=UTC), 1440, busy=0)
    i = pl.int_range(pl.len())
    bars = bars.with_columns(
        close=pl.when(i == 500).then(2.0).otherwise("close"),
        high=pl.when(i == 500).then(2.0).when(i == 700).then(0.9).otherwise("high"),
    )
    row = markets.structure(bars).row(0, named=True)
    assert (row["undone"], row["bad"], row["frozen"]) == (1, 1, 0)


def test_agreement_with_an_official_series_uses_the_last_price_of_the_hour():
    bars = minutes(datetime(2023, 7, 10, tzinfo=UTC), 2 * 1440, busy=0)
    fred = pl.DataFrame({"date": [date(2023, 7, 10), date(2023, 7, 11)], "value": [1.0, 1.1]})
    got = markets.against_fred(bars, fred, markets.NY, (12, 0))
    assert (got["days"], got["over_1pct"]) == (2, 1)


def test_spreads_use_one_quote_a_minute():
    ticks = pl.DataFrame(
        {
            "stamp": ["20231002 100000000", "20231002 100030000", "20231002 100100000"],
            "bid": ["1", "0.9999", "0.9998"],
            "ask": ["3", "1.0001", "1.0002"],
        }
    )
    got = markets.spread(ticks)
    assert (got["minutes"], got["median_bp"]) == (2, 3.0)
