"""Annual stock and bond returns and interest rates of 16 countries since 1870, sealed (DATA §16).

    uv run python -m src.countries download    # a dated copy of the database and its references
    uv run python -m src.countries clocks      # year-end or yearly average, by stretch, to 1989
    uv run python -m src.countries quality     # coverage, gaps and jumps; no mean return

The database is the Macrohistory Database of Jordà, Schularick and Taylor, release 6 (CC BY-NC-SA
4.0): no figure of it is republished. The other files are monthly series that date its returns.
Output: data/countries/<YYYY-MM-DD>/, the files as published plus manifest.json.
"""

import hashlib
import io
import json
import re
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime

import numpy as np
import polars as pl
from python_calamine import CalamineWorkbook

from src import indices, official
from src.binance import get
from src.data import DATA
from src.registry import unseal

ROOT = DATA / "countries"
FROZEN = ("2026-12-25", "2b32344bbbb09794f54705a2f6a75e3aaf5c4aee13ddee38b2c32df08067a6c3")
RESEARCH_END = 1989  # 1990-2020 is sealed

NBER = "https://data.nber.org/databases/macrohistory/rectdata/{}/{}.dat"
NORGES = "https://www.norges-bank.no/globalassets/upload/hms/data/{}.xlsx"
SNB = "https://www.snb.ch/dam/jcr:{}.n.xls"
# file -> the monthly series read from it: name -> (sheet, column), or None for the only one
BOOKS = {
    "boe": {
        "uk_stocks_1867": ("M13. Mthly share prices 1709+ ", 9),
        "uk_stocks_1921": ("M13. Mthly share prices 1709+ ", 15),
        "uk_stocks_1962": ("M13. Mthly share prices 1709+ ", 21),
        "uk_consols_1850": ("M10. Mthly long-term rates", 8),
        "uk_long_1945": ("M10. Mthly long-term rates", 19),
        "uk_long_1970": ("M10. Mthly long-term rates", 28),
        "uk_bills": ("M9. Mthly short-term rates", 14),
    },
    "shiller": {"us_stocks": ("Data", 1), "us_long": ("Data", 6)},
    "norges_stocks": {"no_stocks": ("p1c8_table_a1", 1)},
    "norges_bonds": {
        "no_long_1820": ("p1_c4_table_A1_Monthly", 7),
        "no_long_1921": ("p1_c4_table_A3_Monthly", 9),
    },
    "snb_stocks": {"ch_stocks": ("T 8.1 p.m.", 1)},
    "snb_rates": {"ch_long": ("3.1a_M", 1), "ch_discount": ("1.1_L", 1)},
    "riksbank": {"se_stocks": ("Table II.A6.5", 1), "se_long": ("Table II.A6.10", 1)},
}
NBER_FILES = ("m11020", "m11021", "m11023a", "m11023b", "m11024", "m13002", "m13017", "m13018",
              "m13019", "m13028a", "m13033a", "m13033b")  # fmt: skip
OECD = ("AU", "CH", "DE", "FI", "FR", "GB", "IT", "JP", "NL", "SE", "US")
OFFICIAL = (  # of the OECD and the Bank of Japan, read from src.official
    *(f"SPASTT01{c}M661N" for c in OECD),
    *(f"IRLTLT01{c}M156N" for c in ("AU", "BE", "CH", "DE", "FR", "NL", "US")),
    *(f"IRSTCI01{c}M156N" for c in ("CH", "DE", "ES", "FR", "US")),
    *("IR3TIB01AUM156N", "IR3TIB01BEM156N", "INTDSRJPM193N"),
)
SOURCES = {
    "jst": "https://www.macrohistory.net/app/download/9834512569/JSTdatasetR6.xlsx",
    "boe": "https://www.bankofengland.co.uk/-/media/boe/files/statistics/research-datasets/"
    "a-millennium-of-macroeconomic-data-for-the-uk.xlsx",
    "shiller": "http://www.econ.yale.edu/~shiller/data/ie_data.xls",
    "norges_stocks": NORGES.format("stockprices"),
    "norges_bonds": NORGES.format("bond_yields"),
    "snb_stocks": SNB.format("2478e077-fd40-4dea-88d5-33e6b60f5035/histz_km"),
    "snb_rates": SNB.format("7d42dd04-945c-4e40-8e40-1fd20d372e3f/histz_rd"),
    "riksbank": "https://www.riksbank.se/globalassets/media/forskning/monetar-statistik/volym2/"
    "volumeiich6stocksandbonds.xls",
} | {f: NBER.format(f[1:3], f) for f in NBER_FILES}
NAMED = ("jst", "boe", "norges_stocks", "norges_bonds", "riksbank")  # refuse the default name
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()

