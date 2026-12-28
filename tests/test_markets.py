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
        # New York 18:58 and 18:59 are 23:58 and 23:59 UTC: the second bar closes at the end
        rows = "20230217 185800;1;1;1;1;0\n20230217 185900;2;2;2;2;0\n"
        damaged = "20230301 100000;3;3;3;3;0\n"
        (folder / "2023.zip").write_bytes(published(rows + damaged + "20230801 100000;4;4;4;4;0\n"))
    markets.build()
    return tmp_path


def test_scan_never_serves_the_holdout_or_the_damaged_months(root):
    assert markets.scan().collect()["close"].to_list() == [1.0, 1.0]
    assert markets.scan(["EURUSD"]).collect()["time"].max() < markets.RESEARCH_END


def test_the_holdout_opens_once_per_family_and_is_counted_apart(root):
    registry.unseal("H20", "crypto access")
    opened = markets.scan(["EURUSD"], unseal_for="H20.a").collect()
    assert opened["close"].to_list() == [1.0, 4.0]
    with pytest.raises(PermissionError, match="markets"):
        markets.scan(["XAUUSD"], unseal_for="H20.b")
    assert [r["config"]["sample"] for r in registry.records()] == ["crypto", "markets"]


def test_rejected_markets_are_refused_before_anything_is_logged(root):
    with pytest.raises(ValueError, match="WTIUSD"):
        markets.scan(["WTIUSD"], unseal_for="H20")
    assert registry.records() == []


@pytest.mark.parametrize(
    ("stamp", "opened"),
    [
        ("20180110 083000", datetime(2018, 1, 10, 13, 30, tzinfo=UTC)),  # winter
        ("20180711 083000", datetime(2018, 7, 11, 12, 30, tzinfo=UTC)),  # summer
        ("20180314 083000", datetime(2018, 3, 14, 12, 30, tzinfo=UTC)),  # only New York changed
        ("20230110 083000", datetime(2023, 1, 10, 13, 30, tzinfo=UTC)),
        ("20230711 083000", datetime(2023, 7, 11, 12, 30, tzinfo=UTC)),
        ("20230315 083000", datetime(2023, 3, 15, 13, 30, tzinfo=UTC)),  # stamps follow London
    ],
)
def test_stamps_become_utc_and_bars_are_indexed_by_close(stamp, opened):
    bars = markets.to_utc(markets.parse(published(f"{stamp};1.5   ;2;1;1.5;0\n")))
    assert bars["open_time"].to_list() == [opened]
    assert bars["time"].to_list() == [opened + timedelta(minutes=1)]
    assert bars["open"].to_list() == [1.5]


def test_a_minute_with_two_different_bars_is_refused(root):
    (root / "raw" / "EURUSD" / "2025.zip").write_bytes(published("20230801 100000;5;5;5;5;0\n"))
    with pytest.raises(ValueError, match="EURUSD"):
        markets.build()


def test_only_a_spike_beyond_both_neighbours_is_a_misprint():
    bars = minutes(datetime(2023, 7, 10, tzinfo=UTC), 40)
    i = pl.int_range(pl.len())
    bars = bars.with_columns(
        high=pl.when(i == 5).then(39.8).when(i >= 20).then(1.5).otherwise("high"),
        low=pl.when(i == 10).then(0.5).when(i >= 20).then(1.4).otherwise("low"),
    )  # from bar 20 the price has moved for good, and the first and last bars lack a neighbour
    wrong = bars.select(markets.misprint()).to_series()
    assert wrong.arg_true().to_list() == [5, 10]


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


def minutes(start: datetime, n: int) -> pl.DataFrame:
    return pl.DataFrame({"open_time": [start + timedelta(minutes=i) for i in range(n)]}).select(
        "open_time",
        time=pl.col("open_time").dt.offset_by("1m"),
        open=pl.lit(1.0),
        high=pl.lit(1.01),
        low=pl.lit(1.0),
        close=1 + pl.int_range(pl.len()) % 2 * 1e-4,
        symbol=pl.lit("EURUSD"),
    )


