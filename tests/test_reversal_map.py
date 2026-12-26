from datetime import UTC, date, datetime, timedelta

import numpy as np
import polars as pl
import pytest

from src import reversal as R
from src import reversal_map as M
from tests.test_reversal import noise

T0 = datetime(2010, 1, 4, tzinfo=UTC)


def at(*days: float) -> pl.Series:
    return pl.Series([T0 + timedelta(days=d) for d in days], dtype=pl.Datetime("ms", "UTC"))


@pytest.mark.parametrize("direction", [1, -1])
def test_random_entries_keep_the_limits_in_atr_and_the_context(direction):
    found = pl.DataFrame(
        {"signal": [0], "style": "day", "direction": direction, "price": 100.0, "atr": 2.0,
         "stop": 100.0 - direction, "end": 100.0 + 3 * direction, "start": 90.0, "bottom": 98.0}
    ).cast({"signal": pl.UInt32})  # fmt: skip
    n = 200
    pool = pl.DataFrame(
        {"style": ["day", "swing"] * n, "symbol": "EURUSD", "time": at(*range(2 * n)),
         "direction": [direction, direction, -direction, direction] * (n // 2),
         "price": 50.0, "atr": 1.0}
    )  # fmt: skip
    got = M.matched(found, pool)
    assert got.height == M.CONTROLS and got["time"].n_unique() == M.CONTROLS
    assert set(got["style"]) == {"day"} and set(got["direction"]) == {direction}
    first = got.row(0, named=True)
    assert first["stop"] == 50 - direction / 2 and first["end"] == 50 + 1.5 * direction
    assert first["start"] == 45 and first["bottom"] == 49


def test_random_entries_come_only_while_an_idea_is_alive():
    m1 = noise(420, "EURUSD")
    f = R.frames(m1)
    _, _, moments = R.detect(f, "EURUSD")
    b, s = R.arrays(f["1d"]), R.arrays(f["5m"])
    pivots = R.swings(b["high"], b["low"], b["atr"], R.K)
    alive = R.ideas(b, pivots)
    longs = moments.filter(style="day", direction=1)
    level = longs.filter(step="level")["time"].dt.epoch("ms").to_numpy()
    large = np.searchsorted(b["time"], level, "right") - 1
    assert len(set(large)) == len(large) > 10 and all(alive[j] is not None for j in large)
    assert set(level) <= set(s["time"])
    # every signal passed the steps before it, in order
    signals = longs.filter(step="signals")["time"]
    assert len(signals) > 5
    for step in ("turns", "retraced", "crossed"):
        assert longs.filter(step=step).height >= len(signals)
    assert signals.is_in(longs.filter(step="crossed")["time"].implode()).any()


def test_common_signs_keep_how_two_markets_move_together():
    a, b = noise(5, seed=1), noise(5, seed=2)[1440:]

    def together(x, y):
        r = [m.select("open_time", r=pl.col("close").log().diff()) for m in (x, y)]
        both = r[0].join(r[1], on="open_time").drop_nulls()
        return both.select("open_time", same=(pl.col("r") * pl.col("r_right")) > 0)

    before = together(a, b)
    after = together(*(R.signless(x, 7, common=True) for x in (a, b)))
    both = before.join(after, on="open_time")
    assert both.height > 5000 and both["same"].equals(both["same_right"], null_equal=True)


def test_financing_by_leg(monkeypatch):
    nights = at(*(k + 0.5 for k in range(10)))
    due = pl.DataFrame({"symbol": "EURUSD", "time": nights, "rate": 0.0002, "markup": 0.0001})
    monkeypatch.setattr(M, "settlements", lambda: due)
    monkeypatch.setattr(M.markets, "round_trip", lambda m: 0.001)
    monkeypatch.setattr(M, "crypto_costs", dict)
    trades = pl.DataFrame(
        {"symbol": "EURUSD", "direction": [1, -1], "risk": 0.01, "whole": 1.0, "parts": 1.0,
         "time": at(0, 0), "half_at": at(1, 1), "far_at": at(2, 2), "trail_at": at(5, 5)}
    )  # fmt: skip
    got = M.net(trades)
    # a long pays 3 bp a night and a short is paid 1 bp; 1, 2 and 5 nights with 1/2, 1/4 and 1/4
    assert got["financing_whole"].to_list() == pytest.approx([0.03, -0.01])
    assert got["financing_parts"].to_list() == pytest.approx([0.03 * 2.25, -0.01 * 2.25])
    assert got["net_whole"].to_list() == pytest.approx([1 - 0.1 - 0.03, 1 - 0.1 + 0.01])


def test_a_pair_pays_the_second_currency_and_earns_the_first(monkeypatch):
    rate = lambda r: pl.DataFrame({"date": [date(2000, 1, 1)], "rate": [r]})  # noqa: E731
    known = {c: rate(0.0) for c in ("GBP", "CAD", "CHF", "NZD", "AUD", "JPY")}
    monkeypatch.setattr(M.premia, "_raw", dict)
    monkeypatch.setattr(M.bonds, "_raw", dict)
    monkeypatch.setattr(
        M.premia, "rates", lambda *_: known | {"USD": rate(0.05), "EUR": rate(0.02)}
    )
    coin = {"symbol": ["BTCUSDT"], "time": at(0), "funding_rate": [0.0001]}
    monkeypatch.setattr(M, "scan", lambda kind, names: pl.LazyFrame(coin))
    monkeypatch.setattr(M.pl, "read_parquet", lambda path: pl.DataFrame({"symbol": ["BTCUSDT"]}))
    due = M.settlements().group_by("symbol").agg(pl.col("rate", "markup").mean() * 365)
    due = {s: (a, b) for s, a, b in due.iter_rows()}
    assert due["EURUSD"] == pytest.approx((0.03, 0.01))
    assert due["XAUUSD"] == pytest.approx((0.05, 0.015))
    assert due["GRXEUR"] == pytest.approx((0.02, 0.015))


def panel(edge: float, seed: int) -> tuple[pl.DataFrame, pl.DataFrame]:
    rng, n = np.random.default_rng(seed), 1200
    day = np.sort(rng.integers(0, 1400, n)).tolist()
    signals = pl.DataFrame(
        {"style": "day", "symbol": "XAUUSD", "group": "gold", "time": at(*day),
         "whole": rng.normal(edge, 1, n), "base_whole": 0.0, "base_parts": 0.0}
    ).with_columns(parts="whole")  # fmt: skip
    every = [signals.with_columns(group=pl.lit(g)) for _, g in M.CELLS[:-1]]
    every.append(signals.with_columns(style=pl.lit("swing")))
    steps = [
        signals.with_columns(step=pl.lit(s), direction=1, whole=pl.col("whole") - edge + k * edge)
        for k, s in enumerate(M.STEPS)
    ]
    return pl.concat(every), pl.concat(steps)


def test_an_edge_is_found_and_its_absence_is_not():
    cells = M.evaluate(*panel(0.3, 1), reps=2000)
    assert len(cells) == len(M.CELLS) * len(M.QUESTIONS) + len(M.STEPS) - 1
    for c in cells:
        found = c["question"] != "parts_whole"
        assert c["discovery"] == found, c
        assert c["effect"] == pytest.approx(0.3 if found else 0, abs=0.1)
    assert not any(c["discovery"] for c in M.evaluate(*panel(0.0, 3), reps=2000))
