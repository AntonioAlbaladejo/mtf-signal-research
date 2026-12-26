"""Daily prices of US stocks, dead ones included, from the files of fails to deliver (DATA §22).

    uv run python -m src.stocks download    # fails, forms of insiders and shares, 15 min; resumes
    uv run python -m src.stocks build       # one table: company, session, price, splits, 3 min
    uv run python -m src.stocks quality     # coverage by year, joins, splits and size; no returns

A price exists only for the days on which someone failed to deliver the share. Forms 3, 4 and 5
of insiders say which company used each symbol, and when.
"""

import json
import re
import sys
import zipfile
from bisect import bisect_left
from concurrent.futures import ProcessPoolExecutor
from datetime import date, timedelta
from functools import partial
from multiprocessing import get_context
from pathlib import Path

import numpy as np
import polars as pl

from src import indices, spacs
from src.data import DATA
from src.sec import get
from src.spacs import fetch

ROOT = DATA / "stocks"
FORMS = DATA / "insiders"
PAGE = "https://www.sec.gov/data-research/sec-markets-data/insider-transactions-data-sets"
SHARES = {"EntityCommonStockSharesOutstanding": "dei", "CommonStockSharesOutstanding": "us-gaap"}
MAP_END, SEALED = date(2017, 1, 1), date(2024, 1, 1)
FORWARD = (1.5, 2, 3, 4, 5, 6, 7, 8, 10, 15, 20)
KNOWN = 45  # days from the date of a count of shares until it is taken as published


def download() -> None:
    spacs.fails()
    for link in sorted(set(re.findall(r'href="([^"]+form345\.zip)"', get(PAGE).decode("latin-1")))):
        quarter = re.search(r"\d{4}q\d", link)[0]
        if quarter >= "2009q1":
            fetch(FORMS / f"{quarter}.zip", f"https://www.sec.gov{link}")
    for concept, group in SHARES.items():
        for quarter in spacs.QUARTERS:
            url = f"{spacs.API}/api/xbrl/frames/{group}/{concept}/shares/{quarter}.json"
            fetch(ROOT / "shares" / f"{concept}-{quarter}.json", url)


def form(path: Path, table: str) -> pl.DataFrame:
    with zipfile.ZipFile(path) as z:
        return pl.read_csv(z.read(f"{table}.tsv"), separator="\t", infer_schema=False,
                           quote_char=None, encoding="utf8-lossy",
                           truncate_ragged_lines=True)  # fmt: skip


def symbol(text: str | None) -> str:
    """The symbol as the price files write it: "NYSE: BRK.A" -> BRKA, "dcbf.ob" -> DCBF."""
    text = re.sub(r"\(?\b(NYSE|NASDAQ|AMEX|OTC\w*|OB|PK)\b\)?|[.:](OB|PK|OTC)\b", " ",
                  (text or "").upper())  # fmt: skip
    words = re.findall(r"[A-Z][A-Z.\-]*", text)
    return re.sub(r"[.\-]", "", words[0]) if words and words[0] not in ("NONE", "NA", "N") else ""


def day(column: str) -> pl.Expr:
    return pl.col(column).str.to_date("%d-%b-%Y", strict=False)


def names() -> pl.DataFrame:
    """Company, name and symbol in the forms, with the first and the last day of each trio."""
    parts = []
    for path in sorted(FORMS.glob("*.zip")):
        parts.append(
            form(path, "SUBMISSION").select(
                cik=pl.col("ISSUERCIK").cast(pl.Int64, strict=False),
                name="ISSUERNAME",
                raw="ISSUERTRADINGSYMBOL",
                filed=day("FILING_DATE"),
            )
        )
    rows = pl.concat(parts).drop_nulls()
    raw = rows["raw"].unique()
    code = pl.DataFrame({"raw": raw, "symbol": [symbol(r) for r in raw]})
    return (
        rows.join(code, on="raw")
        .filter(pl.col("symbol") != "")
        .group_by("cik", "name", "symbol")
        .agg(first=pl.col("filed").min(), last=pl.col("filed").max())
    )


