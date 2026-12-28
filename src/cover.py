"""Selling a perpetual that pays funding with the same thing bought elsewhere: money and break-even.

    uv run python -m src.cover book     # one sample of the books that src.perps leaves out
    uv run python -m src.cover costs    # money, costs and break-even funding of each pair; no gains

Rules in PROTOCOL §39, figures and their sources in DATA §40.
Output: data/perps/covers.jsonl. The mean funding compared is the one published in DATA §38.
"""

import json
import sys
from dataclasses import dataclass
from datetime import UTC, datetime

import polars as pl

from src.perps import BASE, FEE_BP, ROOT, SIZES
from src.weekend import ask, fill

ACCOUNTS = (1_000, 2_500, 5_000, 10_000, 25_000)
MARGIN, RATE, MONTHS, LARGEST = 1 / 3, 0.04, 6, 5_000  # what decides
MIN_ORDER = 10
FINANCING = 0.005  # inside the price of a future, over the bill rate; assumed
FUNDING = {"SILVER": 0.145, "GOLD": 0.111, "XYZ100": 0.079, "SP500": 0.079}  # DATA §38
BORROWED = {"SP500"}  # with the mean of another contract: described, cannot decide alone

# leverage limit, bound of the mark price and times that it may move on with the real market closed
VENUE = {
    "GOLD": (25, 0.04, 2),
    "SILVER": (25, 0.04, 2),
    "XYZ100": (30, 0.035, 1),
    "SP500": (50, 0.02, 1),
}
TOKENS = {"SPYX": "@703", "QQQX": "@704", "XAUT0": "@182"}

BROKER_FX = 0.0003  # changing euros at the broker
VENUE_FX = 0.002  # changing euros into the venue's dollars at a crypto exchange
VENUE_MOVE = 1.0  # USD, each transfer in or out of the venue


@dataclass(frozen=True)
class Cover:
    name: str
    market: str
    kind: str  # future, fund or token
    units: float  # of the perpetual in one contract, share or token; 0 if `price` is given
    price: float = 0.0  # USD of one share
    fee: float = 0.0  # share of the trade
    least: float = 0.0  # USD: minimum of an order, or fee of one contract
    spread: float = 0.001  # assumed, the whole of it
    yearly: float = 0.0
    asked: float = 0.0  # USD of margin that the broker asks for one contract
    roll: int = 0  # months between changes of contract
    decides: bool = True


COVERS = (
    Cover("1OZ", "GOLD", "future", 1, least=0.68, asked=221, roll=2),
    Cover("SIC", "SILVER", "future", 100, least=0.78, asked=548, roll=2, spread=0.002),
    Cover("NNQ", "XYZ100", "future", 0.2, least=0.61, asked=336, roll=3),
    Cover("NES", "SP500", "future", 0.5, least=0.61, asked=235, roll=3),
    Cover("Gold note", "GOLD", "fund", 0, 70.64, 0.0005, 4, yearly=0.0012),
    Cover("Silver note", "SILVER", "fund", 0, 40.31, 0.0005, 4, 0.002, 0.0020),
    Cover("Nasdaq fund", "XYZ100", "fund", 0, 64.93, 0.0005, 4, yearly=0.0020),
    Cover("S&P fund", "SP500", "fund", 0, 17.96, 0.0005, 4, yearly=0.0003),
    # charges inside the tokens were not looked up; access from Europe is not confirmed
    Cover("XAUT0", "GOLD", "token", 1, fee=0.0007, decides=False),
    Cover("QQQX", "XYZ100", "token", 0, fee=0.0007, decides=False),
    Cover("SPYX", "SP500", "token", 0, fee=0.0007, decides=False),
)


def book() -> None:
    """Append the books of XYZ100 and the tokens. The current funding is neither kept nor shown."""
    meta, state = ask({"type": "metaAndAssetCtxs", "dex": "xyz"})
    i = next(i for i, a in enumerate(meta["universe"]) if a["name"] == "xyz:XYZ100")
    volume = {"XYZ100": float(state[i]["dayNtlVlm"])}
    reduced = meta["universe"][i].get("growthMode") == "enabled"
    spot = {s["coin"]: s for s in ask({"type": "spotMetaAndAssetCtxs"})[1]}
    volume |= {k: float(spot[pair]["dayNtlVlm"]) for k, pair in TOKENS.items()}
    with open(ROOT / "covers.jsonl", "a") as f:
        for coin, pair in {"XYZ100": "xyz:XYZ100", **TOKENS}.items():
            b = ask({"type": "l2Book", "coin": pair})
            row = {"time": b["time"], "coin": coin, "reduced": reduced, "volume": volume[coin]}
            bids, asks = b["levels"]
            if bids and asks:
                row["mid"] = mid = (float(bids[0]["px"]) + float(asks[0]["px"])) / 2
                for size in SIZES:
                    sides = [fill(side, mid, size) for side in (bids, asks)]
                    row[str(size)] = None if None in sides else sum(sides) / 2
            f.write(json.dumps(row) + "\n")


