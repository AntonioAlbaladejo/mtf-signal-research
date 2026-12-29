from datetime import UTC, date, datetime, timedelta

import numpy as np
import polars as pl
import pytest

from src import perps


def made_up(names, days=900, seed=0):
    rng = np.random.default_rng(seed)
    day = [d for d in (date(2011, 1, 3) + timedelta(k) for k in range(days)) if d.weekday() < 5]
    return {
        k: pl.DataFrame({"date": day, "excess": rng.normal(0, 0.01, len(day)), "carry": c})
        for k, c in zip(names, np.linspace(-0.03, 0.05, len(names)), strict=True)
    }


def depth(names, reduced=True):
    rows = [
        {"coin": perps.CONTRACTS[k][0], "step": 0.01, "mid": 100.0, "reduced": reduced, "1000": 1.0}
        for k in names
    ]
    return pl.DataFrame(rows)


def test_positions_do_not_change_with_the_future_and_wait_a_session():
    data = made_up(perps.CONTRACTS)
    cut = data["EUR"]["date"][500]
    later = {
        k: d.with_columns(
            pl.when(pl.col("date") > cut).then(pl.col(c) * -3 + 0.01).otherwise(c).alias(c)
            for c in ("excess", "carry")
        )
        for k, d in data.items()
    }
    a, b = perps.positions(data), perps.positions(later)
    until = a["day"].index(cut) + 1
    assert np.abs(a["pos"][:, :, :until]).sum() > 0
    np.testing.assert_array_equal(a["pos"][:, :, :until], b["pos"][:, :, :until])
    # the first position is held from the second day after the first month end that is allowed
    first = np.flatnonzero(np.abs(a["pos"]).sum((0, 1, 3)))[0]
    end = max(i for i, d in enumerate(a["day"][:first]) if d.month != a["day"][first].month)
    assert first == end + 2


def test_ranks_count_the_dollar_and_need_two_markets():
    vol = np.array([0.1, 0.2])
    assert perps.ranks(np.array([0.03, -0.01]), vol, True) == pytest.approx([10, -5])
    assert perps.ranks(np.array([0.03, -0.01]), vol, False) == pytest.approx([5, -2.5])
    assert perps.ranks(np.array([0.03]), vol[:1], False) == pytest.approx([0])


def test_costs_follow_the_side_of_each_contract(monkeypatch):
    r = dict.fromkeys(perps.WIDEST["trend"], 0)
    names = ["EUR", "JPY", "US10"]
    data = made_up(names, 1500)
    free = depth(names).with_columns(pl.lit(0.0).alias("1000"))
    monkeypatch.setattr(perps, "FEE_BP", {True: 0.0})
    rates = {"EUR": 0.0, "JPY": 0.0, "TLT": 0.0}
    out = perps.costs(data, rates, free, r)
    assert out["trading"] == out["funding"] == 0
    # only the missing interest: each position times the carry of its market, half in the fund
    b = perps.positions(data)
    on = [d >= perps.SINCE for d in b["day"]]
    p, x = b["pos"].sum((0, 1))[on], b["x"][on]
    p = p * 0.10 / ((p * x).sum(1).std() * 252**0.5)
    expected = (p.mean(0) * [-0.03, 0.01, 0.05] * [1, 1, 0.5]).sum()
    assert out["interest"] == pytest.approx(expected)
    # longs of the contract pay: who holds yen is short of dollars against yen, and is paid
    yen = perps.costs(data, rates | {"JPY": 0.1}, free, r)
    assert yen["funding"] == pytest.approx(-0.1 * p.mean(0)[1])
    assert yen["markets"]["JPY"]["long"] == pytest.approx(-p[:, 1].clip(None, 0).mean())


def test_small_accounts_err_and_large_ones_do_not():
    target = np.cumsum(np.random.default_rng(0).normal(0, 0.01, (500, 3)), 0)
    lot = np.array([0.5, 5, 80])
    assert np.abs(perps.rounded(target, lot, 1e9) - target).max() < 1e-6
    held = perps.rounded(target, lot, 1_000) * 1_000
    steps = np.abs(np.diff(held, axis=0))
    assert steps[steps > 1e-9].min() >= perps.MIN_ORDER - 1e-9
    assert np.abs(held / lot - np.round(held / lot)).max() < 1e-9


