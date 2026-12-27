"""Ten-year government bond yields of six countries, their short rates and costs, sealed (DATA §11).

    uv run python -m src.bonds download    # a dated snapshot of the official files, 3 min
    uv run python -m src.bonds quality     # structure and agreement; no mean or cumulative return

Output: data/bonds/<YYYY-MM-DD>/, the files as published plus manifest.json. Some of the publishers
allow private, non-commercial use only: no yield is stored elsewhere or republished.
"""

import csv
import hashlib
import io
import json
import re
import sys
import time
import urllib.request
import zipfile
from datetime import UTC, date, datetime, timedelta

import numpy as np
import polars as pl

from src import indices, markets
from src.binance import get
from src.data import DATA
from src.flows import HOLDOUT_END
from src.registry import unseal

ROOT = DATA / "bonds"
FROZEN = ("2026-12-25", "68cf583647791c4fed0daa2de9f80bf170f24038b2ca0266834f5ac6df35e7d3")

RIKSBANK = "https://api.riksbank.se/swea/v1/Observations/{}/1979-01-01/{}"
VALET = "https://www.bankofcanada.ca/valet/observations/{}/csv"
SOURCES = {
    "fed": "https://www.federalreserve.gov/data/yield-curve-tables/feds200628.csv",
    "boe": "https://www.bankofengland.co.uk/-/media/boe/files/statistics/yield-curves/"
    "glcnominalddata.zip",
    "mof": "https://www.mof.go.jp/english/policy/jgbs/reference/interest_rate/historical/"
    "jgbcme_all.csv",
    "boc": VALET.format("BD.CDN.10YR.DQ.YLD"),
    "boc_bill": VALET.format("TB.CDN.90D.MID"),
    "bundesbank": "https://api.statistiken.bundesbank.de/rest/data/BBSIS/"
    "D.I.ZST.ZI.EUR.S1311.B.A604.R10XX.R.A.A._Z._Z.A?format=csv&lang=en",
    "mark_3m": indices.FRED.format("IR3TIB01DEM156N"),  # monthly averages, for Germany to 1998
}
SERIES = (  # of the Riksbank: 10-year yields, then 3-month deposits and the Swedish bill
    "SEGVB10YC", "DEGVB10Y", "USGVB10Y", "GBGVB10Y", "JPGVB10Y",
    "EUDP3MUSD", "EUDP3MEUR", "EUDP3MGBP", "EUDP3MJPY", "SETB3MBENCH",
)  # fmt: skip

# country -> yield, how it is quoted, a second source of it and the 3-month rate. A number is the
# coupons a year of a bond at par; "zero" is a continuously compounded zero-coupon yield.
# The Bundesbank's curve is taken at noon, so Germany comes from the Riksbank (DATA §11).
COUNTRIES = {
    "US": ("fed", 2, "USGVB10Y", "EUDP3MUSD"),
    "DE": ("DEGVB10Y", 1, "bundesbank", "EUDP3MEUR"),
    "UK": ("boe", "zero", "GBGVB10Y", "EUDP3MGBP"),
    "JP": ("mof", 2, "JPGVB10Y", "EUDP3MJPY"),
    "CA": ("boc", 2, None, "boc_bill"),
    "SE": ("SEGVB10YC", 1, None, "SETB3MBENCH"),
}

# One-way cost in basis points of the notional of a 10-year bond at par, from the year given
COST_BP = {
    "US": {1971: 1.5},
    "DE": {1987: 1.2},
    "UK": {1979: 2.2, 1999: 1.2},
    "JP": {1986: 1.5},
    "CA": {2001: 4.2},
    "SE": {1987: 5.0},
}

# Planned sessions without a yield, from the 24th of a month on: closures decided at the last
# moment, such as storms and a bank strike, or gaps in a source. The other weekdays without a yield
# are holidays.
UNPLANNED = {
    "US": ("1978-05-30 1979-05-30 1985-09-27 1992-12-31 1993-04-30 1993-08-27 1993-10-28 "
           "1994-04-27 1996-08-26 1999-05-28 2012-10-30"),
    "DE": "1991-05-29 1993-06-25 1994-06-24",  # later ones come from the Bundesbank's calendar
    "SE": "1990-01-24 1990-01-25 1990-01-26 1990-01-29 1990-01-30 1990-01-31 1994-12-29 1994-12-30",
}  # fmt: skip
GERMANY = date(1991, 1, 1)  # one session in seven is missing before


def _number(text: str) -> float | None:
    return None if text.strip() in ("", ".", "-", "NA") else float(text)