# Country -> source of each run of years, from the documentation of the database (JST R6 and RORE).
# "=mean" and "=dec" mark a rate that it states to be a yearly average or a December value.
STRETCHES = {
    "stock": {
        "AUS": "1870-1881 IMM|1882-1989 Brailsford",
        "BEL": "1870-1989 SCOB",
        "CHE": "1900-1925 Moore|1926-1959 Pictet|1960-1983 SBC|1984-1989 SPI",
        "DEU": "1870-1889 Ronge|1890-1913 Eube|1914-1959 Ronge|1960-1989 Gielen",
        "DNK": "1873-1900 Green|1901-1922 Yearbooks|1923-1989 League, UN, IMF",
        "ESP": "1900-1940 Moore, bulletins|1941-1989 IGBM",
        "FIN": "1896-1912 Poutvaara|1913-1989 Nyberg-Vaihekoski",
        "FRA": "1870-1989 Le Bris-Hautcoeur",
        "GBR": "1871-1907 Grossman|1908-1963 Barclays, 30 stocks|1964-1989 FTSE all-share",
        "ITA": "1870-1887 Da Pozzo|1888-1912 Baia Curioni|1913-1954 Rosania|1955-1969 Mondani|"
        "1970-1989 Mediobanca",
        "JPN": "1886-1940 Fujino-Akiyama|1941-1945 Bank of Japan|1948-1948 UN|"
        "1949-1989 Statistics Bureau",
        "NLD": "1900-1989 Eichholtz",
        "NOR": "1881-1920 Kurslisten|1921-1989 Klovland",
        "PRT": "1871-1987 Diario do Governo|1988-1989 PSI",
        "SWE": "1871-1989 Waldenström",
        "USA": "1872-1989 Shiller",
    },
    "bond": {
        "AUS": "1900-1925 Moore|1926-1968 London listings|1969-1987 RBA|1988-1989 own",
        "BEL": "1870-1913 Drappier|1920-1937 SCOB|1938-1989 National Bank",
        "CHE": "1900-1926 Moore|1927-1989 Pictet",
        "DEU": "1870-1903 Homburger|1904-1930 Börsenzeitung|1931-1943 Papadia|"
        "1949-1955 Pfandbriefe|1956-1968 Bundesbank|1969-1989 REX",
        "DNK": "1870-1989 Statistics Denmark",
        "ESP": "1900-1936 Moore|1941-1972 INE|1973-1989 La Vanguardia",
        "FIN": "1870-1925 Arola|1926-1989 Nyberg-Vaihekoski",
        "FRA": "1870-1969 Le Bris, rentes|1970-1989 Le Bris, basket",
        "GBR": "1870-1901 Consols|1902-1989 Barclays",
        "ITA": "1870-1913 Bianchi|1914-1954 Rosania|1955-1987 Mediobanca|1988-1989 own",
        "JPN": "1881-1940 Fujino-Akiyama|1941-1965 yields, not returns|1966-1970 Fujino-Akiyama|"
        "1971-1987 Hamao|1988-1989 own",
        "NLD": "1870-1900 Albers|1901-1987 Eichholtz|1988-1989 CBS",
        "NOR": "1870-1919 Kurslisten|1920-1989 Klovland",
        "PRT": "1871-1989 Diario do Governo",
        "SWE": "1871-1873 perpetuals|1874-1989 Waldenström",
        "USA": "1871-1926 Chronicle|1927-1928 Damodaran|1929-1989 Barclays",
    },
    "short": {
        "AUS": "1870-1914 Pope|1915-1928 Butlin|1929-1944 League=mean|1948-1968 IMF|1969-1989 IMF",
        "BEL": "1870-1912 Drappier|1913-1914 Neal=dec|1920-1989 Drappier",
        "CHE": "1870-1893 SNB, Zurich|1894-1906 SNB, Lombard|1907-1968 SNB, discount|1969-1989 IMF",
        "DEU": "1870-1874 Homer-Sylla=mean|1875-1879 Neal=dec|1880-1913 Bordo|"
        "1914-1922 Homer-Sylla=mean|1924-1940 Morawietz=dec|1941-1944 Homer-Sylla=mean|"
        "1950-1989 IMF",
        "DNK": "1875-1989 Abildgren",
        "ESP": "1870-1882 Bank of Spain=mean|1883-1914 Neal=dec|1915-1919 Bank of Spain=mean|"
        "1920-1923 Carreras|1924-1941 League|1942-1974 Carreras|1975-1989 IMF",
        "FIN": "1870-1952 Autio|1953-1977 IMF|1978-1986 Bordo|1987-1989 January of the next year",
        "FRA": "1870-1879 Neal=dec|1880-1914 Bordo|1922-1924 Handbuch|1925-1938 Bordo|"
        "1939-1947 Homer-Sylla|1948-1989 IMF",
        "GBR": "1870-1989 MeasuringWorth",
        "ITA": "1870-1871 Neal=dec|1885-1914 Neal=dec|1922-1929 Handbuch|1930-1938 League=mean|"
        "1939-1965 Banca d'Italia=mean|1966-1968 Homer-Sylla|1969-1977 IMF|1978-1989 IMF",
        "JPN": "1879-1938 Bank of Japan|1957-1989 IMF",
        "NLD": "1870-1872 Neal=dec|1873-1879 Homer-Sylla|1880-1912 Bordo|1913-1914 Neal=dec|"
        "1915-1957 Bordo|1958-1964 IMF|1965-1985 IMF|1986-1989 OECD",
        "NOR": "1870-1989 Norges Bank",
        "PRT": "1880-1884 Accominotti|1885-1914 Neal=dec|1915-1947 Valério|1948-1977 IMF|"
        "1978-1987 IMF|1988-1989 FRED",
        "SWE": "1870-1989 Waldenström=mean",
        "USA": "1870-1989 MeasuringWorth",
    },
    "long": {
        "AUS": "1870-1914 Clemens|1915-1925 Lamberton=mean|1926-1934 League|"
        "1935-1947 Homer-Sylla=mean|1948-1989 IMF",
        "BEL": "1870-1912 Drappier|1920-1985 Drappier|1986-1989 IMF",
        "CHE": "1880-1892 Bordo|1893-1898 Flandreau|1899-1912 SNB|1913-1914 Homer-Sylla|"
        "1915-1915 HSSO|1916-1947 Homer-Sylla|1948-1989 IMF",
        "DEU": "1870-1879 Clemens|1880-1913 Flandreau|1914-1921 Schmelzing|1924-1943 Schmelzing|"
        "1948-1955 Pfandbriefe|1956-1989 IMF",
        "DNK": "1870-1874 Statistics Denmark|1875-1879 Abildgren|1880-1947 Bordo|1948-1989 IMF",
        "ESP": "1870-1879 newspapers|1880-1913 Accominotti|1914-1935 Carreras|1936-1936 INE|"
        "1940-1971 INE|1972-1978 newspapers=dec|1979-1989 IMF",
        "FIN": "1870-1913 Autio|1914-1920 IMM=dec|1921-1938 Autio|1948-1986 Alhonsuo|"
        "1987-1987 Bordo|1988-1989 IMF",
        "FRA": "1870-1947 Schmelzing|1948-1989 IMF",
        "GBR": "1870-1989 Hills",
        "ITA": "1870-1913 Clemens|1914-1918 IMM|1919-1930 Bordo|1931-1937 Banca d'Italia, loans|"
        "1938-1945 Banca d'Italia|1946-1947 Schmelzing|1948-1989 IMF",
        "JPN": "1870-1879 Clemens|1880-1913 Ferguson|1914-1929 IMM=dec|1930-1963 Schmelzing|"
        "1964-1964 Hundred-year|1965-1989 IMF",
        "NLD": "1870-1879 Schmelzing|1880-1913 Flandreau|1914-1944 Schmelzing|1946-1947 Schmelzing|"
        "1948-1989 IMF",
        "NOR": "1870-1929 Norges Bank|1930-1947 Homer-Sylla|1948-1989 IMF",
        "PRT": "1870-1879 Clemens|1880-1913 Accominotti|1914-1925 IMM|1926-1930 Handbuch=dec|"
        "1931-1947 Homer-Sylla|1948-1973 IMF|1974-1975 Bank of Portugal=mean|1976-1989 IMF",
        "SWE": "1870-1873 Clemens|1874-1989 Waldenström",
        "USA": "1870-1870 Schmelzing|1871-1939 Shiller=dec|1940-1953 Schmelzing|1954-1989 IMF",
    },
}  # fmt: skip

