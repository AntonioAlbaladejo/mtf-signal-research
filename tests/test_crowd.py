from datetime import UTC, datetime, timedelta

import numpy as np
import polars as pl

from src import crowd as c
from src import positioning
from src.paper import HOUR, UTC_MS

T0 = datetime(2026, 12, 1, tzinfo=UTC)
AT = datetime(2026, 12, 1, 11, 55, tzinfo=UTC)


def record(hour, seen=None, filled=None, first=0.0, **more):
    symbols = sorted({*(seen or {}), *(filled or {})}) or ["X"]
    return {"hour": hour.isoformat(), "first_question": first, "month": "2026-12",
            "symbols": symbols, "seen": seen or {}, "filled": filled or {},
            "signals": {}} | more  # fmt: skip


def test_the_stamp_of_an_hour_is_five_minutes_before_its_close():
    assert c.due(AT) == AT
    assert c.due(AT + timedelta(minutes=40)) == AT  # a late start records the hour that has closed
    assert c.due(AT - timedelta(seconds=30)) == AT  # an early one waits
    assert c.due(AT - timedelta(minutes=2)) == AT - HOUR


def test_the_delay_is_between_the_last_empty_answer_and_the_first_full_one():
    t = [AT]

    def sleep(seconds):
        t[0] += timedelta(seconds=seconds)

    def ask(symbol):
        published = {"fast": 0, "slow": 12, "never": 1e9}[symbol]
        return 1.5 if (t[0] - AT).total_seconds() >= published else None

    seen = c.watch(["fast", "slow", "never"], AT, ask, lambda: t[0], sleep)
    assert seen["fast"] == {"ratio": 1.5, "after": None, "by": 0.0}
    assert seen["slow"] == {"ratio": 1.5, "after": 10.0, "by": 15.0}
    assert "never" not in seen
    assert (t[0] - AT).total_seconds() == c.LIMIT


def test_a_ratio_seen_live_prevails_over_one_filled_later():
    log = [
        record(T0, seen={"X": {"ratio": 2.0, "after": None, "by": 1.0}}),
        record(T0 + 3 * HOUR, filled={"X": {"from": T0.isoformat(), "ratios": [9.0, 3.0, None]}}),
    ]
    rows = c.table(log)
    assert rows["ratio"].to_list() == [2.0, 3.0]
    assert rows["time"].to_list() == [T0, T0 + HOUR]


def test_only_the_missing_hours_are_filled_with_the_ratio_stamped_before_them(monkeypatch):
    asked = []

    def ratios(symbol, start, end):
        asked.append((start, end))
        return {start + i * c.STEP: float(i) for i in range((end - start) // c.STEP + 1)}

    monkeypatch.setattr(c, "ratios", ratios)
    hour = T0 + 5 * HOUR
    have = [hour - i * HOUR for i in range(c.MONTH) if i not in (1, 3)]
    rows = pl.DataFrame({"symbol": "X", "time": have, "ratio": 1.0}).with_columns(
        pl.col("time").cast(UTC_MS)
    )
    out = c.fill(rows, "X", hour, hour)
    assert asked == [(hour - 3 * HOUR - c.STEP, hour - HOUR - c.STEP)]
    assert out == {"from": (hour - 3 * HOUR).isoformat(), "ratios": [0.0, None, 24.0]}
    full = pl.concat([rows, c.table([record(hour, filled={"X": out})])])
    assert c.fill(full, "X", hour, hour) is None


def test_the_signal_is_the_one_of_h18():
    n, rng = 1500, np.random.default_rng(3)
    ratio = np.exp(np.cumsum(rng.normal(0, 0.03, n)))
    times = [T0 + i * HOUR for i in range(n)]
    noise = {k: rng.lognormal(0, 0.1, n) for k in
             ("close", "open_interest_metrics", "bid_5_bookDepth", "ask_5_bookDepth")}  # fmt: skip
    bars = pl.DataFrame({"time": times, "accounts_ratio_metrics": ratio, **noise})
    expected = positioning.signals(bars)["crowd"]
    rows = pl.DataFrame({"symbol": "X", "time": times, "ratio": ratio}).with_columns(
        pl.col("time").cast(UTC_MS)
    )
    hours = range(c.MONTH, n, 7)
    got = [c.signal(rows, "X", times[i])["side"] for i in hours]
    assert got == [expected[i] for i in hours]
    assert {1, 0, None} <= set(got) or {-1, 0, None} <= set(got)


def test_late_starts_do_not_count_as_delays():
    x = {"ratio": 1.0, "after": 5.0, "by": 10.0}
    late = {"ratio": 1.0, "after": None, "by": 1800.0}
    log = [record(T0, seen={"X": x}), record(T0 + 2 * HOUR, seen={"X": late}, first=1799.0)]
    s = c.status(log)
    assert s["timed"] == 1 and s["seconds_late"]["p100"] == 10.0
    assert s["hours_missed"] == 1 and s["within_five_minutes"] == 1.0