def quotes() -> dict[str, dict]:
    """Coin -> middle price, volume, slippage of 5,000 USD in bp and fee mode, over all samples."""
    keep = ["coin", "mid", "volume", "reduced", "5000"]
    files = [ROOT / "books.jsonl", ROOT / "covers.jsonl"]
    df = pl.concat(pl.read_ndjson(f, infer_schema_length=None).select(keep) for f in files)
    g = df.group_by("coin").agg(
        pl.col("mid", "volume").median(),
        pl.col("reduced").last(),
        pl.col("5000").mean(),
        samples=pl.len(),
    )
    return {r["coin"]: r for r in g.iter_rows(named=True)}


def liquidation(market: str, margin: float) -> float:
    """Rise that closes the short side. Maintenance is half the margin at the leverage limit."""
    keep = 1 / (2 * VENUE[market][0])
    return (margin - keep) / (1 + keep)


def closed_range(market: str) -> float:
    """Largest rise of the mark price that the venue allows while the real market is closed."""
    _, bound, resets = VENUE[market]
    return (1 + bound) ** (resets + 1) - 1


def pair(
    c: Cover,
    q: dict[str, dict],
    account: float,
    rate: float = RATE,
    months: int = MONTHS,
    margin: float = MARGIN,
    times: float = 1.0,
) -> dict | None:
    """Money, costs and break-even funding of a pair in one account; None if one unit does not fit.

    `times` multiplies every cost but the interest: that of bills and that inside a future.
    """
    perp = q[c.market]
    value = c.units * perp["mid"] if c.units else c.price or q[c.name]["mid"]
    future, years = c.kind == "future", months / 12
    slip = q[c.name]["5000"] / 1e4 if c.kind == "token" else c.spread / 2
    side = (FEE_BP[perp["reduced"]] + 1.5 * perp["5000"]) / 1e4  # one side of the perpetual

    def money(n: int) -> dict:
        size = n * value
        held = n * max(margin * value, c.asked) if future else size  # money in the cover
        outside = margin * size + (held if c.kind == "token" else 0)  # money sent to the venue

        def trade(amount: float, contracts: int) -> float:
            fee = c.least * contracts if future else max(c.fee * amount, c.least)
            return fee + slip * amount

        def move(at_venue: float, at_broker: float) -> float:
            return at_venue * VENUE_FX + at_broker * BROKER_FX + VENUE_MOVE

        tenth = size / 10
        broker = 0 if c.kind == "token" else held
        restore = trade(tenth, 1) + side * tenth
        if c.kind != "token":  # there both sides are in the same place
            restore += move(tenth, tenth)
        parts = {
            "trading": 2 * (trade(size, n) + side * size),
            "moving": 2 * move(outside, broker),
            "restoring": months // 3 * restore,
            "rolling": months // c.roll * 2 * trade(size, n) if c.roll else 0.0,
            "charge": c.yearly * size * years,
        }
        return {"units": n, "size": size, "used": held + margin * size} | {
            k: times * v for k, v in parts.items()
        }

    n = int(account / (value * margin))
    names = ("trading", "moving", "restoring", "rolling", "charge")
    while n:
        m = money(n)
        fees = sum(m[k] for k in names)
        if m["used"] + fees <= account:
            break
        n -= 1
    if not n or m["size"] < MIN_ORDER:
        return None
    inside = (rate + FINANCING) * m["size"] * years if future else 0.0
    even = (fees + inside + rate * account * years) / (m["size"] * years)
    return m | {"fees": fees, "inside": inside, "idle": account - m["used"], "even": even}


def passes(c: Cover, result: dict | None) -> bool:
    return result is not None and result["even"] < 2 / 3 * FUNDING[c.market]


def report() -> dict:
    q = quotes()
    pairs = {}
    for c in COVERS:
        even = {
            "accounts": {a: pair(c, q, a) for a in ACCOUNTS},
            "rates": {r: pair(c, q, LARGEST, rate=r / 100) for r in range(7)},
            "months": {m: pair(c, q, LARGEST, months=m) for m in (3, 6, 12)},
            "margin": {f"{m:.2f}": pair(c, q, LARGEST, margin=m) for m in (1 / 5, 1 / 3, 1 / 2)},
            "double": pair(c, q, LARGEST, times=2),
        }
        for k in ("rates", "months", "margin"):
            even[k] = {a: r and r["even"] for a, r in even[k].items()}
        even["double"] = even["double"] and even["double"]["even"]
        small = [r for a, r in even["accounts"].items() if a <= LARGEST and passes(c, r)]
        pairs[f"{c.market} with {c.name}"] = even | {
            "two_thirds": 2 / 3 * FUNDING[c.market],
            "passes": bool(small) and c.decides and c.market not in BORROWED,
            "base_rate_pays": [
                a for a, r in even["accounts"].items() if r is not None and r["even"] < BASE
            ],
        }
    return {
        "quotes": q,
        "liquidation": {
            k: {f"{m:.2f}": liquidation(k, m) for m in (1 / 5, 1 / 3, 1 / 2)}
            | {"while_closed": closed_range(k)}
            for k in VENUE
        },
        "pairs": pairs,
        "goes_on": any(p["passes"] for p in pairs.values()),
    }


def main() -> None:
    if sys.argv[1:] == ["book"]:
        book()
        print("sampled", datetime.now(UTC).isoformat(timespec="minutes"))
    elif sys.argv[1:] == ["costs"]:
        print(json.dumps(report(), indent=1, default=str))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
