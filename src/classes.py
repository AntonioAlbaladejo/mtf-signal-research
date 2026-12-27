"""H30: two classes of shares of one company that receive the same from it (PROTOCOL §27, DATA §29).

    uv run python -m src.classes download    # spreads quoted in 2013, from the SEC
    uv run python -m src.classes build       # prices of both classes of each company, 20 s
    uv run python -m src.classes quality     # sessions and cases by company, no gains
    uv run python -m src.classes costs       # spread of each class, three ways, and money that fits
    uv run python -m src.classes power       # noise, assumed effect and power of each cell
    uv run python -m src.classes random      # validation on invented prices, logged, first
    uv run python -m src.classes H30         # the map, logged, once

Only H30 prints the gain of the cheap class, or its sign. In the others the noise is measured around
a mean that is never shown.
"""

import math
import sys
import zipfile
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from functools import cache, partial
from multiprocessing import get_context

import numpy as np
import polars as pl

from src import registry, spacs, stocks
from src.cells import chance
from src.data import DATA
from src.insiders import spread_by_clustering
from src.stats import block_bootstrap, bootstrap_test, fdr

ROOT = DATA / "classes"
QUOTES = ROOT / "spreads_2013.zip"
SPREADS = (
    "https://www.sec.gov/files/tm/data/market-structure/spreads-and-depth-individual-security/"
    "spreads_by_individual_security_2013.zip"
)
MAP_END, SEALED = date(2017, 1, 1), date(2024, 1, 1)

# CUSIP of both classes, all the ones they had, and their symbols in 2013 where both were quoted
PAIRS = {
    "21st Century Fox": (("65248E104", "90130A101"), ("65248E203", "90130A200"), "FOXA", "FOX"),
    "Alphabet": (("38259P508", "02079K305"), ("38259P706", "02079K107"), None, None),
    "Baldwin & Lyons": (("057755100",), ("057755209",), "BWINA", "BWINB"),
    "Berkshire Hathaway": (("084670108",), ("084670702",), "BRK.A", "BRK.B"),
    "Blackhawk": (("09238E104",), ("09238E203",), None, None),
    "Blockbuster": (("093679108",), ("093679207",), None, None),
    "Brown-Forman": (("115637100",), ("115637209",), "BF.A", "BF.B"),
    "CBS": (("124857103",), ("124857202",), "CBS.A", "CBS"),
    "Central Garden": (("153527106",), ("153527205",), "CENT", "CENTA"),
    "Comcast": (("20030N101",), ("20030N200",), "CMCSA", "CMCSK"),
    "Discovery": (("25470F104",), ("25470F302",), "DISCA", "DISCK"),
    "Farmer Mac": (("313148108",), ("313148306",), "AGM.A", "AGM"),
    "Gray Television": (("389375106",), ("389375205",), "GTN", "GTN.A"),
    "HEICO": (("422806109",), ("422806208",), "HEI", "HEI.A"),
    "Hubbell": (("443510102",), ("443510201",), "HUB.A", "HUB.B"),
    "IDT": (("448947408",), ("448947507",), None, None),
    "Lennar": (("526057104",), ("526057302",), "LEN", "LEN.B"),
    "Liberty Broadband": (("530307107",), ("530307305",), None, None),
    "Liberty Global": (("530555101", "G5480U104"), ("530555309", "G5480U120"), "LBTYA", "LBTYK"),
    "Liberty Interactive": (("53071M104",), ("53071M203",), "LINTA", "LINTB"),
    "Liberty Media": (("531229102",), ("531229300",), None, None),
    "McCormick": (("579780107",), ("579780206",), "MKC.V", "MKC"),
    "Molex": (("608554101",), ("608554200",), "MOLX", "MOLXA"),
    "Molson Coors": (("60871R100",), ("60871R209",), "TAP.A", "TAP"),
    "News Corp": (("65249B109",), ("65249B208",), "NWSA", "NWS"),
    "Radio One": (("75040P108",), ("75040P405",), "ROIA", "ROIAK"),
    "Reading": (("755408101",), ("755408200",), "RDI", "RDIB"),
    "Rush": (("781846209",), ("781846308",), "RUSHA", "RUSHB"),
    "Seneca Foods": (("817070501",), ("817070105",), "SENEA", "SENEB"),
    "SunPower": (("867652109",), ("867652307",), None, None),
    "Tecumseh": (("878895200",), ("878895101",), "TECUA", "TECUB"),
    "Tronox": (("897051108",), ("897051207",), None, None),
    "Under Armour": (("904311107",), ("904311206",), None, None),
    "Viacom": (("92553P102",), ("92553P201",), "VIA", "VIAB"),
    "Wiley": (("968223206",), ("968223305",), "JW.A", "JW.B"),
    "Zillow": (("98954M101",), ("98954M200",), None, None),
}
HOLDS = (5, 20)
REGISTERED = 5  # the cell with power; the other one counts as p = 1
WINDOW, SPAN = 60, 365  # sessions with both prices in the median, and days they may take
LEAST, MOST = 0.02, 0.25  # separation of a signal; the second is also the largest gain counted
CHEAPEST = 2.0
NEAR = 7  # days to the price before, and from a signal to its entry
LATE = 10  # sessions
SHIFT = 20
FEE = 0.005  # dollars a share and side
LEVEL = 0.05 / len(HOLDS)
THIN = 0.1  # share of the days of 2013 on which a class may go without a valid trade
MAPS, STALE = 1000, 0.3


