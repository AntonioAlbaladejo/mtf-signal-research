from datetime import UTC, date, datetime, timedelta

import numpy as np
import polars as pl
import pytest

from src import forecasts as F

T0 = datetime(2020, 11, 1, tzinfo=UTC)
DAYS = 420


def walk(seed: int = 0, days: int = DAYS) -> pl.DataFrame:
    n = days * F.DAY
    close = 100 * np.exp(np.cumsum(np.random.default_rng(seed).normal(0, 0.002, n)))
    open_ = np.r_[100, close[:-1]]
    return pl.DataFrame({
        "open_time": [T0 + timedelta(minutes=5 * i) for i in range(n)], "open": open_,
        "high": np.maximum(open_, close) * 1.0005, "low": np.minimum(open_, close) * 0.9995,
        "close": close,
    }).with_columns(pl.col("open_time").dt.cast_time_unit("ms"))  # fmt: skip


BARS = walk()
P = F.Prices(BARS)
SAID = datetime(2021, 6, 9, 10, 31, tzinfo=UTC)
OWN = int((datetime(2021, 6, 9, 10, 35, tzinfo=UTC) - T0) / timedelta(minutes=5))


def forecast(**changes) -> dict:
    return {
        "published": int(SAID.timestamp()),
        "asset": "X",
        "kind": "up",
        "level": None,
        "term": 7,
        "term_from": "own",
        "condition": None,
        "from_high": False,
    } | changes


def slow(kind, i, size, ratios, average=None) -> bool:
    """The rules of PROTOCOL §18, bar by bar."""
    price, levels, closes = P.open[i], None, []
    for t in range(i, i + size):
        ref = 1 if average is None else average[t] / average[i]
        levels = [r * price * ref for r in ratios]
        if kind == "touch" and (P.high[t] >= levels[0] if ratios[0] > 1 else P.low[t] <= levels[0]):
            return True
        if kind == "first":
            if P.high[t] >= levels[0]:
                return True
            if P.low[t] <= levels[1]:
                return False
        if (t + 1) % F.DAY == 0:
            closes.append([P.close[t], *levels])
    if kind in ("touch", "first"):
        return False
    return {
        "up": P.close[i + size - 1] > price,
        "down": P.close[i + size - 1] < price,
        "break_up": any(c[0] > c[1] for c in closes if ratios),
        "hold_below": all(c[0] <= c[1] for c in closes if ratios),
        "break_down": any(c[0] < c[1] for c in closes if ratios),
        "hold_above": all(c[0] >= c[1] for c in closes if ratios),
        "range": all(c[1] <= c[0] <= c[2] for c in closes if len(ratios) == 2),
    }[kind]


@pytest.mark.parametrize("kind, ratios", [
    ("up", []), ("down", []), ("touch", [1.06]), ("touch", [0.94]), ("break_up", [1.05]),
    ("hold_below", [1.05]), ("break_down", [0.95]), ("hold_above", [0.95]),
    ("range", [0.93, 1.07]), ("first", [1.05, 0.95])])  # fmt: skip
def test_every_day_is_scored_as_the_rules_say(kind, ratios):
    levels = [r * P.open[OWN] for r in ratios]
    at = np.arange(OWN % F.DAY + 40 * F.DAY, P.n - 7 * F.DAY, F.DAY)
    won = F.outcomes(P, kind, 7 * F.DAY, at, OWN, levels, None)
    assert won.tolist() == [slow(kind, i, 7 * F.DAY, ratios) for i in at]
    assert 0 < won.mean() < 1


@pytest.mark.parametrize("kind", ["touch", "break_down"])
def test_a_moving_average_keeps_its_distance_and_uses_past_closes(kind):
    average = P.average("SMA20d")
    ends = P.close[F.DAY - 1 :: F.DAY]
    assert average[25 * F.DAY] == average[26 * F.DAY - 1] == pytest.approx(ends[5:25].mean())
    assert np.isnan(average[20 * F.DAY - 1]) and not np.isnan(average[20 * F.DAY])
    level = average[OWN]
    at = np.arange(OWN % F.DAY + 40 * F.DAY, P.n - 7 * F.DAY, F.DAY)
    won = F.outcomes(P, kind, 7 * F.DAY, at, OWN, [level], "SMA20d")
    ratio = level / P.open[OWN]
    assert won.tolist() == [slow(kind, i, 7 * F.DAY, [ratio], average) for i in at]


def test_weeks_end_on_sunday():
    average = P.average("SMA2w")
    monday = int((datetime(2021, 6, 7, tzinfo=UTC) - T0) / timedelta(minutes=5))
    assert average[monday] == pytest.approx(P.close[[monday - 1, monday - 1 - 7 * F.DAY]].mean())
    assert average[monday - 1] != average[monday] == average[monday + 7 * F.DAY - 1]


def test_the_start_and_the_chance_of_a_forecast():
    status, b = F.place(forecast(), lambda a: P)
    assert status == "scored"
    won, chance, _ = b["table"][:, b["week"]]
    assert won == (P.close[OWN + 7 * F.DAY - 1] > P.open[OWN])
    assert b["with_trend"] == (P.open[OWN] > P.open[OWN - 28 * F.DAY])
    assert 0 < chance < 1


