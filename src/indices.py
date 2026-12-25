"""Equity index data: dated snapshots, the sealed loader and the quality report (INDICES §2-§4).

    uv run python -m src.indices download    # today's snapshot of the six files, never overwritten
    uv run python -m src.indices quality     # structural checks, no mean or cumulative return

Output: data/indices/<YYYY-MM-DD>/, the files as published plus manifest.json. Neither the files nor
any series derived from them may be redistributed (INDICES §2).
"""

import hashlib
import io
import json
import re
import sys
import zipfile
from datetime import UTC, datetime
from pathlib import Path

import polars as pl

from src.binance import get
from src.data import DATA, HOLDOUT_START
from src.registry import unseal

ROOT = DATA / "indices"
RESEARCH_END = HOLDOUT_START.date()  # exclusive: research ends where crypto's does (INDICES §4)
# The copy every test reads, pinned by the SHA-256 of its manifest, which holds those of its files.
# The library revises its history, so a copy taken on another day has to be pinned here to be read.
FROZEN = ("2026-12-23", "d3dd8efc45f6721d389b685433a2aab3868cd8ca5ec694c5820e1cde169b5245")

LIBRARY = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/{}_CSV.zip"
FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={}"
US = "F-F_Research_Data_Factors_daily"
REGIONS = {
    "europe": "Europe_3_Factors_Daily",
    "japan": "Japan_3_Factors_Daily",
    "asia_pacific": "Asia_Pacific_ex_Japan_3_Factors_Daily",
}
SOURCES = {n: LIBRARY.format(n) for n in (US, *REGIONS.values())} | {
    n: FRED.format(n) for n in ("SP500", "DTB3")
}
MISSING = (-99.99, -999.0)  # the library's codes, in percent


def parse_library(raw: bytes) -> pl.DataFrame:
    """A library zip -> date, mkt_rf and rf as fractions; missing codes become nulls.

    The size and value columns are never returned: they would be other hypotheses (INDICES §2).
    """
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        (name,) = z.namelist()
        lines = [x.strip() for x in z.read(name).decode("latin-1").splitlines()]
    start = next(i for i, x in enumerate(lines) if x.startswith(",Mkt-RF"))
    columns = [c.strip() for c in lines[start].split(",")]
    body = [x for x in lines[start + 1 :] if x and not x.startswith("Copyright")]
    if odd := [x for x in body if not re.match(r"\d{8}\s*,", x)]:
        raise ValueError(f"{name}: {len(odd)} lines are not daily rows, the first is {odd[0]!r}")
    rows = [dict(zip(columns, x.split(","), strict=True)) for x in body]
    out = {"date": [datetime.strptime(r[""].strip(), "%Y%m%d").date() for r in rows]}
    for column, field in (("mkt_rf", "Mkt-RF"), ("rf", "RF")):
        values = [float(r[field]) for r in rows]
        out[column] = [None if v in MISSING else v / 100 for v in values]
    return pl.DataFrame(out, schema={"date": pl.Date, "mkt_rf": pl.Float64, "rf": pl.Float64})


def parse_fred(raw: bytes) -> pl.DataFrame:
    """A FRED csv -> date and value; days without a value (holidays) are null."""
    df = pl.read_csv(raw, has_header=False, skip_rows=1, new_columns=["date", "value"],
                     schema_overrides=[pl.Date, pl.Float64], null_values=[".", ""])  # fmt: skip
    if df["date"].null_count():
        raise ValueError("a row has no date")
    return df


def parse(name: str, raw: bytes) -> pl.DataFrame:
    return (parse_library if raw.startswith(b"PK") else parse_fred)(raw)


def store(out: Path, sources: dict[str, str], raws: dict[str, bytes], parse=parse) -> Path:
    """Files already fetched -> one read-only snapshot with its manifest, or nothing."""
    if out.exists():
        raise FileExistsError(f"{out} exists, and snapshots are never overwritten")
    manifest = {}
    for name, raw in raws.items():
        df = parse(name, raw)  # an error page fails here, before anything is written
        if df.is_empty():
            raise ValueError(f"{name} has no rows")
        manifest[name] = {
            "source": sources[name],
            "downloaded_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "rows": df.height,
            "first": str(df["date"].min()),
            "last": str(df["date"].max()),
            "sha256": hashlib.sha256(raw).hexdigest(),
        }
    tmp = out.with_name(out.name + ".tmp")
    tmp.mkdir(parents=True, exist_ok=True)
    for name, raw in raws.items():
        (tmp / name).write_bytes(raw)
    (tmp / "manifest.json").write_text(json.dumps(manifest, indent=1))
    for p in tmp.iterdir():
        p.chmod(0o444)
    tmp.rename(out)
    return out


