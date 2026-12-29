"""The comparison of docs/PAPER.md §3, end to end on synthetic archives and a synthetic log."""

import shutil
from datetime import timedelta

import numpy as np
import polars as pl
import pytest

from src import compare, costs, data, registry
from src.binance import write
from src.paper import UTC_MS

D, H, M = timedelta(days=1), timedelta(hours=1), timedelta(minutes=1)
T = compare.COUNT_FROM
WEIGHTS = {"A": 0.3, "kB": 0.2, "C": -0.25, "D": -0.25}
SYMBOLS = {"A": "AUSDT", "kB": "1000BUSDT", "C": "CUSDT", "D": "DUSDT"}
RATES = {"A": 2e-5, "kB": 1e-5, "C": 1e-5, "D": -1e-5}  # per hour
DAYS = 15 * 7
CHECKS = {"correlation", "weekly_bias", "slippage_ratio", "funding_gap", "clean_share"}


@pytest.fixture(scope="module")
def archives(tmp_path_factory):
    """Archives on disk for DAYS days, and the price of each coin at every 00:00."""
    root = tmp_path_factory.mktemp("archives")
    steps = np.random.default_rng(0).normal(0, 0.03, (len(WEIGHTS), DAYS + 1))
    p = dict(zip(WEIGHTS, 100 * np.exp(steps.cumsum(axis=1)), strict=True))
    days = pl.Series([T + i * D for i in range(DAYS)], dtype=UTC_MS)
    for coin, symbol in SYMBOLS.items():
        key = {"symbol": symbol, "open_time": days, "time": days + D}
        bars = pl.DataFrame(key | {"open": p[coin][:-1], "close": p[coin][1:], "volume": 1.0})
        rates = pl.DataFrame(key | {"funding_rate": 9.0})  # not to be used
        for kind, frame in {"klines/1d": bars, "fundingRate": rates}.items():
            for (month,), rows in frame.group_by(days.dt.strftime("%Y-%m").alias("month")):
                write(root / "binance/um" / kind / symbol / f"{month}.parquet", rows)
    for d in days:
        hours = pl.DataFrame({"time": [d + i * H for i in range(24)]}, schema={"time": UTC_MS})
        coins = pl.DataFrame({"coin": list(RATES), "funding": list(RATES.values())})
        hourly = coins.join(hours, how="cross").with_columns(impact_bps=pl.lit(10.0))
        write(root / "hyperliquid" / "ctx_hourly" / f"{d:%Y%m%d}.parquet", hourly)
        minute = hourly.filter(pl.col("time") == d).select("coin", "time", "impact_bps")
        write(root / "hyperliquid" / "ctx_minute" / f"{d:%Y%m%d}.parquet", minute)
    return root, p


@pytest.fixture
def prices(archives, monkeypatch, tmp_path):
    root, p = archives
    monkeypatch.setattr(data, "DATA", root)
    monkeypatch.setattr(costs, "HL", root / "hyperliquid")
    monkeypatch.setattr(registry, "TRIALS", tmp_path / "trials.jsonl")
    monkeypatch.setattr(compare, "LOG", tmp_path / "paper" / "control.jsonl")
    monkeypatch.setattr(compare, "rates", lambda *a: pytest.fail("no hour is missing"))
    return p