LONG = {
    "AUS": ("IRLTLT01AUM156N",),
    "BEL": ("IRLTLT01BEM156N",),
    "CHE": ("ch_long", "IRLTLT01CHM156N"),
    "DEU": ("m13028a", "IRLTLT01DEM156N"),
    "FRA": ("IRLTLT01FRM156N",),
    "GBR": ("uk_consols_1850", "uk_long_1945", "uk_long_1970"),
    "NLD": ("IRLTLT01NLM156N",),
    "NOR": ("no_long_1820", "no_long_1921"),
    "SWE": ("se_long",),
    "USA": ("m13019", "m13033a", "m13033b", "IRLTLT01USM156N"),
}
# Monthly series of the same country that date each kind of figure. "price:" marks a bond price.
REFERENCES = {
    "stock": {
        "AUS": ("SPASTT01AUM661N",),
        "CHE": ("ch_stocks", "SPASTT01CHM661N"),
        "DEU": ("m11023a", "m11023b", "SPASTT01DEM661N"),
        "FIN": ("SPASTT01FIM661N",),
        "FRA": ("m11024", "SPASTT01FRM661N"),
        "GBR": ("uk_stocks_1867", "uk_stocks_1921", "uk_stocks_1962", "SPASTT01GBM661N"),
        "ITA": ("SPASTT01ITM661N",),
        "JPN": ("SPASTT01JPM661N",),
        "NLD": ("SPASTT01NLM661N",),
        "NOR": ("no_stocks",),
        "SWE": ("se_stocks", "SPASTT01SEM661N"),
        "USA": ("us_stocks", "SPASTT01USM661N"),
    },
    "bond": LONG
    | {
        "DEU": ("price:m11020", "IRLTLT01DEM156N"),
        "FRA": ("price:m11021", "IRLTLT01FRM156N"),
    },
    "short": {
        "AUS": ("IR3TIB01AUM156N",),
        "BEL": ("IR3TIB01BEM156N",),
        "CHE": ("ch_discount", "IRSTCI01CHM156N"),
        "DEU": ("m13018", "IRSTCI01DEM156N"),
        "ESP": ("IRSTCI01ESM156N",),
        "FRA": ("m13017", "IRSTCI01FRM156N"),
        "GBR": ("uk_bills",),
        "JPN": ("INTDSRJPM193N",),
        "USA": ("m13002", "IRSTCI01USM156N"),
    },
    "long": LONG,
}
# Years whose figure is not a price anybody could trade at: closed or frozen markets, hyperinflation
# and values that the database fills in. They are never served and never date a stretch.
UNUSABLE = {
    "stock": {
        "CHE": {1914: "closed", 1915: "closed", 1916: "closed"},
        "DEU": dict.fromkeys((1922, 1923, 1924), "hyperinflation")
        | dict.fromkeys(range(1943, 1949), "frozen prices and currency reform"),
        "ESP": dict.fromkeys(range(1937, 1941), "closed, filled in"),
        "JPN": dict.fromkeys(range(1945, 1949), "closed"),
        "NLD": {1944: "closed", 1945: "closed", 1946: "closed"},
        "PRT": dict.fromkeys((1974, 1975, 1976, 1977), "closed, filled in"),
    },
    "bond": {
        "CHE": {1914: "closed", 1915: "closed", 1916: "closed"},
        "DEU": dict.fromkeys(range(1922, 1926), "hyperinflation")
        | dict.fromkeys(range(1943, 1949), "frozen prices and currency reform"),
        "ESP": dict.fromkeys(range(1937, 1941), "closed"),
        "JPN": dict.fromkeys(range(1941, 1966), "yields in place of returns"),
        "NLD": {1944: "closed", 1945: "closed", 1946: "closed"},
        "PRT": {1974: "closed", 1975: "closed"},
    },
    "short": {"DEU": {1922: "hyperinflation", 1923: "hyperinflation"}},
    "long": {"DEU": {1922: "hyperinflation", 1923: "hyperinflation"}},
}
COLUMNS = {"stock": "eq_tr", "bond": "bond_tr", "short": "stir", "long": "ltrate"}


