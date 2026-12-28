"""The change of contract in Hyperliquid's crude and gas perpetuals: what is needed to test it.

    uv run python -m src.rolls download    # candles, funding, futures curves and calendar, 1 min
    uv run python -m src.rolls quality     # counts, dates and curves; no price near a step
    uv run python -m src.rolls costs       # size of each expected step against its cost
    uv run python -m src.rolls power       # chance that the test sees part of the step, 1 min

Rules in PROTOCOL §41, figures in DATA §42. The gain of the step evenings is never computed here.
Output: data/rolls/<YYYY-MM-DD>/, one read-only copy with its manifest.
"""

import hashlib
import io
import json
import re
import shutil
import sys
import time
from datetime import UTC, date, datetime, timedelta

import numpy as np
import polars as pl
import pypdf
import python_calamine

from src import binance, perps
from src.data import DATA
from src.stats import student_p
from src.weekend import HOLDOUT_START  # closed from 2 October 2026 at 20:00 in New York

ROOT = DATA / "rolls"
FROZEN = ("2026-12-28", "2eb15fe3f9ac560c7b4c4b2b1810c0e4fcdad3f6098a9973f291987eb90fa169")
CANDLES = DATA / "scratch/explora23/velas"  # saved on 28 December 2026: the API keeps only 5,000
CAPTURES = DATA / "scratch/escalon1/wb"  # the calendar of docs.trade.xyz, today and before
STEO = "https://www.eia.gov/outlooks/steo/archives/{}26.pdf"
MARKETS = ("CL", "NATGAS")

# First of the five days on which a fifth of the weight moves; the others are the next weekdays.
# January is deduced from the rule: no version of the calendar that old was found
FIRST = [
    date(2026, 1, 8), date(2026, 2, 6), date(2026, 3, 6), date(2026, 4, 8), date(2026, 5, 7),
    date(2026, 6, 5), date(2026, 7, 8), date(2026, 8, 7), date(2026, 9, 8),
]  # fmt: skip
# The calendar captured in March began the change of April a day before the one in force later
EARLIER = {date(2026, 4, 8): date(2026, 4, 7)}
# Evenings from Monday to Thursday when the futures close early or do not open
SHUT = {
    date(2026, 1, 19), date(2026, 2, 16), date(2026, 4, 2), date(2026, 5, 25), date(2026, 9, 7),
}  # fmt: skip
# Last of the five days averaged by the curves of each issue, from its note. Two notes are wrong:
# January and February say 2025, and the gas of June repeats the day of May
CURVE_END = [
    date(2026, 1, 8), date(2026, 2, 5), date(2026, 3, 9), date(2026, 4, 2), date(2026, 5, 7),
    date(2026, 6, 4), date(2026, 7, 1), date(2026, 8, 6), date(2026, 9, 3),
]  # fmt: skip
ISSUES = "jan feb mar apr may jun jul aug sep".split()

ENTRY = 20  # UTC: the four-hour candle that holds 18:00 in New York all year
LOOKBACK, MIN_HISTORY = 20, 10
MARGIN = 2  # smallest step, in round trips


# --- calendar -----------------------------------------------------------------------------------


def step_days(first: date) -> list[date]:
    """The five days of a change of contract. None of 2026 has a holiday inside."""
    days = (first + timedelta(days=i) for i in range(7))
    return [d for d in days if d.weekday() < 5]


def traded(first: date) -> list[tuple[date, float]]:
    """Its steps that do not fall on a Friday, each with the weight of the next contract before.

    With two versions of the calendar, only the evenings with a step in both.
    """
    both = set(step_days(first)) & set(step_days(EARLIER.get(first, first)))
    return [(d, i / 5) for i, d in enumerate(step_days(first)) if d.weekday() != 4 and d in both]


def comparison(days: list[date]) -> list[date]:
    """Evenings from Monday to Thursday without a step and with the futures open."""
    steps = {d for f in [*FIRST, *EARLIER.values()] for d in step_days(f)}
    return [d for d in days if d.weekday() < 4 and d not in steps and d not in SHUT]


# --- futures curves -----------------------------------------------------------------------------


