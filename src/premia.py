"""Excess returns, carry and costs of 19 markets for trend and carry, sealed (DATA §12).

    uv run python -m src.premia download    # a dated snapshot of Bundesbank and EIA files
    uv run python -m src.premia quality     # structure and agreement; no mean or cumulative return

Currencies, government bonds, stock indices and energy futures, from public daily data. Bonds, US
stocks and the yen rate come from the frozen copies of src.bonds and src.indices; exchange rates
and the other short rates, from src.official.
Output: data/premia/<YYYY-MM-DD>/, the files as published plus manifest.json.
"""

import hashlib
import io
import json
import sys
import time
from datetime import UTC, date, datetime

import numpy as np
import polars as pl
import xlrd
from python_calamine import CalamineWorkbook

from src import bonds, countries, indices, markets, official
from src.binance import get
from src.data import DATA
from src.flows import HOLDOUT_END, undone
from src.registry import unseal

ROOT = DATA / "premia"
FROZEN = ("2026-12-25", "950ed6145e73cdb4a832e7833ae5db24dfd068d409831c09be53b27f7b64b0d7")

# currency -> series of src.official, whether it is quoted per dollar, and its first date: the
# general float of March 1973, or the day the currency itself was floated
CURRENCIES = {
    "EUR": ("DEXUSEU", False, date(1973, 3, 19)),
    "GBP": ("DEXUSUK", False, date(1973, 3, 19)),
    "JPY": ("DEXJPUS", True, date(1973, 3, 19)),
    "CAD": ("DEXCAUS", True, date(1973, 3, 19)),
    "CHF": ("DEXSZUS", True, date(1973, 3, 19)),
    "SEK": ("DEXSDUS", True, date(1973, 3, 19)),
    "NOK": ("DEXNOUS", True, date(1973, 3, 19)),
    "AUD": ("DEXUSAL", False, date(1983, 12, 12)),
    "NZD": ("DEXUSNZ", False, date(1985, 3, 4)),
}
MARK = 1.95583  # per euro: the mark stands for the euro until the end of 1998
# 3-month interbank rate, monthly average; the call rate fills the months without one
RATES = {
    "USD": ("IR3TIB01USM156N",),
    "EUR": ("IR3TIB01DEM156N",),
    "GBP": ("IR3TIB01GBM156N", "IRSTCI01GBM156N"),
    "CAD": ("IR3TIB01CAM156N",),
    "CHF": ("IR3TIB01CHM156N", "IRSTCI01CHM156N"),
    "SEK": ("IR3TIB01SEM156N", "IRSTCI01SEM156N"),
    "NOK": ("IR3TIB01NOM156N",),
    "AUD": ("IR3TIB01AUM156N",),
    "NZD": ("IR3TIB01NZM156N",),
}
EIA = "https://www.eia.gov/dnav/{}/hist_xls/{}d.xls"
# market -> files of the nearest contract and of the next one
ENERGY = {
    "CL": ("RCLC1", "RCLC2"),
    "HO": ("EER_EPD2F_PE1_Y35NY_DPG", "EER_EPD2F_PE2_Y35NY_DPG"),
    "RB": ("EER_EPMRR_PE1_Y35NY_DPG", "EER_EPMRR_PE2_Y35NY_DPG"),
    "NG": ("RNGC1", "RNGC2"),
}
SOURCES = {
    "mark": "https://api.statistiken.bundesbank.de/rest/data/BBEX3/"
    "D.USD.DEM.AA.AC.000?format=csv&lang=en"
} | {f: EIA.format("ng" if k == "NG" else "pet", f) for k, fs in ENERGY.items() for f in fs}
BONDS = ("US", "DE", "UK", "JP")  # Canada and Sweden cost too much (DATA §11)

CLASS = (
    dict.fromkeys(CURRENCIES, "currency")
    | {f"{c}10": "bond" for c in BONDS}
    | {"SPX": "stock", "NKY": "stock"}
    | dict.fromkeys(ENERGY, "energy")
)
# One-way cost in basis points of the notional, from the year given: Hurst, Ooi and Pedersen
# (2014), Appendix B. A bond pays bonds.COST_BP where that is larger.
COST_BP = {
    "currency": {1880: 18.0, 1993: 6.0, 2003: 3.0},
    "bond": {1880: 6.0, 1993: 2.0, 2003: 1.0},
    "stock": {1880: 34.0, 1993: 11.0, 2003: 6.0},
    "energy": {1880: 58.0, 1993: 19.0, 2003: 10.0},
}
# Changes of contract a year. Each is one order for both contracts and pays one cost of the above.
ROLLS = {"currency": 4, "bond": 4, "stock": 4, "energy": 12}


