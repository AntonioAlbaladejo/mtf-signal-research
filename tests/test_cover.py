import json

import pytest

from src import cover
from src.cover import Cover, pair

FREE = {"GOLD": {"mid": 100.0, "reduced": True, "5000": 0.0}}
NOTE = Cover("note", "GOLD", "fund", 0, 10.0, spread=0.0)
FUTURE = Cover("future", "GOLD", "future", 1, spread=0.0, asked=20)


@pytest.fixture
def free(monkeypatch):
    monkeypatch.setattr(cover, "FEE_BP", {True: 0.0})
    for name in ("BROKER_FX", "VENUE_FX", "VENUE_MOVE"):
        monkeypatch.setattr(cover, name, 0.0)


def test_without_costs_the_break_even_is_the_interest_of_all_the_money(free):
    p = pair(NOTE, FREE, 4_000)
    assert (p["size"], p["idle"]) == (pytest.approx(3_000), pytest.approx(0))
    assert p["even"] == pytest.approx(0.04 * 4 / 3)
    # idle money is charged too, and the length of the stay changes nothing without costs
    assert pair(NOTE, FREE, 4_005)["even"] == pytest.approx(0.04 * 4_005 / 3_000)
    assert pair(NOTE, FREE, 4_000, months=12)["even"] == pytest.approx(p["even"])


def test_a_future_carries_its_interest_and_the_larger_margin(free):
    p = pair(FUTURE, FREE, 2_000 / 3)
    assert p["units"] == 10
    assert p["even"] == pytest.approx(0.045 + 0.04 * 2 / 3)
    asked = pair(Cover("future", "GOLD", "future", 1, spread=0.0, asked=50), FREE, 850)
    assert asked["used"] == pytest.approx(10 * (50 + 100 / 3))


def test_what_does_not_fit_is_none_and_costs_are_paid_from_the_account(free):
    assert pair(FUTURE, FREE, 66) is None
    dear = Cover("note", "GOLD", "fund", 0, 10.0, least=50, spread=0.0)
    p = pair(dear, FREE, 4_000)
    assert p["trading"] == 100 and p["restoring"] == 100
    assert p["used"] + p["fees"] <= 4_000 and p["size"] < 3_000


def test_costs_by_hand():
    q = {"GOLD": {"mid": 100.0, "reduced": False, "5000": 2.0}}
    c = Cover("future", "GOLD", "future", 1, least=0.5, asked=0, spread=0.001, roll=2)
    p = pair(c, q, 750)
    size, side = 1_000, (9 + 3) / 1e4
    assert p["trading"] == pytest.approx(2 * (10 * 0.5 + 0.5 + side * size))
    assert p["rolling"] == pytest.approx(3 * 2 * (5 + 0.5))
    assert p["moving"] == pytest.approx(2 * (size / 3 * (0.002 + 0.0003) + 1))
    assert p["restoring"] == pytest.approx(2 * (0.5 + 0.05 + side * 100 + 0.2 + 0.03 + 1))
    assert pair(c, q, 800, times=2)["trading"] == pytest.approx(2 * p["trading"])


def test_liquidation_leaves_the_maintenance_margin():
    x = cover.liquidation("GOLD", 1 / 3)
    assert 1 / 3 - x == pytest.approx(0.02 * (1 + x))
    assert cover.closed_range("GOLD") == pytest.approx(1.04**3 - 1)


def test_a_borrowed_mean_or_an_unconfirmed_cover_cannot_decide(monkeypatch, tmp_path):
    row = {"mid": 100.0, "volume": 1.0, "reduced": True, "5000": 0.0}
    monkeypatch.setattr(cover, "quotes", lambda: {k: row for k in ("GOLD", "SP500", "XAUT0")})
    lent = Cover("fund", "SP500", "fund", 0, 10.0)
    token = Cover("XAUT0", "GOLD", "token", 1, decides=False)
    monkeypatch.setattr(cover, "FUNDING", {"SP500": 1.0, "GOLD": 1.0})
    monkeypatch.setattr(cover, "COVERS", (lent, token))
    assert not cover.report()["goes_on"]
    monkeypatch.setattr(cover, "COVERS", (Cover("note", "GOLD", "fund", 0, 10.0),))
    assert cover.report()["goes_on"]


def test_the_sample_keeps_no_funding(monkeypatch, tmp_path):
    state = {"dayNtlVlm": "5", "funding": "0.123", "premium": "0.4"}
    level = [{"px": "100", "sz": "1000"}]
    spot = [{"coin": p, "dayNtlVlm": "1"} for p in cover.TOKENS.values()]
    answer = {
        "metaAndAssetCtxs": [{"universe": [{"name": "xyz:XYZ100"}]}, [state]],
        "spotMetaAndAssetCtxs": [{}, spot],
        "l2Book": {"time": 1, "levels": [level, level]},
    }
    monkeypatch.setattr(cover, "ask", lambda body: answer[body["type"]])
    monkeypatch.setattr(cover, "ROOT", tmp_path)
    cover.book()
    rows = [json.loads(x) for x in (tmp_path / "covers.jsonl").read_text().splitlines()]
    assert [r["coin"] for r in rows] == ["XYZ100", *cover.TOKENS]
    assert not any({"funding", "premium"} & set(r) for r in rows)
