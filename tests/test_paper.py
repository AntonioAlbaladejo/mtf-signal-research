from datetime import UTC, datetime, timedelta

import numpy as np
import polars as pl
import pytest

from src import paper
from src.costs import TAKER

H, D = timedelta(hours=1), timedelta(days=1)
T = datetime(2026, 12, 24, tzinfo=UTC)  # a Thursday, so a rebalance
SYMBOLS = ["AUSDT", "BUSDT", "CUSDT", "DUSDT"]


class Venue:
    """A fake exchange whose prices, funding and clock depend only on `now`."""

    def __init__(self, monkeypatch, tmp_path):
        self.now, self.delisted, self.asked = T, {}, []
        monkeypatch.setattr(paper, "LOG", tmp_path / "control.jsonl")
        monkeypatch.setattr(paper, "clock", lambda: self.now)
        monkeypatch.setattr(paper, "quotes", self.quotes)
        monkeypatch.setattr(paper, "settled", self.settled)
        monkeypatch.setattr(paper, "members", lambda month: SYMBOLS)
        monkeypatch.setattr(paper, "eligible", self.eligible)
        monkeypatch.setattr(paper, "eligible_h8", self.eligible_h8)

    def price(self, coin):
        return 100 + "ABCD".index(coin) + (self.now - T) / D * (1 + "ABCD".index(coin))

    def quotes(self):
        return {c: {"price": self.price(c), "slip": None if c in self.delisted else 0.001,
                    "delisted": c in self.delisted} for c in "ABCD"}  # fmt: skip

    def settled(self, coin, after, until):
        self.asked.append((coin, after, until))
        hours = (until - T) // H - (after - T) // H
        return 1e-5 * hours, hours

    def eligible(self, universe, due):
        cands = pl.DataFrame({"symbol": universe, "open_time": due, "atr_pct": 0.02})
        return cands, {s: s[0] for s in universe}

    def eligible_h8(self, universe, due):
        cands, coins = self.eligible(universe, due)
        ranks = pl.Series([4.0, 3.0, 2.0, 1.0])  # A is the first to be short
        return cands.with_columns(funding=ranks, reversal=ranks, volatility=ranks), coins

    def run(self, now):
        self.now = now
        return paper.update()


@pytest.fixture
def venue(monkeypatch, tmp_path):
    return Venue(monkeypatch, tmp_path)


def test_repeating_an_update_changes_nothing(venue):
    assert venue.run(T + H / 12)
    before = paper.LOG.read_bytes()
    assert not venue.run(T + H / 12)
    assert not venue.run(T + 23 * H)  # same day, other prices
    assert not venue.run(T - D)  # a clock that goes back
    assert paper.LOG.read_bytes() == before
    assert venue.run(T + D)
    assert paper.LOG.read_bytes().startswith(before)  # the past is never rewritten


