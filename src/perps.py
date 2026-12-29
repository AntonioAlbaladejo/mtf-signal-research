"""The book of trend, momentum and carry on Hyperliquid's `xyz` perpetuals: size and costs only.

    uv run python -m src.perps download    # funding until March 2026, a dated copy, 2 min
    uv run python -m src.perps book        # one sample of books, volume and interest, appended
    uv run python -m src.perps costs       # sizes, costs and the assumed gain; no real gain, 20 s
    uv run python -m src.perps archive     # volume and slippage of 25 ordinary days, a dated copy
    uv run python -m src.perps check       # the costs with those days; it decides nothing, 20 s

Rules in PROTOCOL §37, figures in DATA §38.
Output: data/perps/<YYYY-MM-DD>/ with the funding or the ordinary days, and data/perps/books.jsonl.
"""

import hashlib
import json
import sys
import time
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta

import numpy as np
import polars as pl

from src import binance, bonds, markets, premia
from src.data import DATA
from src.weekend import ask, daily, fill, freeze, frozen, published

ROOT = DATA / "perps"
FROZEN = ("2026-12-28", "5930637a034160ea5d229c7f192cc81c8678ffb50c5d8afc7673ddd79ea012ac")
FUNDING_END = datetime(2026, 4, 1, tzinfo=UTC)  # what follows is kept for another study
ORDINARY = ("2026-12-29", "28be5e48893931e094d4c39554dbfca5973279d5420bbc93e34fce274cd57961")
DAYS = [d for i in range(33) if (d := date(2026, 11, 16) + timedelta(i)).weekday() < 5]
FIRST_SAMPLES = date(2026, 12, 28)
SINCE = date(2013, 1, 1)  # average positions

# market -> contract, its side for a long position in the market, and notional per unit of it
CONTRACTS = {
    "EUR": ("EUR", 1, 1.0),
    "GBP": ("GBP", 1, 1.0),
    "JPY": ("JPY", -1, 1.0),  # quoted in yen per dollar
    "US10": ("TLT", 1, 0.5),  # over 20 years: about twice the duration
    "SPX": ("SP500", 1, 1.0),
    "NKY": ("JP225", 1, 1.0),
    "CL": ("CL", 1, 1.0),
    "HO": ("HO", 1, 1.0),
    "NG": ("NATGAS", 1, 1.0),
    "XAU": ("GOLD", 1, 1.0),
    "XAG": ("SILVER", 1, 1.0),
}
METALS = {"XAU": "XAUUSD", "XAG": "XAGUSD"}
CLASS = {k: premia.CLASS.get(k, "energy") for k in CONTRACTS}  # metals join energy
LIKE = {"GBP": ("EUR", "JPY"), "SP500": ("XYZ100",), "HO": ("CL",)}  # under 30 days of funding
BASE = 0.0001 * 3 * 365 / 2  # paid by longs in a year when the premium is small
DIVIDEND = 0.02  # assumed, in both stock indices
FEE_BP = {True: 0.9, False: 9.0}  # taker, with the reduced fee and without it
SIZES = (100, 1_000, 5_000, 20_000)  # USD
MIN_ORDER, MIN_USD = 10, 1e6

# yearly Sharpe ratios before costs, PROTOCOL §25: two thirds of the published one, or what H29
# measured where that is less; and markets in the first study of each cell
SHARPE = {
    "trend": {"stock": 0.41, "bond": 0.34, "energy": 0.52, "currency": 0.29},
    "momentum": {"stock": 0.41, "bond": 0.10, "energy": 0.41, "currency": 0.15},
    "carry": {"bond": 0.31, "energy": 0.29, "currency": 0.35},
}
WIDEST = {
    "trend": {"stock": 9, "bond": 13, "energy": 24, "currency": 10},
    "momentum": {"stock": 18, "bond": 10, "energy": 27, "currency": 10},
    "carry": {"bond": 10, "energy": 24, "currency": 20},
}
PIECE = {"trend": 0.69, "momentum": 0.52, "carry": 0.57}
# the same with half of the published figure: only these two were limited by H29
HALF = {("trend", "energy"): 0.44, "carry": 0.535}