def reduced(path) -> pl.DataFrame:
    codes = [c for a, b, *_ in PAIRS.values() for c in a + b]
    return stocks.closes(path).filter(pl.col("cusip").is_in(codes)).select("day", "cusip", "price")


def build() -> None:
    """company, leg, session and price. The price of a file is that of the session before."""
    legs = [(c, k, leg) for k, v in PAIRS.items() for leg in (0, 1) for c in v[leg]]
    legs = pl.DataFrame(legs, schema=["cusip", "company", "leg"], orient="row")
    with ProcessPoolExecutor(4, get_context("spawn")) as pool:
        rows = pl.concat(pool.map(reduced, sorted((spacs.ROOT / "fails").glob("*.zip"))))
    before = stocks.session_before(rows["day"].unique().to_list())
    rows = rows.with_columns(session=pl.col("day").replace_strict(before, return_dtype=pl.Date))
    rows = rows.join(legs, on="cusip").sort("day", "cusip")
    rows = rows.unique(["company", "leg", "session"], keep="last")
    rows = rows.select("company", "leg", "session", "price").sort("company", "leg", "session")
    rows.write_parquet(ROOT / "prices.parquet")


def load(end: date = MAP_END) -> pl.DataFrame:
    """The prices of the sessions before `end`. From SEALED on nothing is returned."""
    if end > SEALED:
        raise ValueError(f"sealed from {SEALED}")
    return pl.scan_parquet(ROOT / "prices.parquet").filter(pl.col("session") < end).collect()