def test_structure_checks_the_weekly_opening_in_new_york_time():
    friday = minutes(datetime(2023, 7, 7, 12, tzinfo=UTC), 60)
    right = minutes(datetime(2023, 7, 9, 21, tzinfo=UTC), 60)  # Sunday 17:00 in summer
    late = right.with_columns(pl.col("open_time", "time").dt.offset_by("1h"))
    for sunday, expected in ((right, 1), (late, 0)):
        row = markets.structure(pl.concat([friday, sunday])).row(0, named=True)
        assert (row["weeks"], row["at_17h"]) == (1, expected)


def test_structure_counts_misprints_impossible_bars_and_holes():
    bars = minutes(datetime(2023, 7, 10, 7, tzinfo=UTC), 2 * 1440)  # from 03:00 New York
    i = pl.int_range(pl.len())
    bars = bars.with_columns(
        close=pl.when(i == 500).then(2.0).otherwise("close"),
        high=pl.when(i == 500).then(2.0).when(i == 700).then(0.9).otherwise("high"),
    )
    row = markets.structure(bars).row(0, named=True)
    assert (row["undone"], row["bad"], row["sessions"], row["holes"]) == (1, 1, 2, 0)
    assert markets.structure(bars.filter(~i.is_between(100, 130)))["holes"].to_list() == [1]
    assert markets.structure(bars.filter(~i.is_between(100, 129)))["holes"].to_list() == [0]


def test_agreement_with_an_official_series_uses_the_last_price_of_the_hour():
    bars = minutes(datetime(2023, 7, 10, tzinfo=UTC), 2 * 1440)
    daily = pl.DataFrame({"date": [date(2023, 7, 10), date(2023, 7, 11)], "value": [1.0, 1.1]})
    got = markets.against_official(bars, daily, markets.NY, (12, 0))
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


def test_every_research_market_has_a_cost():
    assert markets.round_trip("EURUSD") == pytest.approx(1.65e-4)
    assert all(markets.round_trip(m) > 0 and markets.FINANCING[m] > 0 for m in markets.RESEARCH)


def test_trading_days_end_at_17h_in_new_york_across_the_clock_change():
    # Friday 8 March 2013 to Tuesday 12 March; the clocks changed on Sunday 10 March
    start = datetime(2013, 3, 8, 12, tzinfo=UTC)
    opened = [start + timedelta(minutes=i) for i in range(4 * 1440)]
    closed = (datetime(2013, 3, 8, 22, tzinfo=UTC), datetime(2013, 3, 10, 21, tzinfo=UTC))
    opened = [t for t in opened if not closed[0] <= t < closed[1]]
    price = [float(i) for i in range(len(opened))]
    m1 = pl.DataFrame({"symbol": "EURUSD", "open_time": opened, "open": price, "high": price,
                       "low": price, "close": price})  # fmt: skip
    h1, h4, d1 = markets.bars(m1.lazy())
    assert d1["time"].to_list()[:3] == [
        datetime(2013, 3, 8, 22, tzinfo=UTC),  # 17:00 in winter
        datetime(2013, 3, 11, 21, tzinfo=UTC),  # 17:00 in summer
        datetime(2013, 3, 12, 21, tzinfo=UTC),
    ]
    assert d1["close"][0] == 599 and d1["open"][1] == 600
    assert h1["day"].unique().sort().dt.weekday().to_list() == [5, 1, 2]
    assert h1["week"].n_unique() == 2 and h1["hour"][0] == 7
    assert h4["time"].to_list()[:2] == [start + timedelta(hours=h) for h in (2, 6)]
    for longer in (h4, d1):  # every hour belongs to a bar that closes no earlier than it does
        joined = h1.sort("open_time").join_asof(longer.sort("open_time"), on="open_time")
        assert (joined["time"] <= joined["time_right"]).all()


def test_spreads_at_the_fixings_follow_the_local_clock_and_ignore_swapped_quotes():
    # 14:15 in Frankfurt is 08:15 in New York in winter, the source's clock before 2019
    ticks = pl.DataFrame(
        {
            "stamp": ["20180110 081200000", "20180110 081559000", "20180110 082000000"],
            "bid": ["1.0", "1.0002", "1.0"],
            "ask": ["1.0001", "1.0", "1.0009"],
            "volume": ["0", "0", "0"],
        }
    )
    got = markets.spread_at(ticks)
    rows = {(r["fix"], r["side"]): r for r in got.to_dicts()}
    assert set(rows) == {("1415 Frankfurt", "before"), ("1415 Frankfurt", "after")}
    assert rows["1415 Frankfurt", "before"]["mean_bp"] == pytest.approx(1.0, rel=1e-3)
    assert rows["1415 Frankfurt", "after"]["mean_bp"] == pytest.approx(2.0, rel=1e-3)
    assert rows["1415 Frankfurt", "after"]["swapped"] == pytest.approx(1 / 3)