def one_way(market: str, year: int) -> float:
    """The cost in force in a year, as a fraction of the notional."""
    tables = [COST_BP[CLASS[market]]]
    if CLASS[market] == "bond":
        tables.append(bonds.COST_BP[market[:2]])
    return max(t[max(y for y in t if y <= max(year, min(t)))] for t in tables) / 1e4


def parse(name: str, raw: bytes) -> pl.DataFrame:
    """A published file -> date and value, as quoted; days without one are null."""
    if name == "mark":
        return bonds.parse("bundesbank", raw)
    if name == "NIKKEI225":
        return indices.parse_fred(raw)
    sheet = xlrd.open_workbook(file_contents=raw).sheet_by_name("Data 1")
    rows = [
        (xlrd.xldate_as_datetime(d.value, 0).date(), v.value if v.ctype == 2 else None)
        for d, v in (sheet.row(i)[:2] for i in range(3, sheet.nrows))
    ]
    return pl.DataFrame(rows, {"date": pl.Date, "value": pl.Float64}, orient="row").sort("date")


def download() -> None:
    out = ROOT / datetime.now(UTC).date().isoformat()
    if out.exists():
        raise FileExistsError(f"{out} exists, and snapshots are never overwritten")
    raws = {}
    for name, url in SOURCES.items():
        raws[name] = get(url)
        time.sleep(1)
    indices.store(out, SOURCES, raws, parse)
    print(out, "manifest", hashlib.sha256((out / "manifest.json").read_bytes()).hexdigest())


def known(raw: dict[str, pl.DataFrame], names: tuple[str, ...]) -> pl.DataFrame:
    """Rate as a fraction by the date it is known: the average of a month, once it has ended."""
    first, *rest = (raw[n].drop_nulls() for n in names)
    for df in rest:
        first = pl.concat([first, df.join(first, on="date", how="anti")])
    return first.sort("date").select(pl.col("date").dt.offset_by("1mo"), rate=pl.col("value") / 100)


def financed(price: pl.DataFrame, earned: pl.DataFrame | None, paid: pl.DataFrame) -> pl.DataFrame:
    """Price in the currency of `paid` -> date, excess return since the last session, and carry.

    `carry` is the rate earned less the rate paid, as known at the close of the row. The interest
    of a day uses the rates known when it began. Rows without both rates are left out.
    """
    df = price.drop_nulls().sort("date").join_asof(paid.rename({"rate": "paid"}), on="date")
    if earned is None:  # nothing but the price
        df = df.with_columns(rate=pl.lit(0.0))
    else:
        df = df.join_asof(earned, on="date")
    days = pl.col("date").diff().dt.total_days()
    return (
        df.with_columns(carry=pl.col("rate") - pl.col("paid"))
        .select(
            "date",
            excess=pl.col("value") / pl.col("value").shift()
            - 1
            + pl.col("carry").shift() * days / 360,
            carry="carry",
        )
        .drop_nulls()
    )


def sessions(raw: dict[str, pl.DataFrame]) -> list[date]:
    """Days on which any energy contract has a price: each file misses some that others have."""
    files = [f for pair in ENERGY.values() for f in pair]
    return sorted(set().union(*(raw[f].drop_nulls()["date"].to_list() for f in files)))


def expiries(market: str, calendar: list[date]) -> list[date]:
    """Last trading day of each contract by the rules of the exchange, for the months completed."""
    months: dict[tuple, list[date]] = {}
    for d in calendar:
        months.setdefault((d.year, d.month), []).append(d)
    out = []
    for (year, _), days in list(months.items())[:-1]:
        if (
            market == "CL"
        ):  # three sessions before the 25th, or before the last one that precedes it
            back = 3 if any(d.day == 25 for d in days) else 4
            days = [d for d in days if d.day < 25]
        elif market == "NG":  # sessions before the month of delivery; earlier ones measured
            back = 6 if year < 1996 else 5 if year < 1997 else 3
        else:
            back = 1
        if len(days) >= back:
            out.append(days[-back])
    return out


def rolled(front: pl.DataFrame, second: pl.DataFrame, last: list[date]) -> pl.DataFrame:
    """Return of holding the second contract, if one expired since the last session, and carry.

    After an expiry the second contract of the session before is listed as the nearest one, so its
    return ends there, and the position moves to the new second contract at that day's close. A gap
    in the source with two expiries has no return.
    """
    df = front.rename({"value": "front"}).join(second, on="date").drop_nulls().sort("date")
    passed = np.searchsorted(np.array(last, "datetime64[D]"), df["date"].to_numpy())
    df = df.with_columns(expired=pl.Series(passed).diff())  # expiries in [last session, today)
    now = pl.when(pl.col("expired") == 0).then("value").when(pl.col("expired") == 1).then("front")
    return df.select(
        "date",
        excess=now / pl.col("value").shift() - 1,
        roll=pl.col("expired") == 1,
        carry=12 * (pl.col("front") / pl.col("value") - 1),  # what a flat curve would earn a year
    ).drop_nulls()