class Pair:
    """The sessions on which both classes have a price: day, session number, prices, logarithm of
    their relation, and whether the session is fresh."""

    def __init__(self, days, prices, number):
        """`days` and `prices` of each class, and the number of each session of the market."""
        changed = []
        for d, p in zip(days, prices, strict=True):
            ok = np.zeros(len(d), bool)
            ok[1:] = (np.diff(d) <= NEAR) & (np.diff(p) != 0)
            changed.append(ok)
        self.day, i, j = np.intersect1d(*days, assume_unique=True, return_indices=True)
        self.a, self.b = prices[0][i], prices[1][j]
        self.t = number(self.day)
        self.log = np.log(self.a / self.b)
        self.fresh = changed[0][i] & changed[1][j]
        self.gap = np.full(len(i), np.nan)
        if len(i) > WINDOW:
            past = np.lib.stride_tricks.sliding_window_view(self.log, WINDOW)[:-1]
            near = self.day[WINDOW:] - self.day[:-WINDOW] <= SPAN
            self.gap[WINDOW:] = np.where(near, self.log[WINDOW:] - np.median(past, axis=1), np.nan)

    def exits(self, hold: int) -> np.ndarray:
        """Position of the exit of an entry on each session; itself if there is no later price."""
        n = np.arange(len(self.t))
        end = np.searchsorted(self.t, self.t + hold)
        last = np.maximum(end - 1, n)
        late = self.t[np.minimum(end, len(n) - 1)] - self.t - hold > LATE
        return np.where((end == len(n)) | late, last, end)

    def cases(self, hold: int, delay: int = 0) -> tuple[np.ndarray, np.ndarray]:
        """Entries, and +1 if the first class was the dear one."""
        out, side, free, exits = [], [], 0, self.exits(hold)
        size = np.abs(self.gap)
        usable = self.fresh & (size > LEAST) & (size <= MOST)
        usable &= np.minimum(self.a, self.b) >= CHEAPEST
        fresh = np.flatnonzero(self.fresh)
        for k in np.flatnonzero(usable):
            if k < free:
                continue
            e = k
            for _ in range(delay + 1):
                j = np.searchsorted(fresh, e, "right")
                if j == len(fresh) or self.day[fresh[j]] - self.day[e] > NEAR:
                    break
                e = fresh[j]
            else:
                out.append(e)
                side.append(np.sign(self.gap[k]))
                free = max(exits[e], e + 1)
        return np.array(out, int), np.array(side)

    def moves(self, hold: int) -> np.ndarray:
        """Change of the logarithm from each session to the exit of an entry on it."""
        return np.clip(self.log[self.exits(hold)] - self.log, -MOST, MOST)


def pairs(prices: pl.DataFrame) -> dict[str, Pair]:
    every = prices["session"].unique().sort().cast(pl.Int32).to_numpy()
    out = {}
    for name in sorted(set(prices["company"])):
        legs = [prices.filter(pl.col("company") == name, pl.col("leg") == k) for k in (0, 1)]
        days = [x["session"].cast(pl.Int32).to_numpy() for x in legs]
        out[name] = Pair(
            days, [x["price"].to_numpy() for x in legs], partial(np.searchsorted, every)
        )
    return out


@cache
def thin() -> frozenset[str]:
    """Companies with a class that often went without trades: its price can move without one."""
    symbols = set(quotes().filter(pl.col("untraded") > THIN)["symbol"])
    return frozenset(k for k, v in PAIRS.items() if symbols & set(v[2:]))


def market() -> tuple[pl.DataFrame, dict[str, Pair]]:
    """What the map reads: the prices until its end, and the pairs that can have cases."""
    prices = load()
    return prices, {k: p for k, p in pairs(prices).items() if k not in thin()}


def cell(book: dict[str, Pair], hold: int, delay: int = 0) -> tuple[pl.DataFrame, list]:
    """The cases of a cell with the gain `d` of the cheap class, and what moves them in time."""
    rows, parts = [], []
    for name, p in book.items():
        e, side = p.cases(hold, delay)
        if len(e):
            moves = p.moves(hold)
            exits = p.exits(hold)
            rows.append(pl.DataFrame({
                "company": name, "session": p.day[e], "d": -side * moves[e],
                "gap": np.abs(p.gap[e]), "a": p.a[e], "b": p.b[e],
                "on_time": p.t[exits[e]] >= p.t[e] + hold, "none": exits[e] == e, "side": side,
            }))  # fmt: skip
            parts.append((e, side, moves))
    table = pl.concat(rows).with_columns(pl.col("session").cast(pl.Int32).cast(pl.Date))
    return table.with_columns(month=pl.col("session").dt.truncate("1mo")), parts


def displaced(parts: list, reps: int, seed: int = 0) -> np.ndarray:
    """Means of the same entries and sides moved along the sessions of each pair, end to end."""
    rng, total = np.random.default_rng(seed), np.zeros(reps)
    for e, side, moves in parts:
        by = rng.integers(SHIFT, len(moves) - SHIFT, reps, endpoint=True)
        total += (-side * moves[(e + by[:, None]) % len(moves)]).sum(axis=1)
    return total / sum(len(e) for e, *_ in parts)


