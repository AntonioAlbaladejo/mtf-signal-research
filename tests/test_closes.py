from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import polars as pl
import pytest

from src import closes
from tests.causality import assert_causal

NY = ZoneInfo("America/New_York")


def session(day: date, prices: dict[int, float], base: float = 100.0) -> list[tuple]:
    """Minutes of a New York session, flat at `base` except in the given minutes."""
    close = datetime(day.year, day.month, day.day, 16, tzinfo=NY).astimezone(UTC)
    return [(close - timedelta(minutes=k), prices.get(k, base)) for k in range(390, 0, -1)]


def frame(rows: list[tuple], symbol: str = "SPXUSD") -> pl.DataFrame:
    opened = pl.Series([t for t, _ in rows], dtype=pl.Datetime("us", "UTC"))
    p = [p for _, p in rows]
    return pl.DataFrame(
        {"symbol": symbol, "open_time": opened, "time": opened + timedelta(minutes=1)}
        | dict.fromkeys(["open", "high", "low", "close", "volume"], p)
    )


def weekdays(start: date, n: int) -> list[date]:
    days = (start + timedelta(i) for i in range(2 * n))
    return [d for d in days if d.weekday() < 5][:n]


def walk(n: int = 60, start: date = date(2019, 1, 7)) -> pl.DataFrame:
    rng, rows = np.random.default_rng(1), []
    for d in weekdays(start, n):
        path = 100 * np.exp(np.cumsum(rng.normal(0, 5e-4, 390)))
        rows += session(d, dict(zip(range(390, 0, -1), path.tolist(), strict=True)))
    return frame(rows)


def test_signal_ends_before_the_price_it_trades_at():
    # low 90 and high 110; the bar that opens 6 minutes before the close is the last one seen
    day = {300: 90.0, 200: 110.0, 6: 92.0, 5: 80.0, 4: 95.0, 3: 120.0}
    row = closes.sessions(frame(session(date(2020, 3, 10), day)).lazy(), "SPXUSD").row(
        0, named=True
    )
    assert row["low"] == pytest.approx(0.1)
    assert row["fill"] == 95.0


def test_a_half_day_makes_no_decision():
    rows = [x for x in session(date(2020, 11, 27), {300: 99.0})][:210]
    assert closes.sessions(frame(rows).lazy(), "SPXUSD").is_empty()


def test_no_night_crosses_an_expiry_until_2018():
    days = weekdays(date(2018, 12, 17), 5)
    rows = pl.DataFrame({"symbol": "SPXUSD", "day": days, "low": 0.1, "fill": 100.0})
    out = closes.nights(rows)
    assert out["blocked"].to_list() == [False, False, False, True, True]  # Friday 21
    later = closes.nights(rows.with_columns(day=pl.Series(weekdays(date(2019, 3, 11), 5))))
    assert not later["blocked"].any()


def test_expiry_on_a_holiday_moves_to_the_session_before():
    april = [d for d in weekdays(date(2014, 4, 1), 22) if d != date(2014, 4, 18)]
    assert closes.expiries("FRXEUR", april) == {date(2014, 4, 17)}
    assert closes.expiries("HKXHKD", april) == {april[-2]}


def test_signal_weight_and_volatility_do_not_see_the_future():
    def fn(bars: pl.DataFrame) -> pl.DataFrame:
        rows = closes.positions(closes.nights(closes.sessions(bars.lazy(), "SPXUSD")))
        close = pl.col("day").cast(pl.Datetime("us")).dt.offset_by("15h55m")
        return rows.with_columns(
            time=close.dt.replace_time_zone("America/New_York").dt.convert_time_zone("UTC")
        )

    def known(bars: pl.DataFrame) -> pl.DataFrame:
        # the sessions listed after the cut may change: a decision is compared if its fill exists
        return fn(bars).select("symbol", "time", "low", "vol", "weight")

    bars = walk()
    assert known(bars)["weight"].max() > 0
    assert_causal(known, bars, ["low", "vol", "weight"], cuts=12)
    # just after a signal, before its own fill: neither the size nor the decision may move
    days = bars["time"].dt.convert_time_zone("America/New_York").dt.date()
    cut = pl.Series(bars["time"]).filter(days == days.unique().sort()[40])[-6]
    moved = bars.with_columns(
        pl.when(pl.col("time") > cut).then(pl.col(c) * 1.3).otherwise(c)
        for c in ("open", "high", "low", "close")
    )
    assert known(moved).head(41).equals(known(bars).head(41))