def early_pound() -> pl.DataFrame:
    """3-month rate of the pound before 1986, where the OECD's begins, from the Bank of England.

    The monthly average of eligible bills from 1975. Before, that of prime bank bills, which is
    published at the end of each month only: the mean of two ends.
    """
    raw = countries._raws("boe")["boe"]
    book = CalamineWorkbook.from_filelike(io.BytesIO(raw))
    prime, eligible = (
        countries._sheet(book, "M9. Mthly short-term rates", c).with_columns(
            pl.col("date").dt.truncate("1mo")
        )
        for c in (9, 11)
    )
    prime = prime.with_columns((pl.col("value") + pl.col("value").shift()) / 2)
    return pl.concat(
        [
            prime.filter(pl.col("date") < date(1975, 1, 1)),
            eligible.filter(pl.col("date") < date(1986, 1, 1)),
        ]
    ).drop_nulls()


def _raw() -> dict[str, pl.DataFrame]:
    # no permitted source of the Nikkei was found: it is the last series read from FRED's copy
    raws = indices.verified(ROOT / FROZEN[0], FROZEN[1], fred=("NIKKEI225",))
    names = [f for f, _, _ in CURRENCIES.values()] + [f for fs in RATES.values() for f in fs]
    raw = {n: parse(n, r) for n, r in raws.items()} | {n: official._read(n) for n in names}
    pound = raw["IR3TIB01GBM156N"]
    raw["IR3TIB01GBM156N"] = pl.concat([early_pound(), pound])
    return raw


def rates(raw: dict[str, pl.DataFrame], curves: dict[str, pl.DataFrame]) -> dict:
    """Currency -> its 3-month rate as a fraction, by the date it is known."""
    yen = curves["EUDP3MJPY"].drop_nulls().select("date", rate=pl.col("value") / 100)
    return {c: known(raw, names) for c, names in RATES.items()} | {"JPY": yen}


def _load(raw: dict[str, pl.DataFrame], curves: dict[str, pl.DataFrame]) -> dict:
    """Every date. Unguarded: only load() and quality() call it."""
    rate = rates(raw, curves)
    out = {}
    for c, (name, per_dollar, start) in CURRENCIES.items():
        price = raw[name].drop_nulls()
        if per_dollar:
            price = price.with_columns(value=1 / pl.col("value"))
        if c == "EUR":
            mark = raw["mark"].drop_nulls().with_columns(value=MARK / pl.col("value"))
            price = pl.concat([mark.filter(pl.col("date") < price["date"].min()), price])
        price = price.filter(pl.col("date") >= start)
        out[c] = financed(price, rate[c], rate["USD"])
    countries = bonds._load(curves)
    for c in BONDS:
        df = countries[c].drop_nulls()
        y, short = df["yield"].to_numpy(), df["short"].to_numpy()
        days = df["date"].diff().dt.total_days().to_numpy()[1:]
        out[f"{c}10"] = df[1:].select(
            "date",
            excess=pl.Series(bonds.hold(c, y[:-1], y[1:], days, short[:-1])),
            carry=pl.col("yield") - pl.col("short"),
        )
    # from the start of the dollar's float: nothing else is held before
    out["SPX"] = indices._read(indices.US).select("date", excess="mkt_rf").drop_nulls()
    out["SPX"] = out["SPX"].filter(pl.col("date") >= date(1973, 3, 19))
    out["NKY"] = financed(raw["NIKKEI225"], None, rate["JPY"]).select("date", "excess")
    days = sessions(raw)
    for k, (a, b) in ENERGY.items():
        out[k] = rolled(raw[a], raw[b], expiries(k, days))
    return out


def load(unseal_for: str | None = None) -> dict[str, pl.DataFrame]:
    """Market -> date, excess return and, but for stock indices, carry: the only read for research.

    Up to 17 February 2023. `unseal_for` adds August 2023 to May 2026 for every market, in the
    access that src.markets, src.flows and src.bonds also use, one for each family. Energy ends on
    5 April 2024, when its source stopped.
    """
    if unseal_for is not None:
        unseal(unseal_for, "trend and carry markets", sample="markets")
    day = pl.col("date")
    served = day < markets.RESEARCH_END.date()
    if unseal_for is not None:
        served |= day.is_between(markets.HOLDOUT_START.date(), HOLDOUT_END)
    return {k: df.filter(served) for k, df in _load(_raw(), bonds._raw()).items()}