def test_a_failed_run_records_nothing_and_the_next_one_uses_its_own_prices(venue, monkeypatch):
    venue.run(T)
    before = paper.LOG.read_bytes()
    with monkeypatch.context() as m:
        m.setattr(paper, "settled", lambda *a: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            venue.run(T + D)
    assert paper.LOG.read_bytes() == before
    venue.run(T + D + 5 * H)
    last = paper.read()[-1]
    assert paper.at(last) == T + D + 5 * H and last["quotes"]["A"]["price"] == venue.price("A")


def test_a_gap_is_recorded_and_never_filled(venue):
    venue.run(T)
    venue.run(T + D)
    venue.run(T + 23 * D + 9 * H)  # off for 22 days, over the rebalances of days 7, 14 and 21
    log = paper.read()
    assert [paper.at(o) for o in log] == [T, T + D, T + 23 * D + 9 * H]  # no invented marks
    late = log[-1]
    assert late["missed_days"] == [f"{(T + i * D).date()}" for i in range(2, 23)]
    assert late["rebalance"]["due"] == (T + 21 * D).isoformat()
    assert late["rebalance"]["skipped"] == [(T + i * D).isoformat() for i in (7, 14)]
    assert late["rebalance"]["late_hours"] == 57  # traded late, at the prices of that moment
    assert {q["price"] for q in late["quotes"].values()} == {venue.price(c) for c in "ABCD"}
    # the old positions earned the whole move and paid funding for every hour of the gap
    r = paper.account(log).filter(pl.col("open_time") == T + D)
    units = dict(r.select("symbol", "units").rows())
    move = sum(u * (22 + 9 / 24) * (1 + "ABCD".index(c)) for c, u in units.items())
    assert r["gross"].sum() == pytest.approx(move)
    assert r["funding"].to_list() == pytest.approx(
        (r["units"] * r["open"] * 1e-5 * (22 * 24 + 9)).to_list()
    )
    s = paper.status(log)
    assert (len(s["missed_days"]), s["late_rebalances"], s["late_marks"]) == (21, 1, 1)


def test_the_account_nets_costs_and_rebalances_only_when_due(venue):
    for i in range(8):
        venue.run(T + i * D)
    log = paper.read()
    assert [bool(o["rebalance"]) for o in log] == [True] + [False] * 6 + [True]
    first = paper.account(log).filter(pl.col("open_time") == T)
    assert first["traded"].sum() == pytest.approx(1)  # gross notional
    assert first["fees"].sum() == pytest.approx(TAKER)
    assert first["slippage"].sum() == pytest.approx(0.001)
    assert venue.asked[0][1:] == (T, T + D)  # nothing settled before a position existed


def test_a_delisted_coin_is_settled_and_dropped(venue):
    venue.run(T)
    venue.delisted = {"A"}
    venue.run(T + D)
    venue.run(T + 2 * D)
    log = paper.read()
    a = paper.account(log).filter(pl.col("symbol") == "A")
    assert a["open_time"].to_list() == [T] and a["slip_exit"].to_list() == [0.0]
    assert a["close"].item() == log[1]["quotes"]["A"]["price"]
    assert "A" not in log[2]["quotes"] and len(paper.held(log)) == 3


def test_a_coin_is_matched_by_its_history_and_not_by_the_price_of_one_moment(monkeypatch):
    def daily(name, scale, column):
        closes = [scale * (100 + i) for i in range(30)]
        closes[-1] *= 1.06  # the venues are 6 % apart today
        days = pl.Series([T - (29 - i) * D for i in range(30)], dtype=paper.UTC_MS)
        return pl.DataFrame({column: name, "time": days, "close": closes})

    def candles(coin, start, end):
        scale = {"A": 1.0, "B": 0.7, "kC": 1.0}[coin]
        return daily(coin, scale, "coin").select(
            "coin", pl.col("time") - H, mid=pl.col("close").sort(), impact_bps=pl.lit(1.0)
        )

    monkeypatch.setattr(paper, "candles", candles)
    symbols = ["AUSDT", "BUSDT", "1000CUSDT", "DUSDT"]  # B is another token; D is not listed
    binance = pl.concat([daily(s, 1.0, "symbol") for s in symbols]).with_columns(
        close=pl.when(pl.col("time") == T).then(129.0).otherwise("close")
    )
    live = dict.fromkeys(["A", "B", "kC"])
    assert paper.on_hyperliquid(binance, live) == {"AUSDT": "A", "1000CUSDT": "kC"}


def test_a_coin_without_a_book_is_not_traded(venue):
    quotes = venue.quotes
    paper.quotes = lambda: quotes() | {"B": quotes()["B"] | {"slip": None}}  # undone by the fixture
    venue.run(T)
    o = paper.read()[0]
    assert o["rebalance"]["excluded"] == ["BUSDT"] and "B" not in o["quotes"]


def test_scores_are_fixed_by_symbol_and_date_and_persist_as_calibrated():
    weeks = [paper.ORIGIN + i * paper.WEEK for i in range(3)]
    e = np.array([[paper.score(f"S{i}", t) for t in weeks] for i in range(4000)])
    assert paper.score("S7", weeks[1]) == e[7, 1]
    assert np.abs(e.mean(axis=0)).max() < 0.06 and np.abs(e.std(axis=0) - 1).max() < 0.05
    c = np.corrcoef(e.T)
    assert (c[0, 1], c[0, 2]) == pytest.approx((paper.RHO, paper.RHO**2), abs=0.05)


def test_shared_limits_are_crossed_by_the_chosen_share_of_paths():
    walks = np.random.default_rng(0).standard_normal((4000, 12)).cumsum(axis=1)
    limits, tail = paper.shared_limits(np.maximum.accumulate(walks, axis=1), 0.05)
    crossed = (np.maximum.accumulate(walks, axis=1) > limits).any(axis=1).mean()
    assert crossed == pytest.approx(0.05, abs=0.002) and tail < 0.05


def test_funding_history_is_paged_without_repeating_a_settlement(monkeypatch):
    times = [paper.stamp(T) + i * 3_600_000 + 38 for i in range(1200)]

    def history(kind, coin, startTime, endTime):
        inside = [t for t in times if startTime <= t <= endTime]
        return [{"time": t, "fundingRate": "0.00001"} for t in inside[:500]]

    monkeypatch.setattr(paper, "info", history)
    monkeypatch.setattr(paper.time, "sleep", lambda s: None)
    rate, count = paper.settled("A", T + timedelta(milliseconds=38), T + 1100 * H)
    assert count == 1099 and rate == pytest.approx(0.01099)


def test_h8_has_its_own_log_and_leaves_the_controls_as_it_would_be_alone(venue, tmp_path):
    for i in range(8):
        venue.run(T + i * D)
    alone = paper.LOG.read_bytes()
    paper.LOG.unlink()
    for i in range(8):
        venue.now = T + i * D
        assert paper.update_all() == []
    assert paper.LOG.read_bytes() == alone
    h8 = paper.read("h8")
    assert [bool(o["rebalance"]) for o in h8] == [True] + [False] * 6 + [True]
    assert h8[0].keys() == paper.read()[0].keys()
    signs = {c: np.sign(w) for c, w in h8[0]["rebalance"]["weights"].items()}
    assert signs == {"A": -1, "B": -1, "C": 1, "D": 1}
    before = (tmp_path / "h8.jsonl").read_bytes()
    assert paper.update_all() == []
    assert ((tmp_path / "h8.jsonl").read_bytes(), paper.LOG.read_bytes()) == (before, alone)


def test_a_failure_of_h8_is_shown_and_does_not_touch_the_control(venue, monkeypatch, capsys):
    monkeypatch.setattr(paper, "eligible_h8", lambda *a: 1 / 0)
    monkeypatch.setattr("sys.argv", ["paper", "update"])
    with pytest.raises(SystemExit, match="h8"):
        paper.main()
    out = capsys.readouterr()
    assert "control: recorded" in out.out and "h8: FAILED" in out.out
    assert "ZeroDivisionError" in out.err
    assert len(paper.read()) == 1 and not paper.path("h8").exists()
    venue.now = T + H  # the next run retries H8 alone
    monkeypatch.setattr(paper, "eligible_h8", venue.eligible_h8)
    before = paper.LOG.read_bytes()
    assert paper.update_all() == []
    assert paper.LOG.read_bytes() == before and len(paper.read("h8")) == 1


def test_a_failure_of_the_control_does_not_stop_h8(venue, monkeypatch):
    monkeypatch.setattr(paper, "eligible", lambda *a: 1 / 0)
    assert paper.update_all() == ["control"]
    assert not paper.LOG.exists() and len(paper.read("h8")) == 1


def test_h8_trades_the_composite_on_the_coins_that_can_be_traded(monkeypatch):
    rng, n = np.random.default_rng(0), 60
    symbols = [f"S{i}USDT" for i in range(8)]
    days = pl.datetime_range(T - (n - 1) * D, T, D, time_unit="ms", eager=True)
    daily = pl.concat(
        pl.DataFrame({"symbol": s, "time": days,
                      "close": 100 * np.exp(rng.normal(0, 0.03, n).cumsum())}) for s in symbols
    )  # fmt: skip
    cands = pl.DataFrame({"symbol": symbols, "signal": rng.normal(0, 1e-3, 8), "atr_pct": 0.02})
    cands = cands.with_columns(open_time=pl.lit(T).cast(paper.UTC_MS))
    coins = {s: s[:2] for s in symbols[:6]}  # two are not listed
    monkeypatch.setattr(paper, "market", lambda universe, due: (cands, daily))
    monkeypatch.setattr(paper, "quotes", dict)
    monkeypatch.setattr(paper, "on_hyperliquid", lambda daily, live: coins)
    weights = paper.target(*paper.eligible_h8(symbols, T), "h8")

    # H8's score by hand, ranked among the six
    logs = {s: np.log(daily.filter(pl.col("symbol") == s)["close"].to_numpy()) for s in coins}
    funding = dict(cands.select("symbol", "signal").rows())
    parts = [funding, {s: x[-22] - x[-1] for s, x in logs.items()},
             {s: np.diff(x)[-28:].std(ddof=1) for s, x in logs.items()}]  # fmt: skip
    score = {s: sum(sorted(p[c] for c in coins).index(p[s]) for p in parts) for s in coins}
    order = sorted(coins, key=lambda s: (score[s], s))
    expected = {coins[s]: (1 if i < 3 else -1) / 6 for i, s in enumerate(order)}
    assert weights == pytest.approx(expected)


def test_a_path_of_months_keeps_each_month_whole():
    days = pl.datetime_range(T - 100 * D, T, D, time_unit="ms", eager=True)
    r = pl.DataFrame({"open_time": days, "net": np.arange(101.0)})
    paths = paper.month_paths(r, np.random.default_rng(0))
    assert len(paths) == paper.PATHS and {len(x) for x in paths} == {360}
    starts = set(r.group_by(days.dt.truncate("1mo")).agg(pl.col("net").min())["net"])
    for x in paths[:50]:
        breaks = np.flatnonzero(np.diff(x) != 1) + 1
        assert {x[0], *x[breaks]} <= starts