def rows_of(low: dict[str, float], vol: float = 0.01) -> pl.DataFrame:
    return pl.DataFrame(
        {
            "symbol": list(low),
            "low": list(low.values()),
            "day": date(2020, 1, 6),
            "vol": vol,
            "blocked": False,
        }
    )


def test_a_group_is_one_bet_and_leverage_is_capped():
    got = closes.positions(rows_of({"UKXGBP": 0.1, "FRXEUR": 0.19, "GRXEUR": 0.2, "JPXJPY": 0.0}))
    weight = dict(got.select("symbol", "weight").iter_rows())
    assert weight == pytest.approx({"UKXGBP": 0.2, "FRXEUR": 0.2, "GRXEUR": 0.0, "JPXJPY": 0.4})
    assert closes.positions(rows_of({"JPXJPY": 0.0}, 1e-4))["weight"].item() == pytest.approx(0.6)


def book(weights: list[float], start: date = date(2019, 5, 2)) -> pl.DataFrame:
    days = weekdays(start, len(weights))
    quotes = pl.DataFrame(
        [("SPXUSD", e, 2.0) for e in range(3)], schema=["symbol", "era", "spread"], orient="row"
    ).with_columns(pl.col("era").cast(pl.Int32))
    rows = pl.DataFrame({"symbol": "SPXUSD", "day": days, "fill": 1000.0, "vol": 0.01, "r": 0.0,
                         "calendar": 1, "weight": weights})  # fmt: skip
    return closes.costed(rows, quotes)


def test_costs_fall_on_changes_and_a_contract_does_not_exist_before_its_listing():
    rows = book([0.0, 1.0, 1.0, 0.0])  # Thursday 2, Friday 3, Monday 6 (micro contract), Tuesday 7
    half = max(1.5 * 2 / 2e4, 1.5 * 0.25 / 1000 / 2)
    mini, micro = half + 2.24 / 50_000, half + 0.62 / 5_000
    assert rows["futures"].to_list() == pytest.approx([mini, mini, micro, micro])
    _, a = closes.arrays(rows)
    assert a["futures"][:, 0].tolist() == pytest.approx([0, mini, 0, micro])
    cfd, night = (1.5 * 2 / 2 + 0.5) / 1e4, 0.015 / 365
    assert a["cfd"][:, 0].tolist() == pytest.approx([0, cfd + night, night, cfd])


def test_the_comparison_is_a_random_night_of_the_same_index():
    a = {"weight": np.array([[1.0, 0], [0, 0], [0, 0.5]])}
    r = np.array([[0.03, 0.01], [0.0, np.nan], [0.0, 0.03]])
    net, excess = closes.results(a, r, np.zeros((3, 2)))
    assert net.sum() == pytest.approx(0.045)
    assert excess.sum() == pytest.approx(0.03 - 0.01 + 0.5 * (0.03 - 0.02))


def test_simulated_nights_have_the_planted_means_and_hide_the_real_one():
    rng = np.random.default_rng(3)
    n = 4000
    buy = rng.random((n, 8)) < 0.2
    r = rng.normal(0, 0.01, (n, 8)) + 0.01 * buy  # a large true effect
    a = {"r": r, "weight": buy * 0.4, "vol": rng.uniform(0.005, 0.015, (n, 8))}
    sims = [closes.simulated(a, 0.002, 0.0003, rng) for _ in range(100)]
    assert np.mean([s[buy].mean() for s in sims]) == pytest.approx(0.0023, abs=2e-4)
    assert np.mean([s.mean() for s in sims]) == pytest.approx(0.0003, abs=1e-4)