def closes(path: Path) -> pl.DataFrame:
    """Every price of one file of fails, with the day of the file."""
    with zipfile.ZipFile(path) as z:
        rows = pl.read_csv(z.read(z.namelist()[0]), separator="|", quote_char=None,
                           infer_schema=False, encoding="utf8-lossy",
                           truncate_ragged_lines=True)  # fmt: skip
    rows.columns = ["day", "cusip", "symbol", "fails", "text", "price"]
    return rows.select(
        pl.col("day").str.to_date("%Y%m%d", strict=False),
        pl.col("cusip", "text").str.strip_chars(),
        pl.col("symbol").str.strip_chars().str.replace_all(r"[^A-Z]", ""),
        pl.col("price").str.strip_chars().cast(pl.Float64, strict=False),
    ).filter(pl.col("price") > 0, pl.col("day").is_not_null(), pl.col("symbol") != "")


def reduced(symbols: set[str], path: Path) -> tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame]:
    """Of one file: prices by year, the life of each security, and the prices of `symbols`."""
    rows = closes(path)
    seen = rows.group_by(year=pl.col("day").dt.year()).agg(prices=pl.len())
    rows = rows.filter(pl.col("symbol").is_in(symbols))
    spans = rows.group_by("cusip", "symbol", "text").agg(
        first=pl.col("day").min(), last=pl.col("day").max()
    )
    return seen, spans, rows.select("day", "cusip", "price")


def session_before(days: list[date]) -> dict[date, date]:
    """The trading session before each day, whose close is the price in the file of that day."""
    known = indices._read(indices.US)["date"].to_list()
    out = {}
    for d in days:
        i = bisect_left(known, d)
        back = d - timedelta(days=3 if d.weekday() == 0 else 1)
        out[d] = known[i - 1] if i < len(known) else back
    return out


def alike(name: str, text: str) -> bool:
    """Do the name in the forms and the one in the price file start alike?"""
    a, b = spacs.tokens(name), spacs.tokens(text)
    return bool(a and b) and (a[0][:3] == b[0][:3] or a[0][0] == b[0][0] and a[-1:] == b[-1:])


def owned(spans: pl.DataFrame, forms: pl.DataFrame) -> pl.DataFrame:
    """Company of each security: same symbol within half a year of its forms, and a similar name.
    A security that fits two companies is left out."""
    near = pl.duration(days=183)
    pairs = spans.join(forms, on="symbol", suffix="_form").filter(
        pl.col("first") <= pl.col("last_form") + near, pl.col("last") >= pl.col("first_form") - near
    )
    keep = [alike(n, t or "") for n, t in pairs.select("name", "text").iter_rows()]
    return (
        pairs.filter(pl.Series(keep, dtype=pl.Boolean))
        .group_by("cusip")
        .agg(pl.col("cik").unique())
        .filter(pl.col("cik").list.len() == 1)
        .explode("cik")
    )


def shares() -> pl.DataFrame:
    """Shares outstanding of each company at each date that it stated, all classes it does not
    split. The cover of the report first, the balance sheet when the cover is missing."""
    rows = []
    for order, concept in enumerate(SHARES):
        for path in sorted((ROOT / "shares").glob(f"{concept}-*.json")):
            quarter = path.stem.split("-")[1]
            for r in json.loads(path.read_bytes())["data"]:
                rows.append((r["cik"], quarter, order, date.fromisoformat(r["end"]), r["val"]))
    out = pl.DataFrame(rows, schema=["cik", "quarter", "order", "end", "shares"], orient="row")
    return (
        out.filter(pl.col("shares") > 1e4)
        .sort("order")
        .unique(["cik", "quarter"], keep="first")
        .select("cik", "end", pl.col("shares").cast(pl.Float64))
        .sort("end")
    )


