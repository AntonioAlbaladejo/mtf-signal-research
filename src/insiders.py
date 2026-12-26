"""Shares that insiders buy, against similar shares of the same day (PROTOCOL §20, DATA §22).

    uv run python -m src.insiders quality    # purchases, coverage and matches by year, no gains
    uv run python -m src.insiders bias       # do days with a price differ? Shares not bought only
    uv run python -m src.insiders costs      # round trip by price and size, two methods
    uv run python -m src.insiders power      # chance that the map finds the effect of each cell

No mean gain of the purchases is computed, nor its sign. The noise of the power is measured around
a mean that is never shown.
"""

import math
import sys
from datetime import date

import numpy as np
import polars as pl

from src.cells import chance
from src.stats import N, block_bootstrap
from src.stocks import FORMS, day, form, load

START = date(2009, 10, 1)
LEAST, CHEAPEST = 10_000, 2.0  # dollars bought in one form, and dollars a share
ON_TIME = 3  # weekdays from the trade to the form: two business days and a possible holiday
TOGETHER = QUIET = 30  # days: two people within them, and no other event of the company before
WAIT = 10  # days to find the first price after the form
TERMS = {"1m": 30, "3m": 91}
LATE = 14  # days to find the price at the end of the term, or at its start three months before
PLACES = 4
PUBLISHED = 0.0042  # a month, before costs (PROTOCOL §20)
KEPT = 2 / 3
MIN_CONTROLS = 5
CAP = 1.0  # largest gain counted, for purchases and controls alike
COMMISSION = 0.01  # dollars a share, both ways
MATCH = ["session", "past_bin", "price_bin", "size_bin"]
SEEN = ["month", "cover_bin", "since_bin"]  # second control: how often the share has a price


def number(column: str) -> pl.Expr:
    return pl.col(column).cast(pl.Float64, strict=False)


def purchases() -> pl.DataFrame:
    """Forms that count: company, day of filing, person, dollars and mean price."""
    parts = []
    for path in sorted(FORMS.glob("*.zip")):
        forms = form(path, "SUBMISSION").filter(pl.col("DOCUMENT_TYPE") == "4")
        forms = forms.select("ACCESSION_NUMBER", filed=day("FILING_DATE"),
                             cik=pl.col("ISSUERCIK").cast(pl.Int64, strict=False))  # fmt: skip
        people = (
            form(path, "REPORTINGOWNER")
            .filter(pl.col("RPTOWNER_RELATIONSHIP").str.contains("Officer|Director"))
            .group_by("ACCESSION_NUMBER")
            .agg(person=pl.col("RPTOWNERCIK").min())
        )
        trades = (
            form(path, "NONDERIV_TRANS")
            .filter(
                pl.col("TRANS_CODE") == "P",
                pl.col("TRANS_ACQUIRED_DISP_CD") == "A",
                ~pl.col("EQUITY_SWAP_INVOLVED").fill_null("0").is_in(["1", "true"]),
            )
            .select("ACCESSION_NUMBER", traded=day("TRANS_DATE"), n=number("TRANS_SHARES"),
                    price=number("TRANS_PRICEPERSHARE"))
            .filter(pl.col("n") > 0, pl.col("price") > 0)
        )  # fmt: skip
        parts.append(trades.join(forms, on="ACCESSION_NUMBER").join(people, on="ACCESSION_NUMBER"))
    return qualified(pl.concat(parts).drop_nulls())


def qualified(trades: pl.DataFrame) -> pl.DataFrame:
    """One row per form that meets the rule. The same trades declared by two people, such as a fund
    and its director, are one purchase of one person."""
    late = pl.business_day_count("traded", "filed")
    return (
        trades.filter(late.is_between(0, ON_TIME), pl.col("traded") <= pl.col("filed"))
        .group_by("ACCESSION_NUMBER", "cik", "filed", "person")
        .agg(usd=(pl.col("n") * pl.col("price")).sum(), n=pl.col("n").sum(),
             traded=pl.col("traded").max())
        .with_columns(price=pl.col("usd") / pl.col("n"))
        .filter(pl.col("usd") >= LEAST, pl.col("price") >= CHEAPEST)
        .sort("filed", "person", "ACCESSION_NUMBER")
        .unique(["cik", "traded", "n"], keep="first", maintain_order=True)
        .select("cik", "filed", "person", "usd", "price")
    )  # fmt: skip