def _month(row: list, year: int | None) -> date | None:
    """The month of a row of a workbook: 1924 01, 1820:05, 1871.01, a date, or a year and Jan."""
    cell = row[0]
    if isinstance(cell, date):
        return date(cell.year, cell.month, 1)
    if isinstance(cell, float) and cell % 1 > 0.005:
        return date(int(cell), round(cell % 1 * 100), 1)
    if m := re.fullmatch(r"(\d{4})[ :.](\d\d)", str(cell).strip()):
        return date(int(m[1]), int(m[2]), 1)
    if year and len(row) > 1 and str(row[1])[:3] in MONTHS:
        return date(year, MONTHS.index(str(row[1])[:3]) + 1, 1)
    return None


def _sheet(book: CalamineWorkbook, sheet: str, column: int) -> pl.DataFrame:
    """One column of a workbook -> month and value: the last one of the month, if there are many."""
    year, out = None, {}
    for row in book.get_sheet_by_name(sheet).to_python(skip_empty_area=False):
        if isinstance(row[0], float | int) and not isinstance(row[0], bool) and row[0] % 1 == 0:
            year = int(row[0])
        month = _month(row, year)
        try:
            value = float(row[column])
        except (ValueError, TypeError, IndexError):
            continue
        if month:
            out[month] = value
    return pl.DataFrame({"date": list(out), "value": list(out.values())}).sort("date")