def ratio(jump: float, count: float | None, renamed: bool, before: float) -> float:
    """New shares for each old one between two prices, 1 if it is not a split.

    `jump` is the later price over the earlier one, and `count` the later number of shares over the
    earlier one. A fall is a split if the number of shares grew alike; without that number, only if
    the price was over 25 and the fall is within 4 % of an exact half, third or quarter. A rise is
    a reverse split if the number of shares fell alike or, without it, if the CUSIP changed."""
    if jump < 0.75:
        k = min(FORWARD, key=lambda f: abs(np.log(jump * f)))
        off = abs(np.log(jump * k))
        if count is not None:
            return k if off < 0.15 and abs(np.log(count / k)) < 0.15 else 1.0
        return k if off < 0.04 and k in (2, 3, 4) and before > 25 else 1.0
    if jump > 1.7:
        if count is not None:
            k = max(round(1 / count), 1)
            return 1 / k if k > 1 and abs(np.log(jump * count)) < 0.4 else 1.0
        k = round(jump)
        return 1 / k if renamed and k > 1 else 1.0
    return 1.0


def adjust(rows: pl.DataFrame, counts: pl.DataFrame) -> pl.DataFrame:
    """Adds `split`, the new shares for each old one since the row before, and `adjusted`, the
    price in shares of the first row, which does not change when later rows are added."""
    rows = rows.sort("cik", "session")
    prev = [pl.col(c).shift().over("cik").alias(f"{c}_0") for c in ("price", "cusip", "session")]
    rows = rows.with_columns(prev).with_columns(jump=pl.col("price") / pl.col("price_0"))
    odd = rows.filter((pl.col("jump") < 0.75) | (pl.col("jump") > 1.7)).select(
        "cik", "session", "session_0", "jump", "price_0",
        renamed=pl.col("cusip") != pl.col("cusip_0"),
    )  # fmt: skip
    # reports after a split restate the balance before it, so the old count comes from further back
    old = counts.select("cik", old="shares", old_end=pl.col("end") + pl.duration(days=KNOWN))
    new = counts.rename({"shares": "new", "end": "new_end"})
    odd = odd.sort("session_0").join_asof(old, left_on="session_0", right_on="old_end", by="cik",
                                          tolerance="200d", check_sortedness=False)  # fmt: skip
    odd = odd.sort("session").join_asof(new, left_on="session", right_on="new_end", by="cik",
                                        strategy="forward", tolerance="200d",
                                        check_sortedness=False)  # fmt: skip
    odd = odd.with_columns(count=pl.col("new") / pl.col("old"))
    found = [ratio(*r) for r in odd.select("jump", "count", "renamed", "price_0").iter_rows()]
    odd = odd.with_columns(split=pl.Series(found, dtype=pl.Float64))
    return (
        rows.join(odd.select("cik", "session", "split"), on=["cik", "session"], how="left")
        .with_columns(pl.col("split").fill_null(1.0))
        .sort("cik", "session")
        .with_columns(adjusted=pl.col("price") * pl.col("split").cum_prod().over("cik"))
        .drop("price_0", "cusip_0", "session_0", "jump")
    )


def one_class(rows: pl.DataFrame) -> pl.DataFrame:
    """One security per company and moment. While the one with more prices is alive, the others
    (another class of share, a preferred) are left out; a new CUSIP takes over when it ends."""
    life = rows.group_by("cik", "cusip").agg(
        n=pl.len(), a=pl.col("session").min(), b=pl.col("session").max()
    )
    life = life.with_columns(
        rank=pl.struct("n", "cusip").rank("ordinal", descending=True).over("cik")
    )
    pairs = life.join(life, on="cik", suffix="_top").filter(pl.col("rank_top") < pl.col("rank"))
    hidden = (
        rows.join(pairs.select("cik", "cusip", "a_top", "b_top"), on=["cik", "cusip"])
        .filter(pl.col("session").is_between("a_top", "b_top"))
        .select("cusip", "session")
        .unique()
    )
    return rows.join(hidden, on=["cusip", "session"], how="anti")