def test_a_series_is_never_served_while_it_holds_another_market(root, monkeypatch):
    monkeypatch.setattr(markets, "FIRST", {"EURUSD": 2020, "GRXEUR": 2020})
    monkeypatch.setattr(markets, "RESEARCH", ["EURUSD", "GRXEUR"])
    stamps = ["20200612 120000", "20200615 020000", "20231201 155900", "20231203 180300"]
    rows = "".join(f"{t};{i};{i};{i};{i};0\n" for i, t in enumerate(stamps, 1))
    for market in markets.FIRST:
        folder = root / "raw" / market
        folder.mkdir(exist_ok=True)
        (folder / "2020.zip").write_bytes(published(rows))
    (root / "raw" / "EURUSD" / "2023.zip").unlink()
    markets.build()
    for names in (["GRXEUR"], None):  # read alone or with the others
        served = markets.scan(names).filter(pl.col("symbol") == "GRXEUR").collect()
        assert served["close"].to_list() == [1.0]
    other = markets.scan(["EURUSD"]).collect()
    assert other["close"].to_list() == [1.0, 2.0]
    opened = markets.scan(["GRXEUR"], unseal_for="H20").collect()
    assert opened["close"].to_list() == [1.0, 4.0]


def test_identity_finds_a_change_of_market_and_reads_no_change_in_the_holdout():
    days = [date(2020, 6, 11), date(2020, 6, 12), date(2020, 6, 15), date(2024, 1, 2)]
    days += [date(2024, 1, 3)]
    opened = [datetime(d.year, d.month, d.day, 12, tzinfo=UTC) for d in days]
    price = pl.Series([11900.0, 12000.0, 3100.0, 16000.0, 9000.0])
    bars = pl.DataFrame({"symbol": "GRXEUR", "open_time": opened, "time": opened, "low": price,
                         "high": price, "close": price})  # fmt: skip
    got = markets.identity(bars)
    assert (got["outside"], got["first_outside"]) == (1, date(2020, 6, 15))
    assert (got["jumps"], got["jump_days"]) == (1, "2020-06-15")  # not the one of 2024


def test_every_market_has_limits_that_tell_the_two_european_indices_apart():
    assert set(markets.LEVELS) == set(markets.FIRST)
    assert markets.LEVELS["GRXEUR"][0] > 4600  # the highest price the other index had until 2023


def test_the_lunch_break_of_hong_kong_is_not_a_hole():
    start = datetime(2015, 7, 6, 1, 15, tzinfo=UTC)  # Monday, 09:15 in Hong Kong
    bars = minutes(start, 480).with_columns(symbol=pl.lit("HKXHKD"))
    i = pl.int_range(pl.len())  # noon is minute 165 and 13:00 minute 225
    lunch = i.is_between(165, 224)
    assert markets.structure(bars.filter(~lunch))["holes"].to_list() == [0]
    late = lunch | i.is_between(225, 290)  # back at 14:06
    assert markets.structure(bars.filter(~late))["holes"].to_list() == [1]
    early = lunch | i.is_between(130, 164)
    assert markets.structure(bars.filter(~early))["holes"].to_list() == [1]


def test_the_spread_at_the_close_follows_the_clock_of_the_exchange():
    # 17:30 in Paris is 11:30 in New York, the source's clock before 2019
    ticks = pl.DataFrame(
        {
            "stamp": ["20180110 112700000", "20180110 113100000", "20180110 120000000"],
            "bid": ["1.0", "1.0", "1.0"],
            "ask": ["1.0001", "1.0002", "1.0009"],
            "volume": ["0", "0", "0"],
        }
    )
    zone, _, end = markets.HOURS["FRXEUR"]
    got = {
        r["side"]: r["mean_bp"] for r in markets.spread_at(ticks, {"close": (zone, end)}).to_dicts()
    }
    assert got == {"before": pytest.approx(1.0, rel=1e-3), "after": pytest.approx(2.0, rel=1e-3)}