def test_funding_takes_that_of_its_likes_when_short_and_the_base_without_any():
    hours = [datetime(2026, 1, 1, tzinfo=UTC) + timedelta(hours=h) for h in range(800)]
    each = (("EUR", 1e-6), ("JPY", 3e-6), ("CL", 5e-6))
    long = [pl.DataFrame({"coin": c, "time": hours, "rate": r}) for c, r in each]
    short = pl.DataFrame({"coin": "HO", "time": hours[:10], "rate": 1.0})
    got = perps.yearly(pl.concat([*long, short]))
    assert got["GBP"] == pytest.approx(2e-6 * 8760)
    assert got["HO"] == got["CL"] == pytest.approx(5e-6 * 8760)
    assert got["TLT"] == perps.BASE == pytest.approx(0.05475)


def test_funding_after_march_is_never_served(tmp_path, monkeypatch):
    (tmp_path / "x").mkdir()
    path = tmp_path / "x" / "funding.parquet"
    times = [perps.FUNDING_END - timedelta(hours=1), perps.FUNDING_END]
    pl.DataFrame({"coin": "EUR", "rate": 1.0, "time": times}).write_parquet(path)
    monkeypatch.setattr(perps, "ROOT", tmp_path)
    monkeypatch.setattr(perps, "FROZEN", ("x", perps.hashlib.sha256(path.read_bytes()).hexdigest()))
    assert perps.funding()["time"].to_list() == times[:1]
    monkeypatch.setattr(perps, "FROZEN", ("x", "0"))
    with pytest.raises(ValueError):
        perps.funding()


def test_a_sample_of_the_book_drops_the_funding(tmp_path, monkeypatch):
    coins = [c for c, _, _ in perps.CONTRACTS.values()]
    meta = {"universe": [{"name": f"xyz:{c}", "szDecimals": 2} for c in coins]}
    state = [{"dayNtlVlm": "5", "openInterest": "2", "oraclePx": "10", "funding": "9"}] * len(coins)
    side = [{"px": "10", "sz": "1000"}]
    book = {"time": 1, "levels": [side, [{"px": "10.02", "sz": "1000"}]]}
    monkeypatch.setattr(perps, "ask", lambda q: book if q["type"] == "l2Book" else (meta, state))
    monkeypatch.setattr(perps, "ROOT", tmp_path)
    monkeypatch.setattr(perps.time, "sleep", lambda s: None)
    perps.book()
    assert "funding" not in (tmp_path / "books.jsonl").read_text()
    row = perps.samples().row(0, named=True)
    assert row["interest"] == 20
    assert row["1000"] == pytest.approx(9.99, abs=0.01)
    assert row["20000"] is None


def test_breadth_is_one_with_every_market_and_less_with_fewer():
    assert perps.breadth("trend", "stock", 9, 0.4) == perps.breadth("carry", "currency", 20, 0) == 1
    assert perps.breadth("trend", "stock", 1, 0) == pytest.approx(1 / 3)
    assert perps.breadth("trend", "stock", 1, 1) == pytest.approx(1)
    assert perps.breadth("momentum", "currency", 4, 0) == pytest.approx((3 / 9) ** 0.5)


def test_random_sides_cost_nothing_on_average_but_the_trading():
    r = dict.fromkeys(perps.WIDEST["trend"], 0)
    names = ["EUR", "GBP", "SPX"]
    rates = dict.fromkeys(["EUR", "GBP", "SP500"], 0.1)
    out = perps.costs(made_up(names, 1500), rates, depth(names), r)
    assert out["random_sides"]["mean"] == pytest.approx(out["trading"], abs=2e-3)
    assert out["trading"] < out["random_sides"]["p95"] < out["all_long"]


def test_redrawn_weeks_keep_a_constant_rate():
    hours = [datetime(2026, 1, 5, tzinfo=UTC) + timedelta(hours=h) for h in range(24 * 7 * 8)]
    flat = pl.DataFrame({"coin": "EUR", "time": hours, "rate": 1e-6})
    assert [q["EUR"] for q in perps.redrawn(flat, 5)] == pytest.approx([0.00876] * 5)