def errors(d: pl.DataFrame, parts: list, reps: int = 10_000) -> dict[str, float]:
    centred = d["d"] - d["d"].mean()
    return {
        "months": float(block_bootstrap(centred, d["month"], reps).std()),
        "companies": float(block_bootstrap(centred, d["company"], reps).std()),
        "displaced": float(displaced(parts, reps).std()),
    }


def test(d: pl.DataFrame, parts: list, reps: int = 10_000) -> dict[str, float]:
    """Mean gain and the three p-values of §27; the largest is the one that counts."""
    mean, moved = d["d"].mean(), displaced(parts, reps)
    p = {k: bootstrap_test(d["d"], d[k], "two-sided", reps)["p"] for k in ("month", "company")}
    p["displaced"] = float((1 + (np.abs(moved) >= abs(mean)).sum()) / (1 + reps))
    return {"mean": mean, **p, "p": max(p.values())}


def made_up(book: dict[str, Pair], prices: pl.DataFrame, rng, back: float = 0.0) -> dict:
    """The same pairs and days with invented prices. The relation of both is a walk, which returns a
    share `back` of its distance each session: zero is the case with nothing to gain. The class
    with fewer prices repeats its last one on STALE of the sessions."""
    every = prices["session"].unique().sort().cast(pl.Int32).to_numpy()
    tails = lambda n: rng.standard_t(3, n) / math.sqrt(3)  # noqa: E731
    out = {}
    for name, p in book.items():
        steps = np.diff(p.log) / np.sqrt(np.diff(p.t))
        noise = 1.4826 * np.median(np.abs(steps - np.median(steps))) * tails(len(every))
        apart = np.empty(len(every))
        x = 0.0
        for i, v in enumerate(noise):
            apart[i] = x = (1 - back) * x + v
        value = np.cumsum(0.02 * tails(len(every)))
        value += math.log(30) - value.mean()
        full = [value, value + apart]
        days = [
            np.searchsorted(every, prices.filter(pl.col("company") == name, pl.col("leg") == k)[
                "session"].cast(pl.Int32).to_numpy()) for k in (0, 1)
        ]  # fmt: skip
        thin = int(len(days[1]) < len(days[0]))
        thin = thin if len(days[0]) != len(days[1]) else 1
        traded = rng.random(len(every)) >= STALE
        traded[0] = True
        full[thin] = full[thin][np.maximum.accumulate(np.where(traded, np.arange(len(every)), 0))]
        out[name] = Pair([every[d] for d in days],
                         [np.round(np.exp(f[d]), 4) for f, d in zip(full, days, strict=True)],
                         partial(np.searchsorted, every))  # fmt: skip
    return out


def one_map(seed: int, back: float = 0.0, reps: int = 1000) -> dict:
    prices, book = market()
    book = made_up(book, prices, np.random.default_rng(seed), back)
    return {h: test(*cell(book, h), reps) for h in HOLDS}


def summary(maps: list[dict]) -> dict:
    """Share of maps with p below 0.05 in each cell, and with any discovery, against its limit."""
    limit = 0.05 + 1.64 * math.sqrt(0.05 * 0.95 / len(maps))
    out = {str(h): float(np.mean([m[h]["p"] < 0.05 for m in maps])) for h in HOLDS}
    out["any"] = float(np.mean([any(fdr([m[h]["p"] for h in HOLDS])) for m in maps]))
    return out | {"limit": limit, "passed": all(v <= limit for v in out.values())}