def parse(name: str, raw: bytes) -> pl.DataFrame:
    """A published file -> its rows by date. A workbook gives all the series used, named."""
    if name == "jst":
        head, *rows = (
            CalamineWorkbook.from_filelike(io.BytesIO(raw)).get_sheet_by_index(0).to_python()
        )
        rows = [[None if v == "" else v for v in r] for r in rows]
        df = pl.DataFrame(rows, head, orient="row", infer_schema_length=None)
        return df.with_columns(pl.col("year").cast(pl.Int32)).with_columns(
            date=pl.date(pl.col("year"), 12, 31)
        )
    if name in BOOKS:
        book = CalamineWorkbook.from_filelike(io.BytesIO(raw))
        parts = [_sheet(book, *at).with_columns(series=pl.lit(s)) for s, at in BOOKS[name].items()]
        if any(p.is_empty() for p in parts):
            raise ValueError(f"{name} lacks a series")
        return pl.concat(parts)
    if name in NBER_FILES:
        rows = [line.split() for line in raw.decode().splitlines() if line.strip()]
        rows = [(date(int(y), int(m), 1), None if v == "." else float(v)) for y, m, v in rows]
        df = pl.DataFrame(rows, {"date": pl.Date, "value": pl.Float64}, orient="row")
        return df.filter(pl.col("value") > 0)  # the closed months of 1931 are negative
    raise KeyError(name)


def download() -> None:
    out = ROOT / datetime.now(UTC).date().isoformat()
    if out.exists():
        raise FileExistsError(f"{out} exists, and snapshots are never overwritten")

    def fetch(name: str) -> bytes:
        named = {"User-Agent": "research-client/1.0"} if name in NAMED else {}
        return get(urllib.request.Request(SOURCES[name], headers=named))

    with ThreadPoolExecutor(4) as pool:
        raws = dict(zip(SOURCES, pool.map(fetch, SOURCES), strict=True))
    indices.store(out, SOURCES, raws, parse)
    print(out, "manifest", hashlib.sha256((out / "manifest.json").read_bytes()).hexdigest())


def _raws(*names: str) -> dict[str, bytes]:
    raws = indices.verified(ROOT / FROZEN[0], FROZEN[1])
    return {n: raws[n] for n in names or raws}


def _database(raw: bytes) -> pl.DataFrame:
    """Every year of the database. Unguarded: only load(), clocks() and quality() call it."""
    return parse("jst", raw).filter(pl.col("iso").is_in(list(STRETCHES["stock"])))


def monthly(raws: dict[str, bytes]) -> dict[str, pl.DataFrame]:
    """Every monthly reference by name, up to December 1989."""
    out = {}
    files = {n: parse(n, r) for n, r in raws.items() if n != "jst"}
    for name, df in (files | {n: official._read(n) for n in OFFICIAL}).items():
        df = df.drop_nulls().filter(pl.col("date").dt.year() <= RESEARCH_END)
        if name in BOOKS:
            out |= {s: df.filter(pl.col("series") == s).drop("series") for s in BOOKS[name]}
        else:
            out[name] = df
    return out