def boe_curves(book: zipfile.ZipFile) -> list[tuple[date, dict[float, float]]]:
    """The spot curve of each day in one workbook: maturity in years -> yield in percent."""
    index = book.read("xl/workbook.xml").decode()
    names = re.findall(r'<sheet name="([^"]+)"[^>]*r:id="([^"]+)"', index)
    (rid,) = [i for n, i in names if n.endswith("spot curve")]
    rels = book.read("xl/_rels/workbook.xml.rels").decode()
    (tag,) = [t for t in re.findall(r"<Relationship [^>]+>", rels) if f'Id="{rid}"' in t]
    xml = book.read("xl/" + re.search(r'Target="([^"]+)"', tag)[1]).decode()
    xml = re.sub(r'<c [^>]*t="s"[^>]*>.*?</c>', "", xml, flags=re.S)  # text
    cell = re.compile(r'<c r="([A-Z]+)\d+"[^>]*?(?:/>|>(.*?)</c>)', re.S)
    years, out = None, []
    for row in re.findall(r"<row [^>]*?(?<!/)>(.*?)</row>", xml, re.S):
        cells = {c: re.search(r"<v>([^<]+)</v>", body or "") for c, body in cell.findall(row)}
        cells = {c: m[1] for c, m in cells.items() if m}
        if years is None:  # the header row of maturities, in years
            if "B" in cells and float(cells["B"]) == 0.5:
                years = {c: float(v) for c, v in cells.items() if c != "A"}
        elif "A" in cells:
            day = date(1899, 12, 30) + timedelta(int(float(cells["A"])))
            out.append((day, {years[c]: float(v) for c, v in cells.items() if c in years}))
    return out


def _boe_sheet(book: zipfile.ZipFile) -> list[tuple[date, float | None]]:
    """The 10-year column of the spot curve in one workbook."""
    return [(day, curve.get(10.0)) for day, curve in boe_curves(book)]


def parse(name: str, raw: bytes) -> pl.DataFrame:
    """A published file -> date and value in percent; days without one are null."""
    if name == "mark_3m":
        return indices.parse_fred(raw)
    if name in SERIES:
        rows = [(date.fromisoformat(o["date"]), o["value"]) for o in json.loads(raw)]
    elif name == "boe":
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            books = [n for n in z.namelist() if n.endswith(".xlsx")]
            rows = [r for n in books for r in _boe_sheet(zipfile.ZipFile(io.BytesIO(z.read(n))))]
    else:
        lines = list(csv.reader(raw.decode("utf-8-sig").splitlines()))
        at = 1
        if column := {"fed": "SVENPY10", "mof": "10Y"}.get(name):
            at = next(r for r in lines if r and r[0] == "Date").index(column)
        rows = [
            (date(*map(int, re.split("[-/]", r[0]))), _number(r[at]))
            for r in lines
            if r and re.fullmatch(r"\d{4}[-/]\d+[-/]\d+", r[0])
        ]
    return pl.DataFrame(rows, {"date": pl.Date, "value": pl.Float64}, orient="row").sort("date")


def download() -> None:
    today = datetime.now(UTC).date().isoformat()
    out = ROOT / today
    if out.exists():
        raise FileExistsError(f"{out} exists, and snapshots are never overwritten")
    sources = SOURCES | {s: RIKSBANK.format(s, today) for s in SERIES}
    raws = {}
    for name, url in sources.items():
        # these two refuse the default name of the library, and FRED any other
        named = {"User-Agent": "research-client/1.0"} if name in ("fed", "boe") else {}
        raws[name] = get(urllib.request.Request(url, headers=named))
        if name in SERIES:
            time.sleep(13)  # five calls a minute without an account
    indices.store(out, sources, raws, parse)
    print(out, "manifest", hashlib.sha256((out / "manifest.json").read_bytes()).hexdigest())


def price(coupon, y, years, per_year: int):
    """Dirty price, per unit of face value, of a bond with `years` left. Yields are fractions."""
    n = np.ceil(np.asarray(years) * per_year - 1e-9)
    v = 1 / (1 + np.asarray(y, float) / per_year)
    with np.errstate(divide="ignore", invalid="ignore"):
        annuity = np.where(v == 1, n, (1 - v**n) / (1 - v))
    return v ** (years * per_year - n + 1) * (coupon / per_year * annuity + v ** (n - 1))


def hold(country: str, y0, y1, days, short):
    """Excess return over the short rate of a 10-year bond bought at y0 and sold `days` later at y1.

    Yields and rates are fractions. Bought at par where the yield is that of a bond with coupons, or
    as a zero-coupon bond. It is sold at the 10-year yield although it has aged a few days: the
    slope of the curve over them is ignored, 1 bp of price at 10 bp of yield a year.
    """
    quote = COUNTRIES[country][1]
    left = 10 - np.asarray(days) / 365.25
    if quote == "zero":
        value = np.exp(10 * np.asarray(y0) - left * np.asarray(y1))
    else:
        value = price(y0, y1, left, quote)
    return value - 1 - np.asarray(short) * days / 365