@cache
def quotes() -> pl.DataFrame:
    """Median over 2013 of the relative quoted spread and of the shares traded, by symbol."""
    wanted, parts = [s for v in PAIRS.values() for s in v[2:] if s], []
    with zipfile.ZipFile(QUOTES) as z:
        for name in z.namelist():
            if name.endswith("_qes.csv"):
                day = pl.read_csv(z.read(name), infer_schema=False)
                day = day.rename(str.strip).filter(pl.col("Ticker").is_in(wanted))
                parts.append(day.select("Ticker", *(
                    pl.col(c).str.strip_chars().cast(pl.Float64, strict=False)
                    for c in ("TradeObs", "TradeVol", "TWRQSpread"))))  # fmt: skip
    return (
        pl.concat(parts)
        .group_by(symbol="Ticker")
        .agg(quoted=pl.col("TWRQSpread").filter(pl.col("TWRQSpread") > 0).median(),
             volume=pl.col("TradeVol").median(), untraded=(pl.col("TradeObs") == 0).mean(),
             days=pl.len())
    )  # fmt: skip


def spreads(prices: pl.DataFrame) -> pl.DataFrame:
    """Relative spread of each class: quoted in 2013, and the two estimates of `src.insiders`."""
    every = prices["session"].unique().sort().to_frame().with_row_index("t")
    own = pl.col("price").log().diff().over("company", "leg", order_by="session")
    near = pl.col("t").cast(pl.Int64).diff().over("company", "leg", order_by="session") == 1
    x = prices.join(every, on="session").sort("company", "leg", "session")
    x = x.with_columns(move=pl.when(near).then(own).clip(-0.1, 0.1))
    x = x.with_columns(move=pl.col("move") - pl.col("move").mean().over("session"))
    x = x.with_columns(before=pl.col("move").shift().over("company", "leg", order_by="session"))
    x = x.filter(pl.col("price") >= CHEAPEST)
    out = []
    for (name, leg), g in x.group_by("company", "leg", maintain_order=True):
        middle = g["price"].median()
        cents = (g["price"] * 100).round().cast(pl.Int64).to_numpy()
        cov = g.select(pl.cov("move", "before")).item() or 0.0
        out.append((name, leg, PAIRS[name][2 + leg], middle, spread_by_clustering(cents) / middle,
                    2 * math.sqrt(max(-cov, 0)), 0.01 / middle))  # fmt: skip
    head = ["company", "leg", "symbol", "price", "clustering", "reversal", "cent"]
    table = pl.DataFrame(out, schema=head, orient="row").join(quotes(), on="symbol", how="left")
    larger = pl.max_horizontal("clustering", "reversal", "cent")
    return table.with_columns(spread=pl.coalesce("quoted", larger), estimate=larger,
                              money=0.01 * pl.col("volume") * pl.col("price"))  # fmt: skip


def cost(d: pl.DataFrame, table: pl.DataFrame, column: str = "spread") -> pl.Series:
    """Cost of changing the dear class for the cheap one in each case."""
    both = table.group_by("company").agg(half=pl.col(column).mean())
    fee = FEE / pl.col("a") + FEE / pl.col("b")
    return d.join(both, on="company", maintain_order="left").select(pl.col("half") + fee)["half"]


def random() -> None:
    """The validation of §27, on invented prices. It is logged, and runs once."""
    with ProcessPoolExecutor(4, get_context("spawn")) as pool:
        out = summary(list(pool.map(one_map, range(MAPS), chunksize=20)))
    registry.log("validation", "H30.random", {"maps": MAPS, "stale": STALE, "holds": HOLDS}, out)
    print(out)