def history(coins: Iterable[str], end: int) -> pl.DataFrame:
    """Hourly funding of each contract from its listing until `end`, in milliseconds."""
    rows = []
    for coin in coins:
        start = int(datetime(2025, 9, 1, tzinfo=UTC).timestamp() * 1000)
        while start < end:
            query = {"type": "fundingHistory", "coin": f"xyz:{coin}"}
            page = ask(query | {"startTime": start, "endTime": end})
            if not page:
                break
            rows += [(coin, r["time"], float(r["fundingRate"])) for r in page]
            start = page[-1]["time"] + 1
            time.sleep(1)
    return pl.DataFrame(
        rows, {"coin": pl.String, "t": pl.Int64, "rate": pl.Float64}, orient="row"
    ).select("coin", "rate", time=binance.to_utc("t"))


def download() -> None:
    out = ROOT / datetime.now(UTC).date().isoformat()
    if out.exists():
        raise FileExistsError(f"{out} exists, and snapshots are never overwritten")
    end = int(FUNDING_END.timestamp() * 1000) - 1
    df = history([*(c for c, _, _ in CONTRACTS.values()), "XYZ100"], end)
    out.mkdir(parents=True)
    binance.write(out / "funding.parquet", df)
    print(df.group_by("coin").len().sort("coin"))  # counts only
    print(out, hashlib.sha256((out / "funding.parquet").read_bytes()).hexdigest())


def funding() -> pl.DataFrame:
    """Hourly funding of each contract until March 2026."""
    path = ROOT / FROZEN[0] / "funding.parquet"
    if hashlib.sha256(path.read_bytes()).hexdigest() != FROZEN[1]:
        raise ValueError(f"{path} is not the frozen copy")
    return pl.read_parquet(path).filter(pl.col("time") < FUNDING_END)


def yearly(rates: pl.DataFrame) -> dict[str, float]:
    """Contract -> mean funding a year; one with less than 30 days takes that of its likes."""
    g = rates.group_by("coin").agg(pl.col("rate").mean() * 24 * 365, hours=pl.len())
    own = {c: r for c, r, n in g.iter_rows() if n >= 30 * 24}
    out = {}
    for c, _, _ in CONTRACTS.values():
        like = [own[x] for x in LIKE.get(c, ()) if x in own]
        out[c] = own.get(c, float(np.mean(like)) if like else BASE)
    return out