def test_each_day_of_samples_counts_once(tmp_path, monkeypatch):
    row = {"coin": "EUR", "step": 0.1, "reduced": True, "interest": 1.0, "mid": 1.0}
    row |= {"100": 1.0, "5000": 1.0, "20000": 1.0}
    monday = int(datetime(2026, 12, 28, 12, tzinfo=UTC).timestamp() * 1000)
    seen = [(0, 1.0, 1.0)] * 5 + [(1, 10.0, 4.0), (2, 20.0, 4.0)]
    lines = [row | {"time": monday + d * 86_400_000, "volume": v, "1000": c} for d, v, c in seen]
    lines[-1]["fee_scale"] = "1.0"  # kept since 29 December 2026: the first samples lack it
    (tmp_path / "books.jsonl").write_text("\n".join(map(perps.json.dumps, lines)))
    monkeypatch.setattr(perps, "ROOT", tmp_path)
    got = perps.samples().row(0, named=True)
    assert (got["days"], got["samples"], got["weekdays"]) == (3, 7, 2)
    assert got["volume"] == 10 and got["1000"] == 3
    lines[-1]["fee_scale"] = "2.0"
    (tmp_path / "books.jsonl").write_text("\n".join(map(perps.json.dumps, lines)))
    with pytest.raises(SystemExit, match="changed its fees"):
        perps.samples()


def test_the_correlation_is_that_of_the_markets_given(monkeypatch):
    days = pl.date_range(date(2013, 1, 1), date(2016, 12, 31), eager=True)
    a, b = np.random.default_rng(0).normal(0, 0.01, (2, len(days)))
    moves = {"CL": a, "NG": a, "HO": b, "EUR": b}
    data = {k: pl.DataFrame({"date": days, "excess": x}) for k, x in moves.items()}
    bonds = {f"{c}10": data["EUR"] for c in perps.premia.BONDS}
    monkeypatch.setattr(perps.premia, "load", lambda: bonds)
    assert perps.correlations(data)["energy"] < 0.6
    held = perps.correlations({k: data[k] for k in ("CL", "NG", "EUR")})
    assert held["energy"] == pytest.approx(1)
    assert "currency" not in held  # one market has no correlation of its own


def test_ordinary_days_replace_only_volume_and_slippage(tmp_path, monkeypatch):
    row = {"coin": "EUR", "step": 0.1, "reduced": True, "interest": 7.0, "mid": 1.0, "volume": 9.0}
    row |= {str(s): 5.0 for s in perps.SIZES} | {"fee_scale": "1.0"}
    first = datetime(2026, 12, 28, 12, tzinfo=UTC)
    later = first + timedelta(days=8)  # a sample of January must not enter
    lines = [row | {"time": int(t.timestamp() * 1000), "interest": i}
             for t, i in ((first, 7.0), (later, 99.0))]  # fmt: skip
    (tmp_path / "books.jsonl").write_text("\n".join(map(perps.json.dumps, lines)))
    out = tmp_path / "copy"
    days = perps.DAYS[:3]
    at = [datetime(d.year, d.month, d.day, 21, tzinfo=UTC) for d in days]
    hour, usd = pl.Datetime("us", "UTC"), 2e6
    # the hour that begins at 21:00 belongs to the next day; the third day has no trade
    traded = [(at[0] - timedelta(hours=24), usd), (at[0] - timedelta(hours=1), usd), (at[0], 3e6)]
    volume = pl.DataFrame(traded, {"hour": hour, "usd": pl.Float64}, orient="row")
    perps.binance.write(out / "volume.parquet", volume.with_columns(coin=pl.lit("EUR")))
    paid = [
        ("EUR", t, *[c] * 4)
        for t, c in ((at[0], 1.0), (at[1], 3.0), (at[2] - 2 * (at[1] - at[0]) / 24, 8.0))
    ]
    schema = {"coin": pl.String, "hour": hour} | {str(s): pl.Float64 for s in perps.SIZES}
    perps.binance.write(out / "slippage.parquet", pl.DataFrame(paid, schema, orient="row"))
    perps.freeze(out)
    digest = perps.hashlib.sha256((out / "manifest.json").read_bytes()).hexdigest()
    monkeypatch.setattr(perps, "ROOT", tmp_path)
    monkeypatch.setattr(perps, "ORDINARY", ("copy", digest))
    monkeypatch.setattr(perps, "DAYS", days)
    got = perps.ordinary().row(0, named=True)
    assert (got["volume"], got["days_under"], got["interest"]) == (3e6, 1, 7.0)
    assert (got["1000"], got["all_hours"]) == (2.0, 4.0)