def events(bought: pl.DataFrame) -> pl.DataFrame:
    """The days that open each cell: `any` form, or the second person `together` within a month. A
    company does not open the same cell again until a month passes without its signal."""
    out = []
    for (cik,), g in bought.sort("filed").group_by("cik", maintain_order=True):
        last = {"any": date.min, "together": date.min}
        recent: dict[str, date] = {}
        for filed, person in g.select("filed", "person").iter_rows():
            recent[person] = filed
            near = sum((filed - d).days < TOGETHER for d in recent.values())
            for cell, on in (("any", True), ("together", near >= 2)):
                if on:
                    if (filed - last[cell]).days > QUIET:
                        out.append((cell, cik, filed))
                    last[cell] = filed
    return pl.DataFrame(out, schema=["cell", "cik", "filed"], orient="row")


def entries(opened: pl.DataFrame, prices: pl.DataFrame) -> pl.DataFrame:
    """The first price of a session after the day of the form, if there is one within WAIT days."""
    after = opened.with_columns(k=pl.col("filed") + pl.duration(days=1)).sort("k")
    quotes = prices.select("cik", "session").sort("session")
    return after.join_asof(quotes, left_on="k", right_on="session", by="cik", strategy="forward",
                           tolerance=f"{WAIT}d", check_sortedness=False).drop("k")  # fmt: skip


def outcomes(prices: pl.DataFrame) -> pl.DataFrame:
    """Every price as a possible entry: gain of the three months before, and at the end of each
    term, with how it ended: `priced`, or `last` if it is the last price before the end. A term
    that ends after the data is null."""
    end = prices["session"].max()
    rows = prices.select("cik", "session", "price", "adjusted", "shares").sort("session")
    n = pl.int_range(pl.len()).over("cik", order_by="session")
    days = rows["session"].unique().sort().to_frame().with_row_index("t")
    since = (pl.col("t") - pl.col("t").shift()).over("cik", order_by="session")
    rows = rows.join(days.cast({"t": pl.Int64}), on="session").sort("session")
    rows = rows.with_columns(n=n, since=since)
    quote = rows.select("cik", then="session", value="adjusted", m="n", mt="t")

    def at(rows: pl.DataFrame, shift: int, side: str, limit: str | None) -> pl.DataFrame:
        k = rows.with_columns(k=pl.col("session") + pl.duration(days=shift)).sort("k")
        k = k.join_asof(quote, left_on="k", right_on="then", by="cik", strategy=side,
                        tolerance=limit, check_sortedness=False)  # fmt: skip
        return k.drop("k")

    rows = at(rows, -91, "backward", f"{LATE}d")
    rows = rows.with_columns(
        past=(pl.col("adjusted") / pl.col("value")).log(),
        cover=(pl.col("n") - pl.col("m")) / (pl.col("t") - pl.col("mt")),
    ).drop("then", "value", "m", "mt")
    for name, term in TERMS.items():
        rows = at(rows, term, "forward", f"{LATE}d").rename({"value": "a", "then": "ta"})
        rows = at(rows.drop("m", "mt"), term, "backward", None).drop("m", "mt")
        moved = pl.coalesce("a", "value") / pl.col("adjusted") - 1
        open_ = pl.col("session") + pl.duration(days=term + LATE) <= end
        rows = rows.with_columns(
            pl.when(open_).then(moved.clip(upper_bound=CAP)).alias(name),
            pl.when(open_)
            .then(
                pl.when(pl.col("a").is_not_null())
                .then(pl.lit("priced"))
                .when(pl.col("then") > pl.col("session"))
                .then(pl.lit("last"))
                .otherwise(pl.lit("none"))
            )
            .alias(f"{name}_end"),
            (pl.col("ta") - pl.col("session")).dt.total_days().alias(f"{name}_days"),
        ).drop("a", "ta", "then", "value")
    return rows