def legs(d: pl.DataFrame, prices: pl.DataFrame, book: dict[str, Pair]) -> pl.DataFrame:
    """The gain of each case split in two: what the cheap class rises and what the dear one falls,
    each against the mean move of all the shares of the list in the same sessions. A class that
    moves more than MOST, as in a split of both, has no value."""
    every = prices["session"].unique().sort().to_frame().with_row_index("t")
    x = prices.join(every, on="session").sort("company", "leg", "t")
    x = x.with_columns(
        near=pl.col("t").cast(pl.Int64).diff().over("company", "leg") == 1,
        move=pl.col("price").log().diff().over("company", "leg").clip(-0.1, 0.1),
    )
    daily = every.join(x.filter("near").group_by("t").agg("move"), on="t", how="left").sort("t")
    index = np.cumsum(daily["move"].list.mean().fill_null(0).to_numpy())
    rows = []
    for name, day, side in d.select("company", "session", "side").iter_rows():
        p = book[name]
        e = np.searchsorted(p.day, (day - date(1970, 1, 1)).days)
        out = p.exits(REGISTERED)[e]
        market = index[p.t[out]] - index[p.t[e]]
        a, b = (math.log(v[out] / v[e]) - market for v in (p.a, p.b))
        cheap, dear = (b, a) if side > 0 else (a, b)
        ok = max(abs(a), abs(b)) <= MOST
        rows.append((cheap, -dear) if ok else (None, None))
    return d.hstack(pl.DataFrame(rows, schema=["cheap", "dear"], orient="row"))


def evaluate(prices: pl.DataFrame, book: dict[str, Pair], reps: int = 10_000) -> dict:
    """The test, the answers and checks of §27 for the registered cell, and what is described."""
    d, parts = cell(book, REGISTERED)
    later = cell(book, REGISTERED, 1)[0]
    out, paid = test(d, parts, reps), cost(d, spreads(prices))
    by = {k: d.group_by(v).agg(n=pl.len(), mean=pl.col("d").mean(), sum=pl.col("d").sum()).sort(k)
          for k, v in (("year", pl.col("session").dt.year().alias("year")),
                       ("company", "company"))}  # fmt: skip
    often = by["company"].filter(pl.col("n") >= 5)
    top = by["company"].sort("sum", descending=True)["company"][:3].to_list()
    rest = d.filter(~pl.col("company").is_in(top))
    answers = {
        "found": fdr([out["p"], 1.0])[0] and out["mean"] > 0,
        "stable": bool(min((t["mean"] > 0).mean() for t in (by["year"], often)) >= 2 / 3),
        "pays": out["mean"] > paid.mean(),
        "not_stale": later["d"].mean() > 0,
        "not_three": rest["d"].mean() > 0,
    }
    symbols = quotes()
    names = {
        k: {k for k, v in PAIRS.items() if set(v[2:]) <= set(s["symbol"])}
        for k, s in (("quoted", symbols), ("daily", symbols.filter(pl.col("untraded") == 0)))
    }
    quoted, daily = (pl.col("company").is_in(list(names[k])) for k in ("quoted", "daily"))
    months = d.group_by("month").agg(pl.col("d").sum()).sort("d", descending=True)["month"][:3]
    d = legs(d, prices, book).with_columns(paid=paid)
    split = d.drop_nulls("cheap")
    views = {
        "all": d, "one fresh session later": later, "without the first three companies": rest,
        "companies with a quote": d.filter(quoted), "companies without it": d.filter(~quoted),
        "both classes trade every day": d.filter(daily),
        "without the 3 best months": d.filter(~pl.col("month").is_in(months.to_list())),
        "with an exit on time": d.filter("on_time"),
        "the cheap class rises": split.with_columns(d="cheap"),
        "the dear class falls": split.with_columns(d="dear"),
    }  # fmt: skip
    without = [d.filter(pl.col("company") != k)["d"].mean() for k in by["company"]["company"]]
    return out | {
        "cases": d.height, "cost": paid.mean(), "answers": answers, "all": all(answers.values()),
        "cost_quoted": d.filter(quoted)["paid"].mean(), "first_three": top,
        "best_months": [str(m) for m in months],
        "without_one_company": [min(without), max(without)],
        "years": by["year"].rows(), "companies": by["company"].rows(),
        "described": {
            k: {b: bootstrap_test(v["d"], v[b], "two-sided", reps) for b in ("month", "company")}
            for k, v in views.items()
        },
    }  # fmt: skip