def served(coin, after, until, lost=()):
    """The rates that the API would give for (after, until], each stamped 40 ms after its hour."""
    hours = [after + i * H for i in range((until - after) // H + 1)]
    paid = [(t, t + 40 * compare.MS) for t in hours if t not in lost]
    return [((s - compare.EPOCH) // compare.MS, RATES[coin]) for _, s in paid if after < s <= until]


def paper_log(prices, weeks=8, off=(), late=(), noise=1e-4, drift=0.0, slip=0.001, funding=1.0):
    """What src.paper would record: marks 5 minutes after 00:00, none on the days in `off`, and
    9 hours late on those in `late`. `drift` moves each day's prices in favour of the positions."""
    rng, log, traded = np.random.default_rng(1), [], -1
    for i in range(weeks * 7 + 1):
        if i in off:
            continue
        now = T + i * D + (9 * H if i in late else 5 * M)
        since = i - (compare.day(log[-1]) - T) // D if log else 0
        plan = None
        if i // 7 > traded:
            traded = i // 7
            plan = {"due": (T + traded * 7 * D).isoformat(), "skipped": [], "excluded": ["XUSDT"],
                    "universe": [*SYMBOLS.values(), "XUSDT"], "weights": WEIGHTS,
                    "late_hours": (now - T - traded * 7 * D) / H}  # fmt: skip
        quotes = {
            c: {"price": prices[c][i] * np.exp(rng.normal(0, noise) + np.sign(w) * drift * i),
                "slip": slip, "delisted": False, "funding": RATES[c] * 24 * since * funding,
                "missing_funding": 0}
            for c, w in WEIGHTS.items()
        }  # fmt: skip
        log.append({"at": now.isoformat(), "missed_days": [], "rebalance": plan, "quotes": quotes})
    return log


def failed(results):
    assert set(results["checks"]) == CHECKS
    out = {k for k, r in results["checks"].items() if not r["passed"]}
    assert results["passed"] == (not out)
    return out


def test_a_faithful_simulator_passes_and_is_evaluated_only_once(prices):
    log = paper_log(prices)
    r = compare.compare(log)
    assert failed(r) == set() and r["weeks_ended"] == 8
    assert r["checks"]["correlation"]["value"] > 0.99
    assert r["checks"]["slippage_ratio"]["value"] == pytest.approx(1)
    assert r["checks"]["funding_gap"]["value"] < 0.01
    assert r["backtest"]["slippage"] == pytest.approx(0.001 * r["backtest"]["traded"])
    [record] = registry.records()
    assert record["hypothesis"] == compare.NAME and record["results"]["passed"]
    with pytest.raises(SystemExit, match="already evaluated"):
        compare.compare(log)


@pytest.mark.parametrize(
    ("check", "change"),
    [
        ("correlation", {"noise": 0.02}),
        ("weekly_bias", {"drift": 0.001}),
        ("slippage_ratio", {"slip": 0.0013}),
        ("funding_gap", {"funding": 1.15}),
        ("clean_share", {"weeks": 13, "off": [7 * w + 3 for w in range(5)]}),
    ],
)
def test_each_check_fails_alone(prices, check, change):
    assert failed(compare.compare(paper_log(prices, **change))) == {check}


def test_values_inside_the_tolerances_pass(prices):
    log = paper_log(prices, weeks=12, off=[3, 10, 17, 24], slip=0.0012, funding=1.09)
    r = compare.compare(log)
    assert failed(r) == set()
    assert r["checks"]["clean_share"]["value"] == pytest.approx(2 / 3)


def test_gaps_and_late_rebalances_are_left_out(prices):
    # week 0: a late mark. Week 2: a gap over the rebalance of week 3, traded two days late.
    # Week 5: a rebalance 9 hours late, which also leaves week 4 without its closing mark.
    log = paper_log(prices, weeks=14, off=[*range(18, 23)], late=[4, 35])
    clean, ended = compare.clean_weeks(log)
    assert [(w - T).days // 7 for w in clean] == [1, 6, 7, 8, 9, 10, 11, 12, 13] and ended == 14
    r = compare.compare(log)
    assert r["weeks_ended"] == 13 and len(r["weeks"]) == 8  # the first 8, whenever it is run
    assert failed(r) == {"clean_share"}


def test_a_week_needs_its_own_rebalance_and_its_closing_mark(prices):
    log = paper_log(prices, weeks=2)
    assert len(compare.clean_weeks(log)[0]) == 2
    assert compare.clean_weeks(log[:-1]) == ([T], 1)
    log[7]["rebalance"] = None
    assert compare.clean_weeks(log) == ([T], 2)
    log[0]["rebalance"]["due"] = (T - 7 * D).isoformat()
    assert compare.clean_weeks(log) == ([], 2)
    assert compare.clean_weeks([]) == ([], 0)
    before = {"at": (T - D + 39 * M).isoformat(), "rebalance": None, "quotes": {}}
    assert compare.clean_weeks([before]) == ([], 0)


def test_nothing_is_computed_before_8_clean_weeks_or_without_the_archives(
    prices, monkeypatch, tmp_path
):
    for name in ("account", "replay", "checks"):
        monkeypatch.setattr(compare, name, lambda *a, **k: pytest.fail("computed"))
    with pytest.raises(SystemExit, match="7 clean weeks of the 8 required"):
        compare.compare(paper_log(prices, weeks=7))
    copy = shutil.copytree(data.DATA, tmp_path / "copy")
    monkeypatch.setattr(data, "DATA", copy)
    monkeypatch.setattr(costs, "HL", copy / "hyperliquid")
    (costs.HL / "ctx_minute" / "20270110.parquet").unlink()
    (data.DATA / "binance/um/fundingRate/1000BUSDT/2027-02.parquet").unlink()
    with pytest.raises(SystemExit) as e:
        compare.compare(paper_log(prices))
    assert str(e.value).splitlines()[1:] == [
        "ctx_minute/20270110", "fundingRate/1000BUSDT/2027-02",
    ]  # fmt: skip
    assert registry.records() == []


def test_lost_hours_are_filled_and_change_nothing(prices, monkeypatch, tmp_path):
    whole = compare.compare(paper_log(prices))
    copy = shutil.copytree(data.DATA, tmp_path / "copy")
    monkeypatch.setattr(costs, "HL", copy / "hyperliquid")
    monkeypatch.setattr(registry, "TRIALS", tmp_path / "again.jsonl")
    monkeypatch.setattr(compare, "rates", served)
    for d in range(12, 20):
        hours = costs.HL / "ctx_hourly" / f"202701{d}.parquet"
        write(hours, pl.read_parquet(hours).filter(pl.col("time").dt.hour() < 9))
    # a day that the archive never published, long after the last week
    for kind in ("ctx_hourly", "ctx_minute"):
        (costs.HL / kind / "20270125.parquet").unlink()
    with pytest.raises(SystemExit, match="ctx_hourly/20270125"):
        compare.compare(paper_log(prices))
    monkeypatch.setattr(compare, "WAIT", -timedelta(days=3650))
    got = compare.compare(paper_log(prices))
    assert got["hours_filled"] == pytest.approx((8 * 15 + 24) / (56 * 24))
    assert whole["hours_filled"] == 0
    for k, check in whole["checks"].items():
        assert got["checks"][k]["value"] == pytest.approx(check["value"], abs=1e-9)
    (kept,) = (tmp_path / "paper").glob("filled-funding-*.parquet")
    assert pl.read_parquet(kept).height == 4 * (8 * 15 + 24)


def test_a_week_with_a_coin_withdrawn_is_not_clean(prices):
    log = paper_log(prices)
    log[10]["quotes"]["C"]["delisted"] = True
    clean, ended = compare.clean_weeks(log)
    assert ended == 8 and T + 7 * D not in clean and len(clean) == 7


def test_a_file_cut_short_stops_the_only_evaluation(prices, monkeypatch, tmp_path):
    lost = [T.replace(year=2027, month=1, day=12) + i * H for i in range(12, 14)]
    monkeypatch.setattr(compare, "rates", lambda *a: served(*a, lost=lost))
    copy = shutil.copytree(data.DATA, tmp_path / "copy")
    monkeypatch.setattr(data, "DATA", copy)
    monkeypatch.setattr(costs, "HL", copy / "hyperliquid")
    bars = copy / "binance/um/klines/1d/CUSDT/2027-01.parquet"
    write(bars, pl.read_parquet(bars).filter(pl.col("open_time").dt.day() != 31))
    hours = costs.HL / "ctx_hourly" / "20270112.parquet"
    write(hours, pl.read_parquet(hours).filter(pl.col("time").dt.hour() < 9))
    log = paper_log(prices)
    with pytest.raises(SystemExit) as e:
        compare.compare(log)
    assert str(e.value).splitlines()[1:] == [
        "klines/1d/CUSDT: no bar of 2027-01-31", "ctx_hourly/20270112: hours missing in 4 coins",
    ]  # fmt: skip
    assert registry.records() == []


def test_forward_readers_serve_nothing_from_the_hold_out(monkeypatch, tmp_path):
    monkeypatch.setattr(data, "DATA", tmp_path)
    days = [data.HOLDOUT_START - D, data.HOLDOUT_START, data.FORWARD, data.FORWARD + D]
    rows = pl.DataFrame({"time": days}, schema={"time": UTC_MS})
    write(data.DATA / "binance/um/x/A/1.parquet", rows)
    assert data.scan("x", forward=True).collect()["time"].to_list() == days[3:]
    assert data.scan("x").collect()["time"].to_list() == days[:1]