def matched(rows: pl.DataFrame, bought: pl.DataFrame) -> pl.DataFrame:
    """Groups of similar shares on each session, over the prices that can be used, and whether an
    insider had bought within three months."""
    rows = rows.filter(pl.col("price") >= CHEAPEST, pl.col("past").is_not_null())
    cap = pl.col("price") * pl.col("shares")

    def bins(x: pl.Expr, n: int) -> pl.Expr:
        return ((x.rank("ordinal") - 1) * n // x.count()).over("session").cast(pl.Int8)

    rows = rows.with_columns(
        cap=cap,
        past_bin=bins(pl.col("past"), 5),
        price_bin=bins(pl.col("price"), 3),
        size_bin=bins(cap, 5).fill_null(-1),
        month=pl.col("session").dt.truncate("1mo"),
        cover_bin=pl.col("cover").bin_intervals([0.25, 0.5, 0.75, 0.9], labels=False),
        since_bin=pl.col("since").bin_intervals([2, 4], labels=False).fill_null(3),
    ).sort("session")
    last = bought.select("cik", filed="filed").unique().sort("filed")
    rows = rows.join_asof(last, left_on="session", right_on="filed", by="cik",
                          tolerance="91d", check_sortedness=False)  # fmt: skip
    return rows.with_columns(bought=pl.col("filed").is_not_null()).drop("filed")


def panel() -> tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame]:
    """Forms, events with their entry, and all the shares of each session with their controls."""
    prices, bought = load(), purchases()
    opened = entries(events(bought).filter(pl.col("filed") >= START), prices)
    rows = matched(outcomes(prices).filter(pl.col("session") > START), bought)
    return bought, opened, compared(rows)


def compared(rows: pl.DataFrame) -> pl.DataFrame:
    """Adds `<term>_first`, the gain over the mean of the group on that session, and `<term>_d`,
    which also takes away what shares with a price as often gained over theirs that month. Both
    controls are only shares that no insider bought."""
    for keys, before, after in ((MATCH, "", "_first"), (SEEN, "_first", "_d")):
        usable = {t: pl.col(f"{t}{before}").filter(~pl.col("bought")) for t in TERMS}
        means = rows.group_by(keys).agg(
            *[x.mean().alias(f"{t}_mean") for t, x in usable.items()],
            *[x.count().alias(f"{t}_n") for t, x in usable.items()],
        )
        rows = rows.join(means, on=keys, how="left").with_columns(
            pl.when(pl.col(f"{t}_n") >= MIN_CONTROLS)
            .then(pl.col(f"{t}{before}") - pl.col(f"{t}_mean"))
            .alias(f"{t}{after}")
            for t in TERMS
        )
        rows = rows.drop(f"{t}_{x}" for t in TERMS for x in ("mean", "n"))
    return rows


def cell(rows: pl.DataFrame, opened: pl.DataFrame, name: str, term: str) -> pl.DataFrame:
    """The events of one cell that have controls, with the gain over them in `d`."""
    found = opened.filter(pl.col("cell") == name).join(rows, on=["cik", "session"])
    return found.with_columns(d=pl.col(f"{term}_d")).drop_nulls("d")


def noise(d: pl.DataFrame, term: str) -> float:
    """Standard error of the mean, by months, or by quarters when the terms overlap."""
    blocks = d["session"].dt.truncate("1mo" if term == "1m" else "1q")
    return float(block_bootstrap(d["d"] - d["d"].mean(), blocks, 5000).std())


