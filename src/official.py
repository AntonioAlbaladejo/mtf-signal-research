"""Exchange rates and interest rates from the institutions that publish them (DATA §37).

    uv run python -m src.official    # a dated copy: Federal Reserve, OECD and Bank of Japan

Each series keeps the short name under which the rest of the code knows it.
Output: data/official/<YYYY-MM-DD>/, the files as published plus manifest.json.
"""

import csv
import hashlib
import io
import re
import urllib.request
import zipfile
from datetime import UTC, date, datetime
from functools import cache

import polars as pl

from src import indices
from src.binance import get
from src.data import DATA

ROOT = DATA / "official"
FROZEN = ("2026-12-28", "b6f146ac379f7498932433d242fb528fbe7fd9d43b0aa326ee007fa82e5b161f")

FED = "https://www.federalreserve.gov/datadownload/Output.aspx?rel={}&filetype=zip"
# name -> release of the Federal Reserve and its name there
RELEASES = {
    "DEXUSEU": ("H10", "RXI$US_N.B.EU"), "DEXUSUK": ("H10", "RXI$US_N.B.UK"),
    "DEXJPUS": ("H10", "RXI_N.B.JA"), "DEXCAUS": ("H10", "RXI_N.B.CA"),
    "DEXSZUS": ("H10", "RXI_N.B.SZ"), "DEXSDUS": ("H10", "RXI_N.B.SD"),
    "DEXNOUS": ("H10", "RXI_N.B.NO"), "DEXUSAL": ("H10", "RXI$US_N.B.AL"),
    "DEXUSNZ": ("H10", "RXI$US_N.B.NZ"),
    "DGS10": ("H15", "RIFLGFCY10_N.B"), "DTB3": ("H15", "RIFSGFSM03_N.B"),
}  # fmt: skip
# measure of the OECD -> how a name is written, and the countries used
MEASURES = {
    "IR3TIB": ("IR3TIB01{}M156N", "AU BE CA CH DE GB NO NZ SE US"),
    "IRSTCI": ("IRSTCI01{}M156N", "CH DE ES FR GB SE US"),
    "IRLT": ("IRLTLT01{}M156N", "AU BE CH DE FR NL US"),
    "SHARE": ("SPASTT01{}M661N", "AU CH DE FI FR GB IT JP NL SE US"),
}
AREA = {
    "AU": "AUS", "BE": "BEL", "CA": "CAN", "CH": "CHE", "DE": "DEU", "ES": "ESP", "FI": "FIN",
    "FR": "FRA", "GB": "GBR", "IT": "ITA", "JP": "JPN", "NL": "NLD", "NO": "NOR", "NZ": "NZL",
    "SE": "SWE", "US": "USA",
}  # fmt: skip
OECD = {(m, AREA[c]): name.format(c) for m, (name, cs) in MEASURES.items() for c in cs.split()}
JAPAN = "INTDSRJPM193N"  # the basic discount rate of the Bank of Japan
SOURCES = {
    "H10": FED.format("H10"),
    "H15": FED.format("H15"),
    "oecd": "https://sdmx.oecd.org/public/rest/data/OECD.SDD.STES,DSD_STES@DF_FINMARK,4.0/"
    f"{'+'.join(AREA.values())}.M.{'+'.join(MEASURES)}......?format=csvfile",
    "boj": "https://www.stat-search.boj.or.jp/api/v1/getDataCode?format=csv&lang=en&db=IR01"
    "&code=MADR1M",
}
NAMES = (*RELEASES, *OECD.values(), JAPAN)


def _month(text: str) -> date:
    return date(int(text[:4]), int(text[-2:]), 1)


def parse(name: str, raw: bytes) -> pl.DataFrame:
    """A published file -> series, date and value; days without a value are null."""
    rows = []
    if name in ("H10", "H15"):
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            xml = z.read(f"{name}_data.xml").decode()
        for ours, (release, theirs) in RELEASES.items():
            if release == name:
                (body,) = re.findall(
                    rf'<kf:Series [^>]*SERIES_NAME="{re.escape(theirs)}"[^>]*>(.*?)</kf:Series>',
                    xml, re.S,
                )  # fmt: skip
                for tag in re.findall(r"<frb:Obs [^>]*>", body):
                    o = dict(re.findall(r'(\w+)="([^"]*)"', tag))
                    known = o["OBS_STATUS"] == "A"
                    day = date.fromisoformat(o["TIME_PERIOD"])
                    rows.append((ours, day, float(o["OBS_VALUE"]) if known else None))
    elif name == "oecd":
        for r in csv.DictReader(raw.decode("utf-8-sig").splitlines()):
            if ours := OECD.get((r["MEASURE"], r["REF_AREA"])):
                value = float(r["OBS_VALUE"]) if r["OBS_VALUE"] else None
                rows.append((ours, _month(r["TIME_PERIOD"]), value))
    else:
        for r in csv.reader(raw.decode("utf-8-sig").splitlines()):
            if r and r[0] == "MADR1M":
                rows.append((JAPAN, _month(r[-2]), float(r[-1]) if r[-1] else None))
    schema = {"series": pl.String, "date": pl.Date, "value": pl.Float64}
    df = pl.DataFrame(rows, schema, orient="row").sort("series", "date")
    if df.select("series", "date").is_duplicated().any():
        raise ValueError(f"{name}: a series has two values on one date")
    return df


def download() -> None:
    out = ROOT / datetime.now(UTC).date().isoformat()
    if out.exists():
        raise FileExistsError(f"{out} exists, and snapshots are never overwritten")
    # the Federal Reserve refuses the default name of the library
    named = {"User-Agent": "research-client/1.0"}
    raws = {n: get(urllib.request.Request(url, headers=named)) for n, url in SOURCES.items()}
    if absent := set(NAMES).difference(*(parse(n, r)["series"] for n, r in raws.items())):
        raise ValueError(f"no rows for {sorted(absent)}")
    indices.store(out, SOURCES, raws, parse)
    print(out, "manifest", hashlib.sha256((out / "manifest.json").read_bytes()).hexdigest())


@cache
def _table() -> pl.DataFrame:
    raws = indices.verified(ROOT / FROZEN[0], FROZEN[1])
    return pl.concat(parse(n, r) for n, r in raws.items())


def _read(name: str) -> pl.DataFrame:
    """One series of the frozen copy: date and value. Unguarded, like indices._read()."""
    if name not in NAMES:
        raise KeyError(name)
    return _table().filter(pl.col("series") == name).select("date", "value")


if __name__ == "__main__":
    download()