def download(day: str | None = None) -> Path:
    """Store all six files as one snapshot, or nothing: a day already on disk is refused."""
    out = ROOT / (day or datetime.now(UTC).date().isoformat())
    if out.exists():  # before asking the sources for anything
        raise FileExistsError(f"{out} exists, and snapshots are never overwritten")
    return store(out, SOURCES, {name: get(url) for name, url in SOURCES.items()})


def verified(folder: Path, digest: str | None) -> dict[str, bytes]:
    """The files of a snapshot by name, checked against its manifest, and that against `digest`."""
    manifest = (folder / "manifest.json").read_bytes()
    if digest is not None and hashlib.sha256(manifest).hexdigest() != digest:
        raise ValueError(f"{folder} is not the frozen snapshot")
    raws = {}
    for name, entry in json.loads(manifest).items():
        raws[name] = (folder / name).read_bytes()
        if hashlib.sha256(raws[name]).hexdigest() != entry["sha256"]:
            raise ValueError(f"{folder / name} changed after its download")
    return raws


def _read(name: str, snapshot: str | None = None) -> pl.DataFrame:
    """One file of a snapshot, the frozen one by default, checked against its SHA-256.

    Unguarded: only the loaders below and the quality checks call it.
    """
    folder = ROOT / (snapshot or FROZEN[0])
    return parse(name, verified(folder, None if snapshot else FROZEN[1])[name])


def research() -> pl.DataFrame:
    """The United States over the research period: date, mkt_rf, rf. The only free read."""
    return _read(US).filter(pl.col("date") < RESEARCH_END)


def holdout(hypothesis: str) -> dict[str, pl.DataFrame]:
    """Hold-out 1: the three regions at once, since a family gets a single, logged access.

    US data from RESEARCH_END on has no loader: it is evidence for nobody (INDICES §4).
    """
    regions = {region: _read(name) for region, name in REGIONS.items()}
    unseal(hypothesis, "index regions", sample="indices")
    return regions


def structure(df: pl.DataFrame) -> dict:
    """Coverage, calendar and isolated jumps of a library file. Dates and counts, never returns."""
    d = df["date"]
    size = pl.col("mkt_rf").abs()
    # typical size of the 20 sessions around a day, without it: the century has calm and wild eras
    around = pl.concat_list([size.shift(k) for k in range(-10, 11) if k]).list.median()
    jumps = df.select(
        "date",
        # a misprinted level shows as a jump that the next session takes back
        undone=(pl.col("mkt_rf") + pl.col("mkt_rf").shift(-1)).abs() < size / 5,
        jump=size > 10 * around.clip(lower_bound=0.001),
    ).filter("jump")
    gap = df.sort("date").select("date", days=pl.col("date").diff().dt.total_days())
    per_year = df.group_by(year=pl.col("date").dt.year()).agg(n=pl.len()).sort("year")
    whole = per_year.filter(pl.col("year") > d.min().year, pl.col("year") < d.max().year)
    rf_months = df.group_by(pl.col("date").dt.truncate("1mo")).agg(n=pl.col("rf").n_unique())
    saturdays = df.filter(pl.col("date").dt.weekday() == 6)["date"]
    return {
        "rows": df.height,
        "first": d.min(),
        "last": d.max(),
        "duplicates": df.height - d.n_unique(),
        "in_order": d.is_sorted(),
        "missing": df["mkt_rf"].null_count() + df["rf"].null_count(),
        "saturdays": len(saturdays),
        "last_saturday": saturdays.max(),
        "sundays": df.filter(pl.col("date").dt.weekday() == 7).height,
        "closures_over_4_days": [
            f"{r['days'] - 1} days to {r['date']}"
            for r in gap.filter(pl.col("days") > 4).to_dicts()
        ],
        "sessions_per_year": (whole["n"].min(), whole["n"].max()),
        "zero_return_days": df.filter(pl.col("mkt_rf") == 0).height,
        "jumps": [str(x) for x in jumps["date"]],
        "jumps_undone_next_day": [str(x) for x in jumps.filter("undone")["date"]],
        "negative_rf_days": df.filter(pl.col("rf") < 0).height,
        # two decimals of a percent a day are 1.3 points a year either way
        "rf_rounded_to_0.01pct": (df["rf"] * 1e4 - (df["rf"] * 1e4).round()).abs().max() < 1e-6,
        "months_with_several_rf": rf_months.filter(pl.col("n") > 1).height,
    }