def test_nothing_after_the_term_of_a_bet_changes_it():
    end = OWN + 7 * F.DAY
    later = pl.int_range(pl.len()) >= end
    other = BARS.with_columns(pl.when(later).then(pl.col(c) * 1.5).otherwise(c)
                              for c in ("open", "high", "low", "close"))  # fmt: skip
    q = F.Prices(other)
    for name in ("ATH", "LOW_RECENT", "SMA20d", "YHIGH2021", "-30%", 90):
        assert F.level(P, OWN, name, True) == F.level(q, OWN, name, True)
    a, b = (F.place(forecast(kind="touch", level="ATH"), lambda a, p=p: p)[1] for p in (P, q))
    assert a["table"][0, a["week"]] == b["table"][0, b["week"]]


def test_conditions_move_the_start_or_void_the_forecast():
    price = P.open[OWN]
    never = {"kind": "break_up", "level": price * 9}
    assert F.place(forecast(condition=never), lambda a: P)[0] == "condition not met"
    always = {"kind": "break_up", "level": price / 9}
    _, b = F.place(forecast(condition=always), lambda a: P)
    start = OWN // F.DAY * F.DAY + F.DAY  # the midnight that follows
    assert b["table"][0, b["week"]] == (P.close[start + 7 * F.DAY - 1] > P.open[start])
    holds = {"kind": "hold_above", "level": price / 9, "until": str(date(2021, 6, 13))}
    _, c = F.place(forecast(condition=holds), lambda a: P)
    start += 4 * F.DAY
    assert c["table"][0, c["week"]] == (P.close[start + 7 * F.DAY - 1] > P.open[start])
    holds["level"] = price * 9
    assert F.place(forecast(condition=holds), lambda a: P)[0] == "condition not met"


def test_what_is_not_scored():
    price = P.open[OWN]
    cases = {"level already passed": forecast(kind="break_up", level=price * 0.9),
             "ends in a sealed or missing period": forecast(term="2021-12-31"),
             "no history": forecast(kind="touch", level="SMA200w")}  # fmt: skip
    for why, f in cases.items():
        assert F.place(f, lambda a: P)[0] == why
    assert F.place(forecast(), lambda a: None)[0] == "no price"


def test_the_chance_is_that_of_the_days_most_alike():
    vol = np.random.default_rng(1).permutation(500) / 500
    chance = F.alike((vol > 0.5).astype(float), vol)
    assert chance[vol > 0.65].min() == 1 and chance[vol < 0.35].max() == 0
    assert chance[np.argmin(abs(vol - 0.5))] == pytest.approx(0.5, abs=0.02)


def test_forecasts_at_random_are_not_better_than_chance_and_true_ones_are(monkeypatch):
    # a calendar as long as the made-up history
    monkeypatch.setattr(F, "START", F.bar(date(2020, 12, 4)))
    monkeypatch.setattr(F, "WEEKS", 50)
    rng = np.random.default_rng(3)
    b = []
    for _ in range(120):
        t = SAID + timedelta(days=int(rng.integers(-120, 150)))
        f = forecast(published=int(t.timestamp()), kind=str(rng.choice(["up", "down"])))
        b.append(F.place(f, lambda a: P)[1] | {"q": f"{t:%Y-%m}"})
    table, week, _ = F.arrays([x | {"quarter": x["q"][:4] + "Q1"} for x in b])
    blocks = [x["q"] for x in b]
    maps = [np.nanmean(m, axis=1) for m in F.null(table, week, blocks, 1, rng)]
    j = np.arange(len(b))
    gap = table[j, 0, week] - table[j, 1, week]
    assert F.test(gap, blocks, *maps, 1000)["p"] > 0.05
    assert abs(maps[0].mean()) < 0.02
    assert F.test(1 - table[j, 1, week], blocks, *maps, 1000)["p"] < 0.05


def test_no_price_of_the_sealed_period_is_served(tmp_path, monkeypatch):
    monkeypatch.setattr(F, "SPOT", tmp_path)
    (tmp_path / "BTCUSDT").mkdir()
    late = walk(days=3).with_columns(
        pl.col("open_time") + (F.HOLDOUT_START - T0 - timedelta(days=2))
    )
    late.write_parquet(tmp_path / "BTCUSDT" / "x.parquet")
    F.prices.cache_clear()
    p = F.prices("BTC")
    F.prices.cache_clear()
    assert (p.first + p.n) * 300 == F.HOLDOUT_START.timestamp()


def test_an_inverted_pair_swaps_its_extremes(tmp_path, monkeypatch):
    monkeypatch.setattr(F, "SPOT", tmp_path)
    (tmp_path / "ADAETH").mkdir()
    bars = walk(days=2)
    bars.write_parquet(tmp_path / "ADAETH" / "x.parquet")
    F.prices.cache_clear()
    p = F.prices("ETHADA")
    F.prices.cache_clear()
    assert p.high == pytest.approx(1 / bars["low"].to_numpy())
    assert p.low == pytest.approx(1 / bars["high"].to_numpy())
    assert (p.high >= p.close).all() and (p.low <= p.open).all()