def polylines(content: str) -> list[tuple[tuple, list[tuple[float, float]]]]:
    """Stroked lines of a PDF page with their colour, in page coordinates."""
    ctm, colour, stack, args, line, out = (1, 0, 0, 1, 0, 0), (), [], [], [], []
    for t in re.findall(r"\((?:\\.|[^()\\])*\)|/[^\s/\[\]<>()]+|[-+.\d]+|[A-Za-z*'\"]+", content):
        if re.fullmatch(r"[-+]?(\d+\.?\d*|\.\d+)", t):
            args.append(float(t))
            continue
        a, b, c, d, e, f = ctm
        if t == "q":
            stack.append((ctm, colour))
        elif t == "Q" and stack:
            ctm, colour = stack.pop()
        elif t == "cm":
            g, h, i, j, k, m = args[-6:]
            ctm = (g * a + h * c, g * b + h * d, i * a + j * c, i * b + j * d)
            ctm += (k * a + m * c + e, k * b + m * d + f)
        elif t in "mlc":
            x, y = args[-2:]
            line = [] if t == "m" else line
            line.append((a * x + c * y + e, b * x + d * y + f))
        elif t == "K":
            colour = tuple(args)
        elif t in ("S", "s", "f", "f*", "B", "n"):
            if t in "Ss" and len(line) > 1:
                out.append((colour, line))
            line = []
        args = []
    return out


def curve(lines: list, spot: list[float], issue: int) -> tuple[dict[int, float], float]:
    """Delivery month of 2026 -> price, and the worst error of the scale.

    The chart draws the past monthly price from January 2021, the forecast and the futures. The
    past, whose values are known, gives the scale.
    """
    upper = [(c, p) for c, p in lines if len(c) == 4 and p[0][1] > 330 and p[-1][0] < 400]
    past = max((p for c, p in upper if 0.2 < c[2] < 0.6), key=len)
    n = 60 + issue - 2  # position of the last month with a price
    if len(past) != n + 1:
        raise ValueError(f"{len(past)} points for {n + 1} months")
    width = (past[-1][0] - past[0][0]) / n
    y = np.array([p[1] for p in past])
    known = min(len(y), len(spot))
    fit = np.polyfit(y[:known], spot[:known], 1)
    worst = float(np.abs(np.polyval(fit, y[:known]) - spot[:known]).max())
    future = next(p for c, p in upper if c[2] == 1)
    month = [(x - past[0][0]) / width - 59 for x, _ in future]
    price = np.polyval(fit, [q for _, q in future])
    # a point in line with its neighbours is not drawn
    return {m: float(np.interp(m, month, price)) for m in (issue + 1, issue + 2)}, worst


def sheet(raw: bytes, column: int) -> dict[date, float]:
    """Month -> value of a column of the spreadsheet behind a chart: 2 the past, 4 the futures."""
    rows = python_calamine.CalamineWorkbook.from_filelike(io.BytesIO(raw)).get_sheet_by_index(0)
    rows = [r for r in rows.to_python(skip_empty_area=False) if len(r) > 4]
    return {
        d.date() if isinstance(d, datetime) else d: v
        for r in rows
        for d, v in [(r[1], r[column])]
        if isinstance(d, date) and isinstance(v, float) and v > 0
    }


def curves(folder) -> pl.DataFrame:
    """Issue and market -> settlement of the contract followed and of the next one."""
    rows = []
    spot = {m: list(sheet((folder / f"spot-{m}.xlsx").read_bytes(), 2).values()) for m in MARKETS}
    for issue, name in enumerate(ISSUES, 1):
        pages = pypdf.PdfReader(folder / f"steo-{name}.pdf").pages
        for page in pages:
            text = page.extract_text() or ""
            if "NYMEX futures price" not in text or "five trading days" not in text:
                continue
            market = "NATGAS" if "Henry Hub natural gas price and NYMEX" in text else "CL"
            lines = polylines(page.get_contents().get_data().decode("latin1"))
            got, worst = curve(lines, spot[market], issue)
            rows.append((issue, market, got[issue + 1], got[issue + 2], worst))
    schema = {"month": pl.Int64, "market": pl.String, "front": pl.Float64, "next": pl.Float64}
    out = pl.DataFrame(rows, schema | {"error": pl.Float64}, orient="row")
    if out.height != len(ISSUES) * len(MARKETS):
        raise ValueError(f"{out.height} curves")
    return out