def stretches(kind: str, iso: str) -> list[tuple[int, int, str, str | None]]:
    """First year, last year, source and, for a rate, the clock its documentation states."""
    out = []
    for part in STRETCHES[kind][iso].split("|"):
        years, source = part.split(" ", 1)
        source, _, stated = source.partition("=")
        out.append((*map(int, years.split("-")), source, stated or None))
    return out


def candidates(months: pl.DataFrame, change) -> dict[str, dict[int, float]]:
    """Yearly changes under each clock: December, average, both shifted, and three late months."""
    level: dict[str, dict[int, float]] = {k: {} for k in ("dec", "mean", "jan", "feb", "mar")}
    by_year: dict[int, dict[int, float]] = {}
    for d, v in months.iter_rows():
        by_year.setdefault(d.year, {})[d.month] = v
    for y, m in by_year.items():
        if 12 in m:
            level["dec"][y] = m[12]
        if len(m) >= 10:
            level["mean"][y] = sum(m.values()) / len(m)
        for i, late in enumerate(("jan", "feb", "mar"), 1):  # of the year after the label
            if i in m:
                level[late][y - 1] = m[i]
    out = {
        k: {y: change(v[y - 1], v[y]) for y in v if y - 1 in v and v[y - 1] and v[y]}
        for k, v in level.items()
    }
    for k in ("dec", "mean"):
        out[f"{k}-1"] = {y + 1: v for y, v in out[k].items()}
        out[f"{k}+1"] = {y - 1: v for y, v in out[k].items()}
    return out


def _correlations(target: np.ndarray, x: dict[str, np.ndarray]) -> dict[str, float]:
    with np.errstate(invalid="ignore", divide="ignore"):
        return {k: float(np.nan_to_num(np.corrcoef(target, v)[0, 1])) for k, v in x.items()}


def verdict(target: dict[int, float], months: dict[str, dict[int, float]]) -> dict:
    """Points 2 to 5 of the rule (DATA §16) for one stretch and one reference."""
    years = sorted(set(target).intersection(*months.values()))
    if len(years) < 10:
        return {"n": len(years), "clock": None}
    y = np.array([target[t] for t in years])
    x = {k: np.array([v[t] for t in years]) for k, v in months.items()}
    r = _correlations(y, x)
    shifted = max(r[k] for k in r if k[-2:] in ("-1", "+1"))
    clock = "rejected"
    if max(r["dec"], r["mean"]) >= 0.80 and max(r["dec"], r["mean"]) - shifted >= 0.10:
        clock = "wait"
        late = max(r["feb"], r["mar"]) > r["dec"] or r["jan"] >= r["dec"] + 0.05
        rivals = [k for k in x if k not in ("dec", "jan", "feb", "mar")]
        steady = all(
            (q := _correlations(np.delete(y, i), {k: np.delete(v, i) for k, v in x.items()}))["dec"]
            > max(q[k] for k in rivals)
            for i in range(len(years))
        )
        if r["dec"] >= 0.80 and r["dec"] - r["mean"] >= 0.10 and steady:
            clock = "late" if late else "year-end"
    return {
        "n": len(years),
        "years": years,
        "clock": clock,
        **{k: round(v, 2) for k, v in r.items()},
    }