def against_sp500(us: pl.DataFrame, sp500: pl.DataFrame) -> dict:
    """US total return against the S&P 500 price index: calendar, agreement, dividends."""
    price = sp500.drop_nulls().sort("date")
    both = us.filter(pl.col("date").is_between(price["date"].min(), price["date"].max()))
    price = price.filter(pl.col("date") <= us["date"].max())
    j = (
        both.join(price, on="date", how="inner")
        .sort("date")
        .select(
            "date",
            total=pl.col("mkt_rf") + pl.col("rf"),
            price=pl.col("value") / pl.col("value").shift(1) - 1,
        )
        .drop_nulls()
        .with_columns(diff=pl.col("total") - pl.col("price"))
    )
    years = (j["date"].max() - j["date"].min()).days / 365.25
    a_year = j.height / years
    return {
        "from": j["date"].min(),
        "to": j["date"].max(),
        "sessions_only_library": both.join(price, on="date", how="anti")["date"].to_list(),
        "sessions_only_sp500": price.join(both, on="date", how="anti")["date"].to_list(),
        "correlation": j.select(pl.corr("total", "price")).item(),
        "tracking_a_year": j["diff"].std() * a_year**0.5,
        "days_apart_over_1pct": j.filter(pl.col("diff").abs() > 0.01).height,
        # dividends plus the return of smaller firms, so read it with its standard error
        "excess_a_year": j["diff"].mean() * a_year,
        "excess_se": j["diff"].std() * a_year**0.5 / years**0.5,
    }


def against_dtb3(us: pl.DataFrame, dtb3: pl.DataFrame) -> dict:
    """The library's bill against the 3-month bill, both as annual rates, month by month."""
    month = pl.col("date").dt.truncate("1mo").alias("month")
    d = pl.col("value") / 100  # bank discount on 91 days -> simple yield on 365
    bills = dtb3.drop_nulls().group_by(month).agg(bill=(365 * d / (360 - 91 * d)).mean())
    monthly = us.group_by(month).agg(rf=((1 + pl.col("rf")).product() - 1) * 12)
    j = monthly.join(bills, on="month").with_columns(gap=pl.col("rf") - pl.col("bill"))
    worst = j.sort(pl.col("gap").abs(), descending=True)
    return {
        "months": j.height,
        "from": j["month"].min(),
        "to": j["month"].max(),
        "correlation": j.select(pl.corr("rf", "bill")).item(),
        "median_gap": j["gap"].median(),
        "p95_abs_gap": j["gap"].abs().quantile(0.95),
        "widest": worst["month"][0],
    }


def revisions(old: pl.DataFrame, new: pl.DataFrame) -> dict:
    """What a later copy changes in the dates of an earlier one, and how many it adds."""
    j = old.join(new, on="date", suffix="_new")
    change = pl.max_horizontal(
        (pl.col(c) - pl.col(f"{c}_new")).abs() for c in ("mkt_rf", "rf")
    ).alias("change")
    moved = j.select("date", change).filter(pl.col("change") > 1e-9)
    return {
        "dropped": old.join(new, on="date", how="anti").height,
        "inserted": new.filter(pl.col("date") <= old["date"].max())
        .join(old, on="date", how="anti")
        .height,
        "added": new.filter(pl.col("date") > old["date"].max()).height,
        "changed": moved.height,
        "largest_change": moved["change"].max(),
        "last_changed": moved["date"].max(),
    }


def quality() -> dict:
    """Reads the sealed parts too: these checks never compute a mean return (INDICES §4)."""
    us = _read(US)
    report = {US: structure(us)}
    for name in REGIONS.values():
        df = _read(name)
        j = df.join(us, on="date", suffix="_us")
        report[name] = structure(df) | {
            "days_without_us_session": df.height - j.height,
            "us_sessions_absent": us.filter(pl.col("date") >= df["date"].min())
            .join(df, on="date", how="anti")
            .height,
            "rf_differs_from_us": j.filter((pl.col("rf") - pl.col("rf_us")).abs() > 1e-9).height,
        }
    # agreement is measured inside the research period only
    report["SP500"] = against_sp500(research(), _read("SP500"))
    report["DTB3"] = against_dtb3(research(), _read("DTB3"))
    for later in sorted(p.name for p in ROOT.iterdir() if p.name > FROZEN[0]):
        if not later.endswith(".tmp"):
            for name in (US, *REGIONS.values()):
                report[f"{name} {later}"] = revisions(_read(name), _read(name, later))
    return report


def main() -> None:
    if sys.argv[1:] == ["download"]:
        out = download()
        manifest = (out / "manifest.json").read_bytes()
        print(out, "manifest", hashlib.sha256(manifest).hexdigest())
        print(manifest.decode())
    elif sys.argv[1:] == ["quality"]:
        print(json.dumps(quality(), indent=1, default=str))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