def h30() -> None:
    """The map. It needs its validation, and runs once."""
    records = registry.records()
    last = [r["results"] for r in records if r["hypothesis"] == "H30.random"]
    if not last or not last[-1]["passed"]:
        raise SystemExit("the validation on invented prices did not pass")
    if any(r["hypothesis"] == "H30" for r in records):
        raise SystemExit("H30 has already run")
    out = evaluate(*market())
    registry.log("map", "H30", {"hold": REGISTERED, "end": MAP_END, "reps": 10_000}, out)
    for k, v in out.items():
        if k != "described":
            print(k, v)
    for k, v in out["described"].items():
        for b, t in v.items():
            bp = [f"{1e4 * t[x]:7.1f}" for x in ("effect", "ci_low", "ci_high")]
            print(f"{k:36}{b:8}", *bp, f"p {t['p']:.4f} n {t['n']}")


def quality() -> None:
    (prices, book), out = market(), []
    cells = {h: cell(book, h)[0] for h in HOLDS}
    for name, p in pairs(prices).items():
        n = [c.filter(pl.col("company") == name) for c in cells.values()]
        big = np.abs(p.gap) > LEAST
        out.append((name, len(p.t), str(date.fromordinal(719163 + int(p.day[0]))),
                    str(date.fromordinal(719163 + int(p.day[-1]))), 100 * p.fresh.mean(),
                    int(big.sum()), int((big & ~p.fresh).sum()), *(x.height for x in n),
                    1e4 * (n[0]["gap"].median() or 0)))  # fmt: skip
    head = ["company", "both", "from", "to", "fresh_pct", "apart", "not_fresh", "cases_5",
            "cases_20", "gap_bp"]  # fmt: skip
    with pl.Config(tbl_rows=-1, tbl_cols=-1, tbl_width_chars=150, float_precision=0):
        print(pl.DataFrame(out, schema=head, orient="row"))
        for h, c in cells.items():
            print(h, "sessions: cases", c.height, "companies", c["company"].n_unique(), "late or",
                  "missing exits", (~c["on_time"]).sum(), "with no later price", c["none"].sum(),
                  "one session later", cell(book, h, 1)[0].height)  # fmt: skip
            print(c.group_by(year=pl.col("session").dt.year()).len().sort("year").rows())


def costs() -> None:
    table = spreads(load())
    bp = ["clustering", "reversal", "quoted", "spread"]
    with pl.Config(tbl_rows=-1, tbl_cols=-1, tbl_width_chars=150, float_precision=1):
        print(table.select("company", "leg", "symbol", "price", pl.col(bp) * 1e4,
                           untraded_pct=100 * pl.col("untraded"),
                           money_k=pl.col("money") / 1e3))  # fmt: skip


def power() -> None:
    prices, book = market()
    table, out = spreads(prices), []
    for h in HOLDS:
        d, parts = cell(book, h)
        e, paid = errors(d, parts), cost(d, table)
        error = max(e.values())
        out.append((h, d.height, d["company"].n_unique(), d["month"].n_unique(),
                    *(1e4 * v for v in e.values()), 1e4 * paid.mean(), 1e4 * paid.median(),
                    2e4 * paid.mean(), 100 * chance(2 * paid.mean(), error, LEVEL),
                    100 * chance(2 * cost(d, table, "clustering").mean(), error, LEVEL),
                    100 * chance(2 * cost(d, table, "estimate").mean(), error, LEVEL),
                    100 * chance(2 * paid.median(), error, LEVEL)))  # fmt: skip
    head = ["hold", "cases", "companies", "months", "by_months", "by_companies", "displaced",
            "cost", "median_cost", "assumed", "power", "with_clustering", "with_estimates",
            "with_median"]  # fmt: skip
    with pl.Config(tbl_rows=-1, tbl_cols=-1, tbl_width_chars=170, float_precision=1):
        print(pl.DataFrame(out, schema=head, orient="row"))


if __name__ == "__main__":
    {"download": lambda: spacs.fetch(QUOTES, SPREADS), "build": build, "quality": quality,
     "costs": costs, "power": power, "random": random, "H30": h30}[sys.argv[1]]()  # fmt: skip
