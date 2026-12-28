"""Listed funds that follow trends against the book of `src.perps`: costs and assumptions only.

Rules in PROTOCOL §40, sources and results in DATA §41. No price or past gain of a fund is read.
"""

import json
from dataclasses import dataclass
from datetime import date
from math import sqrt
from statistics import NormalDist

from src import perps

TARGET = 0.10  # yearly volatility at which everything is compared
RATIO = {"two thirds": 0.69, "half": 0.52}  # published trend in four classes, before costs
NET = 0.76  # Hurst, Ooi and Pedersen (2017), Exhibit 1: after costs and fees of 2 and 20 %
CAPITAL, ORDER, YEARS = 5_000, 3, 3  # euros, euros an order, years between buying and selling
SPREAD = 0.0030  # no published spread was found for any fund
MISSING_TRADING = 0.012  # what the book of DATA §12 pays in futures
Z_TRIAL = 3.22  # PROTOCOL §25, strategy trial 10
# DATA §38, provisional: assumed gain with two thirds and with half, and the three costs
BOOK = {
    "seven contracts": {"two thirds": 0.0410, "half": 0.0318, "cost": 0.0324},
    "ten contracts": {"two thirds": 0.0464, "half": 0.0357, "cost": 0.0053},
}


@dataclass(frozen=True)
class Fund:
    charge: float
    trading: float
    volatility: float  # target, or the middle of its class of market risk
    decides: bool
    markets: dict[str, int] | None = None  # None: its documents give no number


FUNDS = {
    "iMGP DBi": Fund(
        0.0075, 0.0008, 0.16, True, {"stock": 3, "bond": 3, "energy": 2, "currency": 2}
    ),
    "BNP Paribas Easy": Fund(0.0060, 0.0020, 0.125, False),
    "Mandatum": Fund(0.0170, MISSING_TRADING, 0.085, False),
}


def factor(markets: dict[str, int] | None, r: dict[str, float]) -> float:
    """Mean breadth of trend in the four classes, weighted by their assumed ratios."""
    if markets is None:
        return 1.0
    ratios = perps.SHARPE["trend"]
    kept = sum(
        s * perps.breadth("trend", c, markets[c], r[c]) for c, s in ratios.items() if markets.get(c)
    )
    return kept / sum(ratios.values())


def cost(fund: Fund, volatility: float | None = None, times: float = 1) -> float:
    """Yearly cost of holding a fund at 10 % of volatility, as a share of the capital."""
    dealing = (SPREAD + 2 * ORDER / CAPITAL) / YEARS
    return times * (fund.charge + fund.trading + dealing) * TARGET / (volatility or fund.volatility)


def answer(funds: dict[str, dict[str, float]], book: dict[str, dict[str, float]]) -> str:
    """PROTOCOL §40: one fund has to win in every case, or the book has to beat them all."""

    def wins(net: dict[str, float]) -> list[bool]:
        return [net[k] > b[k] for b in book.values() for k in RATIO]

    results = [wins(net) for net in funds.values()]
    if any(all(w) for w in results):
        return "fund"
    return "book" if not any(any(w) for w in results) else "it depends"


def report() -> dict:
    r = perps.correlations(perps.panel())
    book = {n: {k: b[k] - b["cost"] for k in RATIO} for n, b in BOOK.items()}

    def net(f: Fund, volatility: float | None = None, times: float = 1) -> dict[str, float]:
        paid = cost(f, volatility, times)
        return {k: TARGET * s * factor(f.markets, r) - paid for k, s in RATIO.items()}

    rows = {
        n: {
            "breadth": factor(f.markets, r),
            "cost": cost(f),
            "net": net(f),
            "net_double_costs": net(f, times=2),
            "cost_at": {v: cost(f, v) for v in (0.08, 0.0952, 0.1182, 0.16)},
            "net_at": {v: net(f, v) for v in (0.08, 0.0952, 0.1182, 0.16)},
        }
        for n, f in FUNDS.items()
    }
    deciding = {n: rows[n]["net"] for n, f in FUNDS.items() if f.decides}
    life = (date(2026, 12, 28) - date(2025, 3, 24)).days / 365.25
    ratio = deciding["iMGP DBi"]["two thirds"] / TARGET
    return {
        "correlation": r,
        "book": book,
        "funds": rows,
        "second_look": {"two thirds": NET * TARGET * 2 / 3, "half": NET * TARGET / 2},
        "power_at_most": NormalDist().cdf(ratio * sqrt(life) - Z_TRIAL),
        "answer": answer(deciding, book),
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=1))