# --- data ---------------------------------------------------------------------------------------


def download() -> None:
    out = ROOT / datetime.now(UTC).date().isoformat()
    if out.exists():
        raise FileExistsError(f"{out} exists, and snapshots are never overwritten")
    tmp = out.with_name(out.name + ".tmp")
    tmp.mkdir(parents=True, exist_ok=True)
    shutil.copytree(CAPTURES, tmp / "calendar", dirs_exist_ok=True)
    for m in MARKETS:
        shutil.copy(CANDLES / f"{m}_4h.json", tmp / f"candles-{m}.json")
    sheets = DATA / "scratch/escalon1/src2"  # spreadsheets of past issues, from web.archive.org
    for new, old in SHEETS.items():
        shutil.copy(sheets / old, tmp / f"{new}.xlsx")
    for name in ISSUES:
        (tmp / f"steo-{name}.pdf").write_bytes(binance.get(STEO.format(name)))
        time.sleep(1)
    curves(tmp).write_parquet(tmp / "curves.parquet")
    end = int(HOLDOUT_START.timestamp() * 1000) - 1
    perps.history(MARKETS, end).write_parquet(tmp / "funding.parquet")
    files = sorted(p for p in tmp.rglob("*") if p.is_file())
    hashes = {str(p.relative_to(tmp)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    (tmp / "manifest.json").write_text(json.dumps(hashes, indent=1))
    for p in tmp.rglob("*"):
        if p.is_file():
            p.chmod(0o444)
    tmp.rename(out)
    print(out, "manifest", hashlib.sha256((out / "manifest.json").read_bytes()).hexdigest())


SHEETS = {
    "spot-CL": "w1_20260802162319.xlsx",
    "spot-NATGAS": "w22_20260715000000.xlsx",
    "check-CL-2": "w1_20260227201251.xlsx",
    "check-CL-4": "w1_20260410061716.xlsx",
    "check-CL-7": "w1_20260802162319.xlsx",
    "check-NATGAS-3": "w22_20260201000000.xlsx",
    "check-NATGAS-4": "w22_20260715000000.xlsx",
}


def load() -> dict[str, pl.DataFrame]:
    """Four-hour candles by close, hourly funding and curves: the only read for research.

    Nothing from 2 October 2026 at 20:00 in New York. The copy ends there, so opening what follows
    needs another download and its own entry in the registry.
    """
    out = ROOT / FROZEN[0]
    raw = (out / "manifest.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != FROZEN[1]:
        raise ValueError(f"{out} is not the frozen copy")
    rows = [
        (m, r["T"] + 1, float(r["o"]), float(r["c"]), float(r["v"]))
        for m in MARKETS
        for r in json.loads((out / f"candles-{m}.json").read_text())
    ]
    schema = {"market": pl.String, "t": pl.Int64} | dict.fromkeys(
        ("open", "close", "volume"), pl.Float64
    )
    bars = pl.DataFrame(rows, schema, orient="row").with_columns(time=binance.to_utc("t")).drop("t")
    data = {"bars": bars, "funding": pl.read_parquet(out / "funding.parquet")}
    data = {k: v.filter(pl.col("time") < HOLDOUT_START) for k, v in data.items()}
    return data | {"curves": pl.read_parquet(out / "curves.parquet")}


def evenings(bars: pl.DataFrame) -> pl.DataFrame:
    """Day -> gain of the window in each market, **only on comparison evenings**."""
    start = pl.col("time") - timedelta(hours=4)
    df = bars.filter(start.dt.hour() == ENTRY, pl.col("volume") > 0).select(
        "market", day=start.dt.date(), gain=(pl.col("close") / pl.col("open")).log()
    )
    df = df.filter(pl.col("day").is_in(comparison(df["day"].unique().to_list())))
    return df.pivot("market", index="day", values="gain").sort("day").select("day", *MARKETS)


# --- costs and the cells that are traded ---------------------------------------------------------


def round_trip(reduced: bool = True, times: float = 1) -> dict[str, float]:
    """Cost of selling and buying back, in basis points, with funding always against."""
    slip = dict(perps.samples().select("coin", "1000").iter_rows())
    paid = perps.funding().group_by("coin").agg(pl.col("rate").abs().mean() * 4e4)
    paid = dict(paid.iter_rows())
    return {m: 2 * perps.FEE_BP[reduced] + 2 * times * slip[m] + paid[m] for m in MARKETS}


def expected(front: float, following: float, first: date) -> list[float]:
    """Logarithmic move of the reference at each traded step, if no future moved."""
    r = following / front - 1
    return [float(np.log1p((w + 0.2) * r) - np.log1p(w * r)) for _, w in traded(first)]


def cells(data: dict[str, pl.DataFrame], cost: dict[str, float]) -> pl.DataFrame:
    """Month and market -> mean expected step, unit of risk and whether it is traded."""
    quiet = evenings(data["bars"])
    rows = []
    for month, m, front, following, _ in data["curves"].iter_rows():
        first = FIRST[month - 1]
        assert CURVE_END[month - 1] <= traded(first)[0][0]  # settled hours before the entry
        past = quiet.filter(pl.col("day") < first)[m].drop_nulls().tail(LOOKBACK)
        unit = past.std() if len(past) >= MIN_HISTORY else None
        step = float(np.mean(expected(front, following, first)))
        ok = unit is not None and abs(step) * 1e4 >= MARGIN * cost[m]
        rows.append((month, m, step, unit, ok))
    schema = {"month": pl.Int64, "market": pl.String, "step": pl.Float64, "unit": pl.Float64}
    return pl.DataFrame(rows, schema | {"traded": pl.Boolean}, orient="row")


# --- the test and its power ----------------------------------------------------------------------


def blocks(quiet: np.ndarray, side: np.ndarray, k: int) -> np.ndarray:
    """Sum over markets of side times the gain of each run of k evenings less that of the others."""
    n, total = len(quiet), quiet.sum(0)
    runs = np.lib.stride_tricks.sliding_window_view(quiet, k, axis=0).sum(-1)
    return ((runs / k - (total - runs) / (n - k)) * side).sum(1)


def test(months: list[tuple], rng: np.random.Generator, draws: int) -> tuple[float, ...]:
    """Effect in units of risk and its two p-values, by other dates and by months.

    Each month: gains of its step evenings and of its comparison evenings, in units of risk, with
    one column per traded market, and the side of each.
    """
    size = sum(len(side) for *_, side in months)
    real = np.array([((s.mean(0) - q.mean(0)) * side).sum() for s, q, side in months])
    effect = real.sum() / size
    fake = np.zeros(draws)
    for s, q, side in months:
        fake += rng.choice(blocks(q, side, len(s)), draws)
    dates = (1 + (np.abs(fake / size) >= abs(effect)).sum()) / (1 + draws)
    by_month = real / [len(side) for *_, side in months]
    t = by_month.mean() / (by_month.std(ddof=1) / np.sqrt(len(months)))
    return effect, float(dates), student_p(t, len(months) - 1)


def sample(quiet: pl.DataFrame, table: pl.DataFrame) -> list[tuple]:
    """Month -> comparison evenings without mean, side, size and evenings of the step; in risk."""
    out = []
    for (month,), g in table.filter("traded").group_by("month", maintain_order=True):
        x = quiet.filter(pl.col("day").dt.month() == month).select(g["market"].to_list())
        x = x.drop_nulls().to_numpy() / g["unit"].to_numpy()
        step = g["step"].to_numpy() / g["unit"].to_numpy()
        out.append((x - x.mean(0), np.sign(step), np.abs(step), len(traded(FIRST[month - 1]))))
    return out


def power(
    months: list[tuple], share: float, extra: int = 0, only: int = 0, n: int = 2000, draws=1000
) -> float:
    """Share of made-up histories in which the test finds the planted part of the step.

    `extra` adds months drawn from the same ones. `only` keeps one of the p-values: 1 or 2.
    """
    rng, found = np.random.default_rng(0), 0
    for _ in range(n):
        made = []
        for x, side, step, k in months + [months[i] for i in rng.integers(len(months), size=extra)]:
            x = x * rng.choice([-1, 1])
            i = rng.integers(len(x) - k + 1)
            gone = np.arange(i, i + k)
            made.append((x[gone] + share * step * side, np.delete(x, gone, axis=0), side))
        got = test(made, rng, draws)
        found += (got[only] if only else max(got[1:])) < 0.05 and (got[0] > 0 or share == 0)
    return found / n


# --- reports ------------------------------------------------------------------------------------


def quality() -> dict:
    data = load()
    quiet = evenings(data["bars"])
    step = pl.col("time").diff().dt.total_hours()
    out = {}
    for m in MARKETS:
        b = data["bars"].filter(pl.col("market") == m).sort("time")
        out[m] = {
            "candles": b.height,
            "first": str(b["time"][0]),
            "last": str(b["time"][-1]),
            "gaps": b.filter(step > 4).height,
            "without trades": b.filter(pl.col("volume") == 0).height,
            "funding hours": data["funding"].filter(pl.col("coin") == m).height,
            "comparison evenings": quiet[m].drop_nulls().len(),
        }
    c = data["curves"]
    out["curves"] = c.with_columns(pl.col("front", "next", "error").round(3)).to_dicts()
    worst = {}
    for name in SHEETS:
        if name.startswith("check"):
            _, m, month = name.split("-")
            raw = sheet((ROOT / FROZEN[0] / f"{name}.xlsx").read_bytes(), 4)
            true = [raw[date(2026, int(month) + k, 1)] for k in (1, 2)]
            mine = c.filter(pl.col("month") == int(month), pl.col("market") == m)
            mine = mine.select("front", "next").row(0)
            worst[name] = round(1e4 * abs(mine[1] / mine[0] - true[1] / true[0]) / 5, 2)
    return out | {"error of a step against the spreadsheets, bp": worst}


def costs() -> dict:
    data, out = load(), {}
    for name, args in {"reduced": (True, 1), "3x": (True, 3), "normal": (False, 1)}.items():
        cost = round_trip(*args)
        t = cells(data, cost).with_columns(bp=(pl.col("step") * 1e4).round(1))
        g = t.filter("traded")
        paid = [cost[m] for m in g["market"]]
        out[name] = {
            "round trip, bp": {k: round(v, 2) for k, v in cost.items()},
            "cells": g.height,
            "mean step, bp": round(g["bp"].abs().mean(), 1),
            "median step, bp": round(g["bp"].abs().median(), 1),
            "half less costs, bp": round(g["bp"].abs().mean() / 2 - np.mean(paid), 1),
        }
        if name == "reduced":
            unit = (pl.col("unit") * 1e4).round(0).alias("unit, bp")
            out["table"] = t.select("month", "market", "bp", unit, "traded").to_dicts()
    return out


def report() -> dict:
    data = load()
    months = sample(evenings(data["bars"]), cells(data, round_trip()))
    planted = np.array([step.sum() for _, _, step, _ in months])
    top = int(planted.argmax())
    out = {
        "months": len(months),
        "evenings by month": [len(x) for x, *_ in months],
        "without effect": power(months, 0),
        "power": {k: power(months, v) for k, v in SHARES.items()},
        "share of the step, by month": (planted / planted.sum()).round(2).tolist(),
        "half, without the largest month": power(months[:top] + months[top + 1 :], 0.5),
    }
    out["half, with more months"] = {
        len(months) + k: power(months, 0.5, extra=k) for k in range(1, 9)
    }
    names = {"other dates": 1, "months": 2}
    out["one p-value alone"] = {
        k: {"half": power(months, 0.5, only=v), "without effect": power(months, 0, only=v)}
        for k, v in names.items()
    }
    return out


SHARES = {"whole": 1.0, "half": 0.5, "third": 1 / 3}


def main() -> None:
    command = sys.argv[1] if len(sys.argv) == 2 else ""
    if command == "download":
        download()
    elif command in ("quality", "costs", "power"):
        run = {"quality": quality, "costs": costs, "power": report}[command]
        print(json.dumps(run(), indent=1, default=str))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