def roll_check(market: str, front: pl.DataFrame, second: pl.DataFrame, days: list[date]) -> dict:
    """Is the nearest contract the second one of the session before? By sessions from the expiry.

    Share of cases in which its price is closer to that one than to the nearest of the session
    before, among those where the two were over 2 % apart. It must peak at 0, the day after.
    """
    df = front.rename({"value": "front"}).join(second, on="date").drop_nulls()
    price = {d: (f, s) for d, f, s in df.iter_rows() if f > 0}
    at = {d: i for i, d in enumerate(days)}
    out = {}
    for k in range(-3, 4):
        hits = []
        for i in (at[d] + k for d in expiries(market, days)):
            if 0 <= i < len(days) - 1 and days[i] in price and days[i + 1] in price:
                (f, s), now = price[days[i]], price[days[i + 1]][0]
                if abs(np.log(s / f)) > 0.02:
                    hits.append(abs(np.log(now / s)) < abs(np.log(now / f)))
        out[k] = round(float(np.mean(hits)), 2)
    return out


def against_histdata(df: pl.DataFrame, market: str, zone: str, clock: tuple, sign: int) -> dict:
    """Moves of five sessions against those of another source at the same hour. Never a mean."""
    local = pl.col("time").dt.convert_time_zone(zone)
    before = (local.dt.time() <= pl.time(*clock)) & (local.dt.hour() >= clock[0] - 1)
    bars = markets._scan([market]).filter(pl.col("time") < markets.RESEARCH_END, before)
    last = bars.select(date=local.dt.date(), p="close", time="time").collect().sort("time")
    last = last.group_by("date", maintain_order=True).agg(pl.col("p").last())
    level = df.with_columns(ours=pl.col("excess").log1p().cum_sum())
    j = level.join(last, on="date").sort("date")
    move = j.select(pl.col("ours").diff(5), theirs=sign * pl.col("p").log().diff(5)).drop_nulls()
    return {
        "sessions": j.height,
        "correlation_5d": round(move.select(pl.corr("ours", "theirs")).item(), 4),
        "sd_of_difference_bp": round(1e4 * (move["ours"] - move["theirs"]).std(), 1),
    }


def quality() -> dict:
    """Structure on every date, sealed ones included (PROTOCOL §3). Counts, never returns."""
    raw = _raw()
    data = _load(raw, bonds._raw())
    out = {}
    for k, df in data.items():
        df = df.filter(pl.col("date") <= HOLDOUT_END)
        level = df.select("date", level=pl.col("excess").log1p().cum_sum().exp())
        per_year = df.group_by(pl.col("date").dt.year()).len().sort("date")[1:-1]
        size = 0.02 if CLASS[k] in ("currency", "bond") else 0.10
        out[k] = {
            "first": df["date"].min(),
            "last": df["date"].max(),
            "sessions": df.height,
            "sessions_per_year": (per_year["len"].min(), per_year["len"].max()),
            "duplicates": df.height - df["date"].n_unique(),
            "longest_gap_days": df["date"].diff().dt.total_days().max(),
            f"undone_over_{size:.0%}": undone(level, "level", size),
        }
    days = sessions(raw)
    for k, (a, b) in ENERGY.items():
        out[k]["sessions_absent"] = sum(d >= out[k]["first"] for d in days) - out[k]["sessions"]
        out[k]["rolls"] = data[k]["roll"].sum()
        out[k]["roll_check"] = roll_check(k, raw[a], raw[b], days)
    for c, names in RATES.items():
        if len(names) == 2:
            j = raw[names[0]].join(raw[names[1]], on="date").drop_nulls()
            out[c]["call_against_3_months_p95"] = (
                (j["value"] - j["value_right"]).abs().quantile(0.95)
            )
    noon, tokyo = (markets.NY, (12, 0)), (markets.TOKYO, (15, 0))
    for k, m, sign in [("EUR", "EURUSD", 1), ("GBP", "GBPUSD", 1), ("JPY", "USDJPY", -1),
                       ("CAD", "USDCAD", -1), ("CHF", "USDCHF", -1), ("AUD", "AUDUSD", 1),
                       ("NZD", "NZDUSD", 1)]:  # fmt: skip
        out[k]["histdata"] = against_histdata(data[k], m, *noon, sign)
    out["NKY"]["histdata"] = against_histdata(data["NKY"], "JPXJPY", *tokyo, 1)
    out["CL"]["histdata"] = against_histdata(data["CL"], "WTIUSD", markets.NY, (14, 30), 1)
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