def abroad(target: dict[int, float], months: dict[str, dict[int, float]]) -> dict:
    """Point 6: the stocks of a country with no monthly series against those of the others."""
    years = sorted(set(target).intersection(months["dec"], months["mean"]))
    if len(years) < 30:
        return {"n": len(years), "clock": None}
    y, dec, mean = (
        np.array([v[t] for t in years]) for v in (target, months["dec"], months["mean"])
    )

    def gap(i) -> tuple[float, float]:
        r = _correlations(y[i], {"dec": dec[i], "mean": mean[i]})
        return r["dec"], r["dec"] - r["mean"]

    rng = np.random.default_rng(0)
    n, blocks = len(years), -(-len(years) // 5)
    draws = [
        gap(((rng.integers(0, n, blocks)[:, None] + np.arange(5)) % n).ravel()[:n])[1]
        for _ in range(2000)
    ]
    r, margin = gap(np.arange(n))
    low = float(np.quantile(draws, 0.025))
    ok = r >= 0.40 and margin >= 0.10 and low > 0
    return {
        "n": n,
        "years": years,
        "clock": "year-end" if ok else "rejected",
        "dec": round(r, 2),
        "mean": round(r - margin, 2),
        "low": round(low, 2),
    }


def world(refs: dict[str, pl.DataFrame], leave_out: str) -> pl.DataFrame:
    """Index of the mean monthly log change of the stocks of every other country."""
    moves = []
    for iso, names in REFERENCES["stock"].items():
        if iso != leave_out:
            for n in names:
                gap = pl.col("date").diff().dt.total_days() < 32
                moves.append(
                    refs[n]
                    .select(
                        "date",
                        move=pl.when(gap).then(pl.col("value").log().diff()),
                        iso=pl.lit(iso),
                    )
                    .drop_nulls()
                )
    df = pl.concat(moves).group_by("date", "iso").agg(pl.col("move").mean())
    df = df.group_by("date").agg(pl.col("move").mean()).sort("date")
    return df.select("date", value=pl.col("move").cum_sum().exp())


ORDER = ("year-end", "mean or december", "wait", "late", "rejected")  # from lenient to strict


def clocks(db: pl.DataFrame, refs: dict[str, pl.DataFrame]) -> list[dict]:
    """The verdict of every stretch. Reads nothing after 1989."""
    db = db.filter(pl.col("year") <= RESEARCH_END)
    out = []
    for kind, countries in STRETCHES.items():
        for iso in countries:
            df = db.filter(pl.col("iso") == iso)
            values = dict(df.select("year", COLUMNS[kind]).drop_nulls().iter_rows())
            if kind == "stock":  # prices alone where they are given
                values |= dict(df.select("year", "eq_capgain").drop_nulls().iter_rows())
            for y in UNUSABLE[kind].get(iso, ()):
                values.pop(y, None)
            for first, last, source, stated in stretches(kind, iso):
                mine = {y: v for y, v in values.items() if first <= y <= last}
                row = {"kind": kind, "iso": iso, "first": first, "last": last, "source": source}
                row["usable"] = len(mine)
                if stated:
                    out.append(row | {"clock": "mean or december", "why": f"stated: {stated}",
                                      "accepted": sorted(mine)})  # fmt: skip
                    continue
                checks = {}
                for name in REFERENCES[kind].get(iso, ()):
                    bare = name.removeprefix("price:")
                    months = refs[bare]
                    if kind == "stock":
                        target = {y: float(np.log1p(v)) for y, v in mine.items()}
                        c = candidates(months, lambda a, b: float(np.log(b / a)))
                    elif kind == "bond" and bare != name:
                        target, c = mine, candidates(months, lambda a, b: b / a - 1)
                    elif kind == "bond":
                        c = candidates(months, lambda a, b: a - b)
                        dec = {d.year: v for d, v in months.iter_rows() if d.month == 12}
                        target = {y: v - dec[y - 1] / 100 for y, v in mine.items() if y - 1 in dec}
                    else:
                        target = {y: v - mine[y - 1] for y, v in mine.items() if y - 1 in mine}
                        c = candidates(months, lambda a, b: b - a)
                    checks[bare] = verdict(target, c)
                if kind == "stock" and not any(v["clock"] for v in checks.values()):
                    target = {y: float(np.log1p(v)) for y, v in mine.items()}
                    c = candidates(world(refs, iso), lambda a, b: float(np.log(b / a)))
                    checks["other countries"] = abroad(target, c)
                done = {k: v for k, v in checks.items() if v["clock"]}
                row["checks"] = {k: {a: b for a, b in v.items() if a != "years"}
                                 for k, v in checks.items()}  # fmt: skip
                if not done:
                    out.append(row | {"clock": "rejected", "why": "nothing to check it against",
                                      "accepted": []})  # fmt: skip
                    continue
                clock = max((v["clock"] for v in done.values()), key=ORDER.index)
                if kind in ("short", "long") and clock in ("year-end", "wait"):
                    clock = "mean or december"
                elif clock == "late":
                    clock = "rejected" if kind in ("short", "long") else "wait"
                common = set().union(*(v["years"] for v in done.values()))
                whole = 3 * len(common) >= len(mine)
                accepted = [] if clock == "rejected" else sorted(mine if whole else common)
                out.append(row | {"clock": clock, "why": "measured", "accepted": accepted})
    return out


def _served(db: pl.DataFrame, rows: list[dict]) -> pl.DataFrame:
    """The figures of the accepted years with the clock of each return; the others are null."""
    out = db.select("iso", "year").sort("iso", "year")
    for kind, column in COLUMNS.items():
        accepted = [
            (r["iso"], y, r["clock"]) for r in rows if r["kind"] == kind for y in r["accepted"]
        ]
        schema = {"iso": pl.String, "year": pl.Int32, f"{kind}_clock": pl.String}
        names = {kind: pl.col(column).cast(pl.Float64)}
        if kind == "stock":
            names |= {"gain": "eq_capgain", "dividend_yield": "eq_dp"}
        part = db.select("iso", "year", **names).join(
            pl.DataFrame(accepted, schema, orient="row"), on=["iso", "year"]
        )
        out = out.join(part, on=["iso", "year"], how="left")
    return out


def load(unseal_for: str | None = None) -> pl.DataFrame:
    """Country, year, returns, rates and their clocks up to 1989: the only read for research.

    A return is served only in the accepted stretches (DATA §16). `stock_clock` and `bond_clock` say
    "year-end", or "wait": use it only with signals known one full year before it starts.
    `dividend_yield` divides the dividends of the year by its last price, and part of them may not
    have been announced: a signal needs those of the year before.

    `unseal_for` adds 1990-2020 with clock "unchecked", once for each family.
    """
    if unseal_for is not None:
        unseal(unseal_for, "annual returns of countries", sample="countries")
    raws = _raws()
    db = _database(raws["jst"])
    rows = clocks(db, monthly(raws))
    if unseal_for is None:
        return _served(db.filter(pl.col("year") <= RESEARCH_END), rows)
    later = db.filter(pl.col("year") > RESEARCH_END)
    for kind in COLUMNS:
        for (iso,), df in later.group_by("iso"):
            rows.append({"kind": kind, "iso": iso, "clock": "unchecked", "accepted": df["year"]})
    return _served(db, rows)


def useful(rows: list[dict]) -> dict:
    """Years in which at least 8 countries have an accepted return, for each half and for both."""
    years = {}
    for kind in ("stock", "bond"):
        have = [y for r in rows if r["kind"] == kind for y in r["accepted"]]
        years[kind] = {y for y in have if have.count(y) >= 8}
    years["both"] = years["stock"] & years["bond"]
    return {k: {"n": len(v), "first": min(v, default=None)} for k, v in years.items()}


def quality() -> dict:
    """Structure on every year, sealed ones included (PROTOCOL §3). Counts, never returns."""
    raws = _raws()
    db = _database(raws["jst"])
    rows = clocks(db, monthly(raws))
    seen = db.filter(pl.col("year") <= RESEARCH_END)
    gain, total, paid = pl.col("eq_capgain"), pl.col("eq_tr"), pl.col("eq_dp")
    out = {
        "duplicates": db.height - db.select("iso", "year").n_unique(),
        "useful_years": useful(rows),
        # not a change of the rule: what it would give if every measured rejection were wrong
        "useful_years_if_all_that_was_measured_passed": useful(
            [
                r | {"accepted": range(r["first"], r["last"] + 1)}
                if any(c["clock"] for c in r.get("checks", {}).values())
                else r
                for r in rows
            ]
        ),
    }
    for (iso,), df in seen.group_by("iso", maintain_order=True):
        out[iso] = {
            f"{kind}_missing": df.filter(
                pl.col(c).is_null(), pl.col("year") >= df.drop_nulls(c)["year"].min()
            )["year"].to_list()
            for kind, c in COLUMNS.items()
        } | {
            "missing_since_1990": {
                kind: db.filter(pl.col("iso") == iso, pl.col("year") > RESEARCH_END)[c].null_count()
                for kind, c in COLUMNS.items()
            },
            "stock_doubled_or_halved": df.filter(~total.is_between(-0.5, 1))["year"].to_list(),
            "bond_over_25%": df.filter(pl.col("bond_tr").abs() > 0.25)["year"].to_list(),
            "total_is_not_price_and_dividend": df.filter(
                (total - gain - paid * (1 + gain)).abs() > 0.005
            )["year"].to_list(),
            "without_dividend": df.filter(paid == 0)["year"].to_list(),
        }
    return out


def main() -> None:
    if sys.argv[1:] == ["download"]:
        download()
    elif sys.argv[1:] == ["clocks"]:
        raws = _raws()
        for r in clocks(_database(raws["jst"]), monthly(raws)):
            y = r.pop("accepted")
            print(json.dumps(r | {"accepted": f"{y[0]}-{y[-1]}, {len(y)}" if y else "none"}))
    elif sys.argv[1:] == ["quality"]:
        print(json.dumps(quality(), default=str).replace('}, "', '},\n"'))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
