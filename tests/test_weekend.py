from datetime import UTC, date, datetime, timedelta

import numpy as np
import polars as pl
import pytest

from src import weekend


def utc(*a):
    return datetime(*a, tzinfo=UTC)


def test_closures_follow_daylight_saving_and_holidays():
    got = {c["ref"]: c for c in weekend.closures(date(2026, 2, 27), date(2026, 11, 28))}
    # winter time on Friday, summer time on Sunday
    assert got[utc(2026, 3, 7, 1)]["exit"] == utc(2026, 3, 9, 1)
    # Good Friday: from Thursday to Sunday; Memorial Day: from Friday to Monday
    assert got[utc(2026, 4, 3, 0)]["signal"] == utc(2026, 4, 5, 20)
    assert got[utc(2026, 5, 23, 0)]["entry"] == utc(2026, 5, 25, 21)
    # Thanksgiving is one day long and is not a closure; the Friday after it ends early
    assert utc(2026, 11, 26, 1) not in got
    assert got[utc(2026, 11, 27, 22)]["signal"] == utc(2026, 11, 29, 21)
    for c in got.values():
        assert c["ref"] < c["signal"] < c["entry"] < c["exit"]


def test_the_seal_begins_at_the_first_reserved_close():
    closes = [c["ref"] for c in weekend.closures(date(2026, 9, 25), date(2026, 10, 2))]
    assert closes == [utc(2026, 9, 26, 0), weekend.HOLDOUT_START]


def test_load_hides_the_reserved_dates_and_opens_them_once(tmp_path, monkeypatch):
    out = tmp_path / "x"
    times = [weekend.HOLDOUT_START - timedelta(minutes=5), weekend.HOLDOUT_START]
    schema = {"symbol": pl.String, "time": pl.Datetime("ms", "UTC")}
    df = pl.DataFrame({"symbol": ["AUSDT"] * 2, "time": times}, schema)
    coin = pl.DataFrame({"symbol": ["AUSDT"], "time": [utc(2021, 5, 1)]}, schema)
    for d in (weekend.BARS, weekend.MARK, weekend.FUNDING):
        (out / d / "AUSDT").mkdir(parents=True)
        df.write_parquet(out / d / "AUSDT" / "2026-10.parquet")
        coin.write_parquet(out / d / "AUSDT" / "2021-05.parquet")  # the same ticker, a coin
    df.write_parquet(out / "hyperliquid.parquet")
    stock = {"symbol": "AUSDT", "onboardDate": int(utc(2026, 9, 1).timestamp() * 1000)}
    (out / "binance.json").write_text(weekend.json.dumps({"stocks": [stock]}))
    (out / "manifest.json").write_text("{}")
    digest = weekend.hashlib.sha256(b"{}").hexdigest()
    monkeypatch.setattr(weekend, "ROOT", tmp_path)
    monkeypatch.setattr(weekend, "FROZEN", ("x", digest))
    monkeypatch.setattr("src.registry.TRIALS", tmp_path / "trials.jsonl")
    for lf in weekend.load().values():
        assert lf.collect()["time"].to_list() == times[:1]
        assert lf.collect()["symbol"].to_list() == ["A"]
    assert weekend.load(unseal_for="H99")["bars"].collect().height == 2
    with pytest.raises(PermissionError):
        weekend.load(unseal_for="H99.b")
    monkeypatch.setattr(weekend, "FROZEN", ("x", "0"))
    with pytest.raises(ValueError):
        weekend.load()


def bars_of(prices: dict[datetime, float], symbol: str) -> pl.DataFrame:
    """Bars by close, each with one unit traded at its price."""
    return pl.DataFrame(
        {"symbol": symbol, "time": list(prices), "volume": 1.0, "quote_volume": prices.values()},
        schema_overrides={"time": pl.Datetime("ms", "UTC")},
    )


def test_panel_takes_the_five_minutes_before_a_signal_and_after_a_trade():
    c = weekend.closures(date(2026, 8, 7), date(2026, 8, 7))[0]
    five = timedelta(minutes=5)
    prices = {}
    for i, k in enumerate(("ref", "signal", "entry", "exit")):
        prices |= {c[k]: 10.0 * i + 1, c[k] + five: 10.0 * i + 2}
    late = {t: p for t, p in prices.items() if t != c["exit"] + five}
    late[c["exit"] + 4 * five] = 99.0  # nothing traded at the exit: it waits
    del late[c["entry"] + five]  # nor at the entry
    late[c["entry"] + 3 * five] = 77.0
    absent = {t: p for t, p in prices.items() if t != c["signal"]}
    bars = pl.concat([bars_of(prices, "A"), bars_of(late, "B"), bars_of(absent, "C")])
    names = pl.DataFrame({"symbol": ["A", "B", "C", "D"], "since": [c["ref"]] * 4})
    names = names.with_columns(pl.col("since").dt.cast_time_unit("ms"))
    got = weekend.panel(bars.lazy(), names, [c])
    columns = ["symbol", "p_ref", "p_signal", "p_entry", "p_exit"]
    assert got.select(columns).rows() == [("A", 1, 11, 22, 32), ("B", 1, 11, 77, 99)]
    # listed after the close: not held
    names = names.with_columns(pl.col("since") + five)
    assert weekend.panel(bars.lazy(), names, [c]).height == 0


