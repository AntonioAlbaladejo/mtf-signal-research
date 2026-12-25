import http.client
import io
import random
import zipfile
from datetime import UTC, date, datetime, timedelta

import polars as pl
import pytest

from src import data, liquidity

T0 = datetime(2024, 1, 1, tzinfo=UTC)
METRICS_HEADER = "create_time,symbol," + ",".join(liquidity.METRICS)


def zipped(text: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("x.csv", text)
    return buf.getvalue()


def test_metrics_are_sorted_deduplicated_and_served_one_interval_late():
    rows = [
        "2024-01-01 00:05:00,BTCUSDT,20,200,1,1,1,1",
        "2024-01-01 00:00:00,BTCUSDT,10,100,1,1,1,",
        "2024-01-01 00:00:00,BTCUSDT,10,100,1,1,1,",
    ]
    df = liquidity.parse("metrics", "BTCUSDT", zipped("\n".join([METRICS_HEADER, *rows])))
    assert df["time"].to_list() == [T0 + timedelta(minutes=5), T0 + timedelta(minutes=10)]
    assert df["open_interest"].to_list() == [10, 20]
    assert df["taker_ratio"].to_list() == [None, 1]


@pytest.mark.parametrize("bands", [["-1", "1"], ["-1.00", "-0.20", "0.20", "1.00"]])
def test_depth_has_one_schema_with_and_without_the_narrow_band(bands):
    # The bid is worth 99 per unit and the ask 101, so the snapshot was taken around 100.
    rows = [f"2024-01-01 00:00:08,{b},2,{198 if b[0] == '-' else 202}" for b in bands]
    text = "\n".join(["timestamp,percentage,depth,notional", *rows])
    df = liquidity.parse("bookDepth", "BTCUSDT", zipped(text))
    assert df.columns == ["time", *liquidity.DEPTH, "price", "symbol"]
    row = df.row(0, named=True)
    assert (row["bid_1"], row["ask_1"], row["price"]) == (198, 202, 100)
    assert row["bid_0.2"] == (198 if len(bands) == 4 else None)
    assert row["time"] == T0 + timedelta(seconds=8)


def test_no_sealed_day_is_ever_requested(tmp_path, monkeypatch):
    asked = []
    monkeypatch.setattr(liquidity, "OUT", tmp_path)
    monkeypatch.setattr(liquidity, "download", lambda path: asked.append(path))
    holdout = data.HOLDOUT_START.date()
    for month in (date(2023, 1, 1), date(2026, 3, 1), holdout):
        liquidity.fetch("bookDepth", "BTCUSDT", month)
    days = [date.fromisoformat(p[-14:-4]) for p in asked]
    assert len(days) == 31 + 31
    assert max(days) == holdout - timedelta(days=1)
    assert not list(tmp_path.rglob("*.parquet"))  # nothing in the archive, nothing written


def test_a_corrupt_download_is_retried_then_refused(monkeypatch):
    class Response:
        status, headers = 200, {"ETag": '"0"'}

        def read(self):
            return b"cut"

    class Connection:
        def __init__(self, *a, **k): ...
        def request(self, *a): ...
        def getresponse(self):
            return Response()

    monkeypatch.setattr(http.client, "HTTPSConnection", Connection)
    monkeypatch.setattr(liquidity.time, "sleep", lambda s: None)
    monkeypatch.setattr(liquidity.CONNECTION, "http", None, raising=False)
    with pytest.raises(OSError, match="MD5"):
        liquidity.download("x.zip")


def snapshots(n: int) -> pl.DataFrame:
    rng = random.Random(1)
    return pl.DataFrame(
        {
            "symbol": "BTCUSDT",
            "time": [T0 + timedelta(seconds=30 * i + rng.randrange(20)) for i in range(n)],
        }
        | {c: [rng.random() for _ in range(n)] for c in liquidity.COLUMNS["bookDepth"]}
    )


def bars(n: int) -> pl.DataFrame:
    return pl.DataFrame(
        {"symbol": "BTCUSDT", "time": [T0 + timedelta(minutes=15 * (i + 1)) for i in range(n)]}
    )


def test_attach_uses_nothing_after_the_close():
    rows, b = snapshots(2000), bars(60)
    expected = liquidity.attach(b, rows, "bookDepth")
    cut = b["time"][30]
    changed = rows.with_columns(
        pl.when(pl.col("time") > cut).then(9.0).otherwise(pl.col(c)).alias(c)
        for c in liquidity.COLUMNS["bookDepth"]
    )
    past = pl.col("time") <= cut
    got = liquidity.attach(b, changed, "bookDepth")
    assert got.filter(past).equals(expected.filter(past))
    assert not got.equals(expected)
    known = rows.filter(pl.col("time") <= cut)["bid_1"][-1]
    assert expected.filter(pl.col("time") == cut)["bid_1_bookDepth"].item() == known


def test_attach_leaves_an_outage_empty():
    hole = pl.col("time").is_between(T0 + timedelta(minutes=40), T0 + timedelta(minutes=70))
    got = liquidity.attach(bars(5), snapshots(200).filter(~hole), "bookDepth")
    assert got["ask_5_bookDepth"].is_null().to_list() == [False, False, True, True, False]


def test_a_broken_book_is_dropped_using_only_closed_minutes():
    minutes = pl.DataFrame(
        {"symbol": "BTCUSDT", "time": [T0 + timedelta(minutes=i) for i in range(4)]}
        | {"close": [100.0, 100.0, 90.0, 90.0]}
    )
    stamps = [30, 90, 110, 130, 900]  # seconds: sound, sound, sound, broken, nothing to check
    depth = snapshots(5).with_columns(
        time=pl.Series([T0 + timedelta(seconds=s) for s in stamps]), price=pl.lit(100.5)
    )
    kept = liquidity.sound(depth, minutes)
    assert kept["time"].to_list() == depth["time"].to_list()[:3]
    assert kept.columns == depth.columns
    # at 110 s the minute that closes at 120 s already trades at 90, and the filter cannot know
    later = minutes.with_columns(
        close=pl.when(pl.col("time") > T0 + timedelta(seconds=110)).then(1.0).otherwise("close")
    )
    early = pl.col("time") <= T0 + timedelta(seconds=110)
    assert liquidity.sound(depth, later).filter(early).equals(kept.filter(early))


def test_a_frozen_side_is_dropped_even_at_the_right_price():
    minutes = pl.DataFrame(
        {"symbol": "BTCUSDT", "time": [T0 + timedelta(minutes=i) for i in range(30)]}
    ).with_columns(close=pl.lit(100.0))
    n = liquidity.FROZEN
    row = pl.int_range(pl.len())
    depth = snapshots(50).with_columns(
        price=pl.lit(100.0), ask_1=pl.when(row.is_between(20, 34)).then(7.0).otherwise("ask_1")
    )
    kept = liquidity.sound(depth, minutes)
    # a freeze is only known once it has lasted, so its first snapshots stay
    lost = range(20 + n - 1, 35)
    assert kept["time"].to_list() == [t for i, t in enumerate(depth["time"]) if i not in lost]


def test_zero_readings_are_missing_not_a_collapse(monkeypatch):
    rows = pl.DataFrame(
        {"symbol": "BTCUSDT", "time": [T0, T0 + timedelta(minutes=5)]}
    ).with_columns(pl.Series(c, [5.0, 0.0]) for c in liquidity.COLUMNS["metrics"])
    monkeypatch.setattr(liquidity, "scan", lambda kind, symbols: rows.lazy())
    assert liquidity.load("metrics", "BTCUSDT")["open_interest"].to_list() == [5.0, None]