def build() -> None:
    files = sorted((spacs.ROOT / "fails").glob("*.zip"))
    forms = names()
    with ProcessPoolExecutor(2, mp_context=get_context("spawn")) as pool:
        parts = list(pool.map(partial(reduced, set(forms["symbol"])), files))
    seen = pl.concat([p[0] for p in parts]).group_by("year").agg(pl.col("prices").sum())
    spans = (
        pl.concat([p[1] for p in parts])
        .group_by("cusip", "symbol", "text")
        .agg(pl.col("first").min(), pl.col("last").max())
    )
    owner = owned(spans, forms)
    rows = pl.concat([p[2].join(owner, on="cusip") for p in parts])
    del parts
    before = session_before(rows["day"].unique().sort().to_list())
    rows = (
        rows.with_columns(session=pl.col("day").replace_strict(before, return_dtype=pl.Date))
        .unique(["cusip", "session"], keep="first")
        .pipe(one_class)
        .sort("cik", "session")
    )
    # one price far from two neighbours that agree is an error of the file
    a, b = (pl.col("price").shift(n).over("cik") for n in (1, -1))
    lone = ((a / b).log().abs() < 0.1) & ((pl.col("price") / a).log().abs() > 0.4)
    rows = rows.filter(~lone.fill_null(False))
    counts = shares()
    rows = adjust(rows, counts).sort("session")
    known = counts.with_columns(end=pl.col("end") + pl.duration(days=KNOWN)).sort("end")
    total = pl.col("split").cum_prod().over("cik", order_by="session")
    rows = rows.with_columns(total=total)
    known = known.join_asof(rows.select("cik", "session", then="total"), left_on="end",
                            right_on="session", by="cik", check_sortedness=False)  # fmt: skip
    rows = rows.join_asof(known.drop("session"), left_on="session", right_on="end", by="cik",
                          tolerance="400d", check_sortedness=False)  # fmt: skip
    # splits since that count
    rows = rows.with_columns(pl.col("shares") * pl.col("total") / pl.col("then").fill_null(1.0))
    rows = rows.drop("total", "then")
    rows.drop("end").sort("cik", "session").write_parquet(ROOT / "prices.parquet")
    seen.sort("year").write_parquet(ROOT / "seen.parquet")


def load(end: date = MAP_END) -> pl.DataFrame:
    """cik, session, cusip, price, split, adjusted and shares, for the sessions before `end`.
    From SEALED on nothing is returned, whatever the caller asks for (PROTOCOL §20)."""
    if end > SEALED:
        raise ValueError(f"sealed from {SEALED}")
    return (
        pl.scan_parquet(ROOT / "prices.parquet")
        .filter(pl.col("session") < end)
        .drop("day")
        .collect()
    )


def quality() -> None:
    lazy = pl.scan_parquet(ROOT / "prices.parquet").with_columns(year=pl.col("session").dt.year())
    table = (
        lazy.group_by("year")
        .agg(
            companies=pl.col("cik").n_unique(),
            rows_=pl.len(),
            sessions=pl.col("session").n_unique(),
            sized=pl.col("shares").is_not_null().mean(),
            forward=(pl.col("split") > 1).sum(),
            reverse=(pl.col("split") < 1).sum(),
        )
        .sort("year")
        .collect()
    )
    share = (
        lazy.group_by("year", "cik").agg(n=pl.len(), a=pl.col("session").min(),
                                         b=pl.col("session").max())
        .filter((pl.col("b") - pl.col("a")).dt.total_days() > 180)
        .group_by("year")
        .agg(days_median=pl.col("n").median(), days_low=pl.col("n").quantile(0.25))
        .collect()
    )  # fmt: skip
    table = table.with_columns(a_day=pl.col("rows_") / pl.col("sessions"))
    table = table.join(share, on="year").join(pl.read_parquet(ROOT / "seen.parquet"), on="year")
    odd = load().with_columns(
        jump=pl.col("adjusted") / pl.col("adjusted").shift().over("cik", order_by="session")
    )
    left = odd.filter((pl.col("jump") > 1.7) | (pl.col("jump") < 1 / 1.7)).height
    with pl.Config(tbl_rows=-1, tbl_cols=-1, tbl_width_chars=160):
        print(table.sort("year"))
    print("jumps over 70 % that are not splits, before", MAP_END, ":", left)


if __name__ == "__main__":
    {"download": download, "build": build, "quality": quality}[sys.argv[1]]()