def test_positions_are_capped_neutral_and_blind_to_later_prices():
    ref = np.full(11, 100.0)
    signal = 100 * np.exp(np.r_[np.linspace(-0.02, 0.02, 10), 0.5])
    w = weekend.positions(ref, signal)
    assert w.sum() == pytest.approx(0) and np.abs(w).sum() == pytest.approx(1)
    assert w[-1] == w.min() and w[0] == w.max()
    assert w == pytest.approx(weekend.positions(ref, np.r_[signal[:-1], 1e4]))  # the cap
    assert not weekend.positions(ref[:9], signal[:9]).any()


def test_altering_what_follows_the_signal_leaves_positions_unchanged():
    c = weekend.closures(date(2026, 8, 7), date(2026, 8, 7))[0]
    start, rng = c["ref"] - timedelta(hours=1), np.random.default_rng(0)
    times = [start + timedelta(minutes=5 * i) for i in range(800)]
    names = [f"S{i}" for i in range(12)]
    bars = pl.concat([bars_of(dict(zip(times, rng.uniform(90, 110, 800), strict=True)), n)
                      for n in names])  # fmt: skip
    since = pl.DataFrame({"symbol": names, "since": [start] * 12})
    since = since.with_columns(pl.col("since").dt.cast_time_unit("ms"))

    def held(b):
        p = weekend.panel(b.lazy(), since, [c])
        return weekend.positions(p["p_ref"].to_numpy(), p["p_signal"].to_numpy())

    late = pl.when(pl.col("time") > c["signal"]).then(7.0).otherwise(1.0)
    changed = bars.with_columns(quote_volume=pl.col("quote_volume") * late)
    assert (held(bars) == held(changed)).all()


def test_fill_walks_the_book():
    book = [{"px": "101", "sz": "10"}, {"px": "102", "sz": "10"}]
    assert weekend.fill(book, 100.0, 1010) == pytest.approx(100)
    assert weekend.fill(book, 100.0, 2030) == pytest.approx((1010 * 100 + 1020 * 200) / 2030)
    assert weekend.fill(book, 100.0, 5000) is None


def test_books_give_a_middle_price_and_the_highest_cost_to_what_does_not_fit():
    c = weekend.closures(date(2026, 1, 16), date(2026, 1, 16))[0]
    assert c["exit"] == utc(2026, 1, 20, 2)  # Monday is a holiday
    books = [
        (name, c[k] + timedelta(minutes=m), [{"px": "99", "sz": size}], [{"px": "101", "sz": size}])
        for name, size in (("A", "1000"), ("B", "1"))
        for k in ("signal", "entry", "exit")
        for m in (0, 4, 5)
    ]
    schema = {"symbol": pl.String, "time": pl.Datetime("ms", "UTC")}
    df = pl.DataFrame(books, schema=[*schema, "bids", "asks"], orient="row").cast(schema)
    p = weekend.pictures(df)
    assert p.filter(symbol="A")["cost"].to_list() == pytest.approx([100.0] * 9)
    assert p.filter(symbol="B")["cost"].null_count() == 9
    assert weekend.slippage(p, [c])["cost"].to_list() == pytest.approx([100.0, 100.0])
    # 21:00 to 21:05 is one bar, that of 21:05; the picture of 21:05 belongs to the next
    bars = weekend.middles(p).collect().filter(symbol="A")
    assert c["signal"] + timedelta(minutes=5) in bars["time"].to_list()
    assert bars["quote_volume"].to_list() == pytest.approx([100.0] * 6)


def test_the_books_asked_for_end_before_each_signal_and_before_the_seal():
    for c in weekend.closures(date(2025, 12, 19), date(2026, 9, 25)):
        w = weekend.windows(c)
        assert w["signal"] + timedelta(minutes=5) == c["signal"]
        assert w["ref"] + timedelta(minutes=5) == c["ref"]
        assert w["closed"].astimezone(weekend.NY).strftime("%H:%M") == "19:55"
        assert max(w.values()) + timedelta(minutes=5) < weekend.HOLDOUT_START