def quality() -> None:
    bought, opened, rows = panel()
    every = events(bought)
    year = pl.col("filed").dt.year().alias("year")
    table = bought.group_by(year).agg(forms=pl.len(), companies=pl.col("cik").n_unique())
    for name in ("any", "together"):
        e = opened.filter(pl.col("cell") == name)
        for what, x in (
            ("", every.filter(pl.col("cell") == name)),
            ("_priced", e.drop_nulls("session")),
            ("_matched", cell(rows, opened, name, "1m")),
        ):
            n = x.group_by(year).agg(pl.len().alias(name + what))
            table = table.join(n, on="year", how="left")
    ends = []
    for t in TERMS:
        for name, x in (
            ("any", cell(rows, opened, "any", t)),
            ("together", cell(rows, opened, "together", t)),
            ("not bought", rows.filter(~pl.col("bought"), pl.col(t).is_not_null())),
        ):
            how = [100 * (x[f"{t}_end"] == h).mean() for h in ("priced", "last", "none")]
            size = x["cap"].median() / 1e6, 100 * x["cap"].is_null().mean()
            ends.append((t, name, x.height, *how, x["cover"].median(), *size, x["price"].median()))
    head = ["term", "shares", "n", "priced_pct", "last_pct", "none_pct", "cover", "cap_m",
            "no_size_pct", "price"]  # fmt: skip
    with pl.Config(tbl_rows=-1, tbl_cols=-1, tbl_width_chars=170, float_precision=3):
        print(table.sort("year"))
        print(pl.DataFrame(ends, schema=head, orient="row"))


def bias() -> None:
    """Shares that no insider bought against their controls, by how often they have a price: with
    the first control alone and with both. The last rows weight them like the purchases."""
    _, opened, rows = panel()
    out = []
    for t, term in TERMS.items():
        late = (pl.col(f"{t}_days") - term).bin_intervals([1, 4, 8], labels=False)
        rows = rows.with_columns(late=late.cast(pl.Int32).fill_null(-1))
        free = rows.filter(~pl.col("bought")).drop_nulls(f"{t}_d")
        mine = cell(rows, opened, "any", t)
        groups = (["cover_bin"], ["since_bin"], ["late"], ["size_bin"],
                  ["past_bin", "price_bin", "size_bin", "cover_bin", "since_bin"])  # fmt: skip
        for by in groups:
            ours = mine.group_by(by).agg(w=pl.len() / mine.height)
            share = free.group_by(by).agg(v=pl.len() / free.height).join(ours, on=by, how="left")
            if len(by) == 1:
                for g, v, w in share.sort(by).iter_rows():
                    x = free.filter(pl.col(by[0]) == g)
                    out.append((t, by[0], g, x.height, 100 * v, 100 * (w or 0), *both(x, t)))
            x = free.join(share.with_columns(w=pl.col("w").fill_null(0) / pl.col("v")), on=by)
            what = by[0] if len(by) == 1 else "all but late"
            out.append((t, what + ", as the purchases", None, x.height, None, None, *both(x, t)))
    head = ["term", "by", "group", "n", "not_bought_pct", "bought_pct", "first_bp", "both_bp",
            "error_bp"]  # fmt: skip
    with pl.Config(tbl_rows=-1, tbl_cols=-1, tbl_width_chars=170, fmt_str_lengths=40,
                   float_precision=1):  # fmt: skip
        print(pl.DataFrame(out, schema=head, orient="row"))


def both(x: pl.DataFrame, t: str) -> tuple[float, float, float]:
    """Mean gain in basis points under one control and under both, and the error of the second."""
    w = x["w"] if "w" in x.columns else 1
    first, d = (1e4 * w * x[f"{t}_{c}"] for c in ("first", "d"))
    return (
        first.mean(),
        d.mean(),
        float(block_bootstrap(d, x["session"].dt.truncate("1q"), 500).std()),
    )


# cents of each possible spread, and the prices that only it and the smaller ones can give
GRIDS = (1, 5, 10, 25, 100)


def spread_by_clustering(cents: np.ndarray) -> float:
    """Mean spread in dollars from the round prices of the closes (Holden 2009, effective tick).

    A spread of ten cents leaves prices in multiples of ten. The share of closes on each kind of
    round price gives the share of each spread, from the finest grid to the coarsest."""
    largest = [max(g for g in GRIDS if c % g == 0) for c in range(100)]
    seen = np.bincount(cents % 100, minlength=100) / len(cents)
    seen = np.array([sum(seen[c] for c in range(100) if largest[c] == g) for g in GRIDS])
    left, mean = 1.0, 0.0
    for i, g in enumerate(GRIDS):
        on = np.array([sum(largest[c] == h for c in range(0, 100, g)) for h in GRIDS]) * g / 100
        share = left if g == GRIDS[-1] else min(max(seen[i] / on[i], 0), left)
        seen = seen - share * on
        left -= share
        mean += share * g / 100
    return mean


