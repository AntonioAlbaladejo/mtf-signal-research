import pytest

from src import funds
from src.funds import Fund


def test_a_calmer_fund_costs_more_for_the_same_risk():
    f = Fund(0.0075, 0.0008, 0.10, True)
    assert funds.cost(f) == pytest.approx(0.0083 + (0.0030 + 6 / 5000) / 3)
    assert funds.cost(f, 0.05) == pytest.approx(2 * funds.cost(f))


def test_breadth_grows_with_markets_and_a_missing_class_counts_zero():
    r = dict.fromkeys(("stock", "bond", "energy", "currency"), 0.3)
    full = {"stock": 9, "bond": 13, "energy": 24, "currency": 10}
    few = dict.fromkeys(full, 2)
    assert funds.factor(None, r) == 1 == pytest.approx(funds.factor(full, r))
    assert 0 < funds.factor(few, r) < 1
    assert funds.factor(full | {"energy": 0}, r) == pytest.approx(1 - 0.52 / 1.56)


def test_the_answer_needs_one_fund_that_wins_every_case():
    book = {"a": {"two thirds": 0.01, "half": 0.0}, "b": {"two thirds": 0.04, "half": 0.03}}
    good, mixed, bad = (
        {"two thirds": x, "half": y} for x, y in ((0.05, 0.04), (0.05, 0.02), (0, -0.01))
    )
    assert funds.answer({"x": bad, "y": good}, book) == "fund"
    assert funds.answer({"x": mixed}, book) == "it depends"
    assert funds.answer({"x": bad}, book) == "book"