def _raw() -> dict[str, pl.DataFrame]:
    return {n: parse(n, r) for n, r in indices.verified(ROOT / FROZEN[0], FROZEN[1]).items()}


def _load(raw: dict[str, pl.DataFrame]) -> dict[str, pl.DataFrame]:
    """Every date. Unguarded: only load() and quality() call it."""
    # the average of a month is known when it ends
    mark = raw["mark_3m"].with_columns(pl.col("date").dt.offset_by("1mo"))
    euro = raw["EUDP3MEUR"].drop_nulls()
    rates = raw | {"EUDP3MEUR": pl.concat([mark.filter(pl.col("date") < euro["date"].min()), euro])}
    calendar = {c: [date.fromisoformat(d) for d in days.split()] for c, days in UNPLANNED.items()}
    # the Riksbank skips Swedish holidays on which Germany trades
    calendar["DE"] = calendar.get("DE", []) + raw["bundesbank"].drop_nulls()["date"].to_list()
    out = {}
    for country, (name, _, _, short) in COUNTRIES.items():
        planned = pl.DataFrame({"date": calendar.get(country, [])}, {"date": pl.Date})
        rate = rates[short].drop_nulls().rename({"value": "short"})
        df = (
            raw[name]
            .drop_nulls()
            .join(planned, on="date", how="full", coalesce=True)
            .sort("date")
            .filter(pl.col("date").dt.weekday() < 6)
            .select("date", pl.col("value").alias("yield") / 100)
            .join_asof(rate.with_columns(pl.col("short") / 100), on="date")
        )
        out[country] = df.filter(pl.col("date") >= GERMANY) if country == "DE" else df
    return out


def load(unseal_for: str | None = None) -> dict[str, pl.DataFrame]:
    """Country -> date, yield and short, up to 17 February 2023: the only read for research.

    One row per planned session of the country. Without a yield nobody can trade: the order waits
    for the next session that has one. `unseal_for` adds August 2023 to May 2026 for every country,
    in the access that src.markets and src.flows also use, one for each family.
    """
    if unseal_for is not None:
        unseal(unseal_for, "bond yields", sample="markets")
    day = pl.col("date")
    served = day < markets.RESEARCH_END.date()
    if unseal_for is not None:
        served |= day.is_between(markets.HOLDOUT_START.date(), HOLDOUT_END)
    return {c: df.filter(served) for c, df in _load(_raw()).items()}


def quality() -> dict:
    """Structure on every date, sealed ones included (PROTOCOL §3). Counts, never returns."""
    raw = _raw()
    out = {}
    for country, df in _load(raw).items():
        df = df.filter(pl.col("date") <= HOLDOUT_END)
        first, last = df["date"].min(), df["date"].max()
        weekdays = pl.DataFrame({"date": pl.date_range(first, last, eager=True)}).filter(
            pl.col("date").dt.weekday() < 6
        )
        absent = weekdays.join(df, on="date", how="anti")["date"]
        move = pl.col("yield").diff()
        per_year = df.group_by(pl.col("date").dt.year()).len().sort("date")[1:-1]
        gap = df["date"].diff().dt.total_days()
        out[country] = {
            "first": first,
            "sessions": df.height,
            "sessions_per_year": (per_year["len"].min(), per_year["len"].max()),
            "duplicates": df.height - df["date"].n_unique(),
            "sessions_without_yield": df["yield"].null_count(),
            "longest_gap_days": gap.max(),
            "without_short_rate": df["short"].null_count(),
            "unchanged_share": round(df.filter(move == 0).height / df.height, 3),
            "over_20bp_undone": df.filter(
                move.abs() > 0.002, (move + move.shift(-1)).abs() < move.abs() / 5
            )["date"].to_list(),
            # to tell a holiday from a missing yield where it matters
            "weekdays_absent_at_month_end": [str(d) for d in absent if d.day >= 24],
        }
        if other := COUNTRIES[country][2]:
            both = df.join(raw[other].drop_nulls(), on="date").filter(
                pl.col("date") < markets.RESEARCH_END.date()
            )
            for k in (1, 3):
                pair = both.select(pl.col("yield", "value").diff(k)).drop_nulls()
                out[country][f"correlation_{k}d_with_{other}"] = round(
                    pair.select(pl.corr("yield", "value")).item(), 3
                )
    return out


def main() -> None:
    if sys.argv[1:] == ["download"]:
        download()
    elif sys.argv[1:] == ["quality"]:
        print(json.dumps(quality(), indent=1, default=str))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