def redrawn(rates: pl.DataFrame, n: int = 500) -> list[dict[str, float]]:
    """The same with whole weeks drawn at random, common to every contract: its sampling error."""
    weeks = {k[0]: g for k, g in rates.group_by(pl.col("time").dt.truncate("1w"))}
    order, rng = sorted(weeks), np.random.default_rng(0)
    # drawn among the weeks of each half, since most contracts only exist in the second one
    half = [order[: len(order) // 2], order[len(order) // 2 :]]
    draws = ([h[i] for h in half for i in rng.integers(len(h), size=len(h))] for _ in range(n))
    return [yearly(pl.concat([weeks[w] for w in d])) for d in draws]


def book() -> None:
    """Append what a market order pays now in each contract, with its volume and open interest.

    The answer also holds the current funding, which is neither kept nor shown.
    """
    meta, state = ask({"type": "metaAndAssetCtxs", "dex": "xyz"})
    info = {a["name"]: (a, s) for a, s in zip(meta["universe"], state, strict=True)}
    ROOT.mkdir(parents=True, exist_ok=True)
    with open(ROOT / "books.jsonl", "a") as f:
        for coin, _, _ in CONTRACTS.values():
            a, s = info[f"xyz:{coin}"]
            b = ask({"type": "l2Book", "coin": f"xyz:{coin}"})
            row = {"time": b["time"], "coin": coin, "step": 10.0 ** -a["szDecimals"]}
            row |= {"reduced": a.get("growthMode") == "enabled", "volume": float(s["dayNtlVlm"])}
            row["interest"] = float(s["openInterest"]) * float(s["oraclePx"])
            row["fee_scale"] = a.get("deployerFeeScale")  # FEE_BP holds while it is 1.0
            bids, asks = b["levels"]
            if bids and asks:
                row["mid"] = mid = (float(bids[0]["px"]) + float(asks[0]["px"])) / 2
                for size in SIZES:
                    sides = [fill(side, mid, size) for side in (bids, asks)]
                    row[str(size)] = None if None in sides else sum(sides) / 2
            f.write(json.dumps(row) + "\n")
            time.sleep(0.15)


def archive() -> None:
    """Dollars traded in the 24 hours before 21:00 UTC and what an order pays at each hour, in the
    ordinary days of PROTOCOL §37. Prices are read to compute both, and not kept."""
    out = ROOT / datetime.now(UTC).date().isoformat()
    if out.exists():
        raise FileExistsError(f"{out} exists, and copies are never overwritten")
    coins = {f"xyz:{c}": c for c, _, _ in CONTRACTS.values()}
    books, candles = published("orderbooks_perps"), published("candles_1m")
    utc = pl.col("time").dt.replace_time_zone("UTC")

    def traded(d: date) -> pl.DataFrame:
        """Dollars by hour; `minute` is the start."""
        lf = pl.scan_parquet(daily("candles_1m", d, candles[d])).filter(pl.col("coin").is_in(coins))
        usd = pl.col("close").cast(pl.Float64) * pl.col("volume").cast(pl.Float64)
        return lf.group_by("coin", hour=pl.col("minute").dt.truncate("1h")).agg(usd=usd.sum())

    def paid(d: date) -> pl.DataFrame:
        lf = pl.scan_parquet(daily("orderbooks_perps", d, books[d]))
        lf = lf.filter(pl.col("coin").is_in(coins), utc.dt.minute() == 0).select(
            "coin", "bids", "asks", hour=utc.dt.truncate("1h")
        )
        rows = []
        for coin, bids, asks, hour in lf.collect(engine="streaming").iter_rows():
            if not bids or not asks:
                continue
            mid = (float(bids[0]["px"]) + float(asks[0]["px"])) / 2
            sides = [[fill(side, mid, size) for side in (bids, asks)] for size in SIZES]
            rows.append((coin, hour, *(None if None in s else sum(s) / 2 for s in sides)))
        print(d, len(rows), flush=True)
        schema = {"coin": pl.String, "hour": pl.Datetime("us", "UTC")}
        schema |= {str(size): pl.Float64 for size in SIZES}
        return pl.DataFrame(rows, schema, orient="row")

    before = sorted({d - timedelta(days=i) for d in DAYS for i in (0, 1)})
    with ThreadPoolExecutor(3) as ex:
        volume = pl.concat(ex.map(lambda d: traded(d).collect(), before))
        cost = pl.concat(ex.map(paid, DAYS))
    name = pl.col("coin").replace_strict(coins)
    binance.write(out / "volume.parquet", volume.with_columns(name).sort("coin", "hour"))
    binance.write(out / "slippage.parquet", cost.with_columns(name).sort("coin", "hour"))
    source = {"books": {str(d): books[d] for d in DAYS}}
    source["candles"] = {str(d): candles[d] for d in before}
    (out / "source.json").write_text(json.dumps(source, indent=1))
    freeze(out)


def ordinary() -> pl.DataFrame:
    """What samples() gives, with the volume and the slippage of the ordinary days."""
    out = frozen(ROOT / ORDINARY[0], ORDINARY[1])
    sizes = [str(s) for s in SIZES]
    at = [datetime(d.year, d.month, d.day, 21, tzinfo=UTC) for d in DAYS]
    hours = pl.read_parquet(out / "volume.parquet")
    traded = pl.concat(
        hours.filter(pl.col("hour").is_between(t - timedelta(days=1), t, "left"))
        .group_by("coin")
        .agg(pl.col("usd").sum(), at=pl.lit(t))
        for t in at
    )
    every = pl.read_parquet(out / "slippage.parquet")
    cost = every.group_by("coin").agg(all_hours=pl.col("1000").mean())
    now = pl.col("1000")
    cost = cost.join(
        every.filter(pl.col("hour").is_in(at))
        .group_by("coin")
        .agg(pl.col(sizes).mean(), thin=now.is_null().sum(), worst=now.max()),
        on="coin",
    )
    first = samples(FIRST_SAMPLES).drop("volume", "thin", "worst", *sizes)
    grid = first.select("coin").join(pl.DataFrame({"at": at}), how="cross")
    grid = grid.with_columns(pl.col("at").dt.cast_time_unit("us"))
    # a contract without trades has no row: its volume that day is zero
    volume = grid.join(traded, on=["coin", "at"], how="left").with_columns(
        pl.col("usd").fill_null(0)
    )
    volume = volume.group_by("coin").agg(
        volume=pl.col("usd").median(), days_under=(pl.col("usd") < MIN_USD).sum()
    )
    return first.join(volume, on="coin").join(cost, on="coin", how="left")


def samples(last: date | None = None) -> pl.DataFrame:
    """Contract -> its order books, volume and interest. Each day counts once (PROTOCOL §37)."""
    day = binance.to_utc("time").dt.date().alias("day")
    df = pl.read_ndjson(ROOT / "books.jsonl", infer_schema_length=None).with_columns(day)
    if last:
        df = df.filter(pl.col("day") <= last)
    if "fee_scale" in df.columns and (df["fee_scale"].cast(pl.Float64) != 1.0).any():
        raise SystemExit("the deployer changed its fees: FEE_BP no longer holds, nothing computed")
    sizes = [str(s) for s in SIZES]
    daily = df.group_by("coin", "day").agg(
        pl.len().alias("samples"),
        pl.col("volume", "interest", "mid").median(),
        pl.col("step", "reduced").last(),
        pl.col(sizes).mean(),
        thin=pl.col("1000").is_null().sum(),
        worst=pl.col("1000").max(),
    )
    return (
        daily.sort("day")
        .group_by("coin")
        .agg(
            pl.len().alias("days"),
            pl.col("samples", "thin").sum(),
            pl.col("volume", "interest", "mid").median(),
            pl.col("step", "reduced").last(),
            pl.col(sizes).mean(),
            pl.col("worst").max(),
            weekdays=(pl.col("day").dt.weekday().is_between(2, 5)).sum(),
        )
    )


def panel() -> dict[str, pl.DataFrame]:
    """Market -> date, excess return and carry, until February 2023."""
    rate = premia.rates(premia._raw(), bonds._raw())
    data = premia.load()
    out = {k: data[k] for k in CONTRACTS if k in data}
    for k, currency in (("SPX", "USD"), ("NKY", "JPY")):
        paid = rate[currency].rename({"rate": "carry"}).with_columns(DIVIDEND - pl.col("carry"))
        out[k] = out[k].sort("date").join_asof(paid.sort("date"), on="date")
    local = pl.col("time").dt.convert_time_zone(markets.NY)
    for k, name in METALS.items():
        bars = markets.scan([name]).filter(local.dt.hour() < 17)
        last = bars.select("time", date=local.dt.date(), value="close").collect().sort("time")
        price = last.group_by("date", maintain_order=True).agg(pl.col("value").last())
        out[k] = premia.financed(price, None, rate["USD"])
    return {k: d.select("date", "excess", "carry").sort("date") for k, d in out.items()}


def ranks(x: np.ndarray, vol: np.ndarray, dollar: bool) -> np.ndarray:
    """Rank less the average one, over the volatility. The dollar is a market with a score of 0."""
    v = np.append(x, 0.0) if dollar else x
    if len(v) < 2:
        return np.zeros(len(x))
    return (v.argsort().argsort() - (len(v) - 1) / 2)[: len(x)] / vol


def positions(data: dict[str, pl.DataFrame], start: date = date(2011, 12, 1)) -> dict:
    """The rule of PROTOCOL §25: the position held during each day, by piece and class.

    Decided at the last close of a month, and traded at the close of the next session of each
    market. `pos` has pieces, classes, days and markets; `x` and `carry`, days and markets.
    """
    names = list(data)
    day = sorted(set().union(*(d["date"].to_list() for d in data.values())))
    grid = pl.DataFrame({"date": day}, {"date": pl.Date})

    def wide(column: str) -> np.ndarray:
        cols = [grid.join(d, on="date", how="left").sort("date")[column] for d in data.values()]
        return np.column_stack([c.cast(pl.Float64).to_numpy() for c in cols])

    raw, seen_carry = wide("excess"), wide("carry")
    x = np.nan_to_num(raw)
    carry = pl.DataFrame(seen_carry).select(pl.all().fill_nan(None).forward_fill()).to_numpy()
    own = [np.flatnonzero(~np.isnan(c)) for c in raw.T]
    group = np.array([CLASS[k] for k in names])
    classes = sorted(set(group))
    pos = np.zeros((len(SHARPE), len(classes), len(day), len(names)))
    ends = [i for i in range(len(day) - 1) if day[i].month != day[i + 1].month and day[i] >= start]
    for e, after in zip(ends, [*ends[1:], len(day) - 1], strict=True):
        past, vol = np.full(len(names), np.nan), np.full(len(names), np.nan)
        for j, sessions in enumerate(own):
            o = sessions[: np.searchsorted(sessions, e, "right")]
            if len(o) > 252 and (day[e] - day[o[-1]]).days <= 10:
                past[j] = np.log1p(x[o[-252:-21], j]).sum()
                vol[j] = max(x[o[-63:], j].std() * 252**0.5, 0.01)
        year = x[max(0, e - 251) : e + 1]

        def scaled(u: np.ndarray, year: np.ndarray = year) -> np.ndarray:
            v = (year @ u.reshape(-1, len(names)).sum(0)).std() * 252**0.5
            return u / v if v > 0 else u

        new = np.zeros((len(SHARPE), len(classes), len(names)))
        for c, name in enumerate(classes):
            m = np.flatnonzero((group == name) & ~np.isnan(past))
            curve = np.array([j for j in m if name != "stock" and names[j] not in METALS], int)
            curve = curve[~np.isnan(carry[e, curve])]
            fx = name == "currency"
            new[0, c, m] = np.sign(past[m]) / vol[m]
            new[1, c, m] = ranks(past[m], vol[m], fx)
            new[2, c, curve] = ranks(carry[e, curve], vol[curve], fx)
            for s in range(len(new)):
                new[s, c] = scaled(new[s, c])
        new = 0.10 * scaled(np.stack([scaled(piece) for piece in new]))
        for j, sessions in enumerate(own):
            a, z = np.searchsorted(sessions, [e, after], "right")
            if a < len(sessions):
                until = sessions[z] if z < len(sessions) else len(day) - 1
                pos[:, :, sessions[a] + 1 : until + 1, j] = new[:, :, j, None]
    return {"names": names, "classes": classes, "day": day, "pos": pos, "x": x, "carry": carry}


def breadth(piece: str, group: str, n: int, r: float) -> float:
    """What is left of a published Sharpe ratio with `n` markets instead of those of its study."""
    wide = WIDEST[piece][group]
    if piece == "trend":
        return min(1.0, (n * (1 + (wide - 1) * r) / (wide * (1 + (n - 1) * r))) ** 0.5)
    return min(1.0, ((n - 1) / (wide - 1)) ** 0.5)


def assumed(vol: dict, count: dict, r: dict, piece_vol: dict, half: bool) -> float:
    """Yearly gain that the studies suppose: volatility of each cell times its Sharpe ratio."""
    total = 0.0
    for s, cells in SHARPE.items():
        gain = 0.0
        for c, sharpe in cells.items():
            if vol.get((s, c)):
                if half:
                    sharpe = HALF.get((s, c), 0.75 * sharpe)
                gain += vol[s, c] * sharpe * breadth(s, c, count[s, c], r[c])
        limit = HALF.get(s, 0.75 * PIECE[s]) if half else PIECE[s]
        total += min(gain, limit * piece_vol[s])
    return total


def rounded(target: np.ndarray, lot: np.ndarray, capital: float) -> np.ndarray:
    """Holdings an account can have: whole size steps, and no order under the minimum."""
    want = np.round(target * capital / lot) * lot
    held, now = np.empty_like(want), np.zeros(target.shape[1])
    for t, w in enumerate(want):
        now = np.where(np.abs(w - now) < MIN_ORDER, now, w)
        held[t] = now
    return held / capital


def correlations(data: dict[str, pl.DataFrame]) -> dict[str, float]:
    """Class -> average correlation of the monthly moves of its markets since 2013. A class with one
    market has none and is left out."""
    out = {}
    everything = {k: (CLASS[k], d) for k, d in data.items()}
    bond = premia.load()  # one bond is held, and four are known
    everything |= {f"{c}10": ("bond", bond[f"{c}10"]) for c in premia.BONDS}
    for c in sorted({c for c, _ in everything.values()}):
        frames = [
            d.filter(pl.col("date") >= SINCE)
            .group_by(month=pl.col("date").dt.truncate("1mo"))
            .agg(pl.col("excess").log1p().sum().alias(k))
            for k, (group, d) in everything.items()
            if group == c
        ]
        if len(frames) < 2:
            continue
        j = frames[0]
        for f in frames[1:]:
            j = j.join(f, on="month")
        m = np.corrcoef(j.drop("month").to_numpy().T)
        out[c] = float(m[np.triu_indices(len(m), 1)].mean())
    return out


def costs(
    data: dict[str, pl.DataFrame],
    rates: dict[str, float],
    depth: pl.DataFrame,
    r: dict[str, float],
    draws: list[dict[str, float]] = (),
) -> dict:
    """Costs by year as a share of the capital at 10 % of volatility, and the assumed gain."""
    b = positions(data)
    on = np.array([d >= SINCE for d in b["day"]])
    names, x, carry = b["names"], b["x"][on], np.nan_to_num(b["carry"][on])
    pos = b["pos"][:, :, on]
    total = pos.sum((0, 1))
    k = 0.10 / ((total * x).sum(1).std() * 252**0.5)
    side = np.array([CONTRACTS[n][1] for n in names])
    ratio = np.array([CONTRACTS[n][2] for n in names])
    held = k * total * side * ratio  # in contracts: the yen turns round
    kept = carry * side  # carry of a long position in the contract
    rate = np.array([rates[CONTRACTS[n][0]] for n in names])
    d = {r["coin"]: r for r in depth.iter_rows(named=True)}
    quotes = [d[CONTRACTS[n][0]] for n in names]
    slip = np.array([q["1000"] for q in quotes])
    fee = np.array([FEE_BP[q["reduced"]] for q in quotes])
    years = len(x) / 252
    traded = np.abs(np.diff(held, axis=0)).sum(0) / years
    trading = {m: (traded * (fee + 1.5 * m * slip)).sum() / 1e4 for m in (1, 3)}
    size = np.abs(held)

    # random sides by month, the same sizes: years of twelve months drawn at random
    month = np.array([d.year * 12 + d.month for d, o in zip(b["day"], on, strict=True) if o])
    flow = size * (rate + kept) / 252
    by_month = np.array([flow[month == m].sum(0) for m in np.unique(month)])
    rng = np.random.default_rng(0)
    pick = by_month[rng.integers(len(by_month), size=(20_000, 12))]
    drawn = (pick * rng.choice([-1, 1], pick.shape)).sum(2).mean(1) + trading[1]

    piece_vol, vol, count = {}, {}, {}
    for s, name in enumerate(SHARPE):
        piece_vol[name] = k * (pos[s].sum(0) * x).sum(1).std() * 252**0.5
        for c, group in enumerate(b["classes"]):
            p = pos[s, c]
            vol[name, group] = k * (p * x).sum(1).std() * 252**0.5
            n = int((np.abs(p).max(0) > 0).sum())
            count[name, group] = n + (group == "currency" and name != "trend")
    lot = np.array([q["step"] * q["mid"] for q in quotes])
    own = total * side * ratio
    move = x * side / ratio  # the fund of long bonds moves twice as much
    whole = (own * move).sum(1).std()
    error = {
        c: float((((rounded(own, lot, c) - own) * move).sum(1)).std() / whole)
        for c in (500, 1_000, 2_500, 5_000, 10_000, 25_000)
    }
    parts = {
        "trading": trading[1],
        "funding": float((held.mean(0) * rate).sum()),
        "interest": float((held * kept).sum(1).mean()),
    }
    paid = [sum(held[:, j].mean() * q[CONTRACTS[n][0]] for j, n in enumerate(names)) for q in draws]
    return {
        "volatility_before_scaling": 0.10 / k,
        "markets": {
            n: {
                "long": held[:, j].clip(0).mean(),
                "short": -held[:, j].clip(None, 0).mean(),
                "traded": traded[j],
                "lot_usd": lot[j],
                "funding": rate[j],
                "funding_paid": held[:, j].mean() * rate[j],
                "interest": (held[:, j] * kept[:, j]).mean(),
                "trading": traded[j] * (fee[j] + 1.5 * slip[j]) / 1e4,
            }
            for j, n in enumerate(names)
        },
        "gross": size.sum(1).mean(),
        "gross_p95": np.quantile(size.sum(1), 0.95),
        "net": held.sum(1).mean(),
        **parts,
        "total": sum(parts.values()),
        "total_3x_slippage": sum(parts.values()) + trading[3] - trading[1],
        "funding_error": float(np.std(paid)) if paid else None,
        "interest_by_piece": {
            s: float((k * pos[i].sum(0) * ratio * carry).sum(1).mean())
            for i, s in enumerate(SHARPE)
        },
        "random_sides": {"mean": drawn.mean(), "p95": np.quantile(drawn, 0.95)},
        "all_long": trading[1]
        + float((size * np.maximum(rate, BASE)).sum(1).mean() + (size * kept).sum(1).mean()),
        "cells": {
            f"{s}, {c}": (v, count[s, c], SHARPE[s].get(c, 0) * breadth(s, c, count[s, c], r[c]))
            for (s, c), v in vol.items()
            if v
        },
        "correlation": r,
        "gain_two_thirds": assumed(vol, count, r, piece_vol, half=False),
        "gain_half": assumed(vol, count, r, piece_vol, half=True),
        "error": error,
    }


def report(depth: pl.DataFrame) -> dict:
    rates, data = yearly(funding()), panel()
    draws = redrawn(funding())
    every = correlations(data)  # for a class with one market held, which has none of its own
    ok = depth.filter(pl.col("volume") >= MIN_USD, pl.col("interest") >= MIN_USD)["coin"].to_list()
    whole = data
    data = {k: data[k] for k in CONTRACTS if CONTRACTS[k][0] in ok}
    books = {
        "decides": data,
        "every contract, liquid or not": whole,
        # added after seeing the first volumes, taken on a weekend: described, never decides
        "every contract but heating oil": {k: d for k, d in whole.items() if k != "HO"},
        "without the Nikkei": {k: d for k, d in data.items() if k != "NKY"},
        "without metals": {k: d for k, d in data.items() if k not in METALS},
    }
    return {
        "complete": depth["days"].min() >= 5 and depth["weekdays"].min() >= 3,  # or no verdict
        "samples": depth.sort("coin").to_dicts(),
        "dropped": sorted({c for c, _, _ in CONTRACTS.values()} - set(ok)),
        **{
            name: costs(d, rates, depth, every | correlations(d), draws)
            for name, d in books.items()
        },
    }


def main() -> None:
    if sys.argv[1:] == ["download"]:
        download()
    elif sys.argv[1:] == ["book"]:
        book()
    elif sys.argv[1:] == ["archive"]:
        archive()
    elif sys.argv[1:] in (["costs"], ["check"]):
        depth = samples() if sys.argv[1] == "costs" else ordinary()
        print(json.dumps(report(depth), indent=1, default=lambda v: round(float(v), 5)))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