def costs(rows: pl.DataFrame, opened: pl.DataFrame, *keys: str) -> pl.DataFrame:
    """Round trip of the shares that insiders buy, in basis points, by `keys` among band, size and
    year: the larger of two estimates of the spread, never under a cent, plus the commission."""
    ours = opened.filter(pl.col("cell") == "any").drop_nulls("session")
    price = pl.col("price").bin_intervals(
        [5, 10, 20, 50], labels=["2-5", "5-10", "10-20", "20-50", ">50"]
    )
    size = pl.col("cap").bin_intervals(
        [1e8, 5e8, 2e9], labels=["<100M", "100-500M", "0.5-2B", ">2B"]
    )
    size = size.cast(pl.String).fill_null("unknown").alias("size")
    move = pl.col("adjusted").log().diff().over("cik", order_by="session")
    near = pl.col("since") == 1
    x = rows.with_columns(price.cast(pl.String).alias("band"), size, move=pl.when(near).then(move),
                          year=pl.col("session").dt.year())  # fmt: skip
    # the move of the market and of similar shares is not the bounce between bid and ask
    x = x.with_columns(move=pl.col("move").clip(-0.1, 0.1))
    x = x.with_columns(move=pl.col("move") - pl.col("move").mean().over("session", "size_bin"))
    x = x.with_columns(before=pl.col("move").shift().over("cik", order_by="session"))
    x = x.join(ours.select("cik").unique(), on="cik", how="semi")
    counts = x.join(ours.select("cik", "session"), on=["cik", "session"])
    counts = counts.group_by(keys).agg(events=pl.len())
    out = []
    for key, g in x.group_by(keys):
        cents = (g["price"] * 100).round().cast(pl.Int64).to_numpy()
        tick = spread_by_clustering(cents) / g["price"].median()
        cov = g.select(pl.cov("move", "before")).item() or 0.0
        roll = 2 * math.sqrt(max(-cov, 0))
        least = 0.01 / g["price"].median()
        trip = max(tick, roll, least) + COMMISSION / g["price"].median()
        out.append((*key, g.height, 1e4 * tick, 1e4 * roll, 1e4 * trip))
    head = [*keys, "days", "clustering_bp", "reversal_bp", "round_trip_bp"]
    return pl.DataFrame(out, schema=head, orient="row").join(counts, on=keys)


def power() -> None:
    _, opened, rows = panel()
    out = []
    for name in ("any", "together"):
        for t, term in TERMS.items():
            d = cell(rows, opened, name, t)
            error, effect = noise(d, t), KEPT * PUBLISHED * term / 30.4
            seen = (N.inv_cdf(1 - 0.05 / PLACES / 2) + N.inv_cdf(0.8)) * error
            out.append((name, t, d.height, d["session"].dt.truncate("1mo").n_unique(), 1e4 * effect,
                        1e4 * error, 1e4 * seen, *(100 * chance(k * PUBLISHED * term / 30.4, error,
                        0.05 / PLACES) for k in (KEPT, 1, 0.5))))  # fmt: skip
    head = ["cell", "term", "events", "months", "assumed_bp", "error_bp", "smallest_bp", "power",
            "if_all", "if_half"]  # fmt: skip
    with pl.Config(tbl_rows=-1, tbl_cols=-1, tbl_width_chars=170, float_precision=1):
        print(pl.DataFrame(out, schema=head, orient="row"))


if __name__ == "__main__":
    if sys.argv[1:] == ["costs"]:
        with pl.Config(tbl_rows=-1, float_precision=1):
            _, opened, rows = panel()
            table = costs(rows, opened, "band", "size")
            print(table.sort("band", "size"))
            print(costs(rows, opened, "year", "size").sort("size", "year"))
            mean = [(pl.col(c) * pl.col("events")).sum() / pl.col("events").sum()
                    for c in ("clustering_bp", "reversal_bp", "round_trip_bp")]  # fmt: skip
            print("mean of the purchases", table.select(mean).row(0))
    else:
        {"quality": quality, "bias": bias, "power": power}[sys.argv[1]]()
