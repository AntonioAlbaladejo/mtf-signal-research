"""Shares of blank-check companies (SPACs) below the cash held for them (DATA §21).

    uv run python -m src.spacs download    # fails to deliver, trusts, filings, 40 min; resumes
    uv run python -m src.spacs quality     # companies and days with a price by year, signals
    uv run python -m src.spacs power       # chance of meeting every criterion of PROTOCOL §19

Every file comes from the SEC. The files of fails to deliver carry the close of the day before for
each security with a fail, dead ones included.
"""

import html
import json
import re
import sys
import urllib.error
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from functools import partial
from multiprocessing import get_context
from pathlib import Path

import numpy as np
import polars as pl

from src import official
from src.data import DATA
from src.sec import get
from src.stats import N, bootstrap_test, expected_max, max_drawdown, psr_z

ROOT = DATA / "spacs"
PAGE = "https://www.sec.gov/data-research/sec-markets-data/fails-deliver-data"
API = "https://data.sec.gov"
TRUST = ["AssetsHeldInTrustNoncurrent", "AssetsHeldInTrust", "AssetsHeldInTrustCurrent"]
QUARTERS = [f"CY{y}Q{q}I" for y in range(2009, 2027) for q in (1, 2, 3, 4)][1:-1]
SHARE = 0.9  # of the assets in the trust, in some balance: what tells a SPAC from another company
KEEP = re.compile(
    r"Trust|TemporaryEquity|Redemption|SharesOutstanding|SharesIssued|SaleOfStock|^Assets$"
)


def save(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    part.write_bytes(content)
    part.rename(path)


def fetch(path: Path, url: str) -> bytes | None:
    """The file from disk, or from the SEC the first time. None if the SEC does not have it."""
    if not path.exists():
        try:
            save(path, get(url))
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
            return None
    return path.read_bytes()


def fails() -> None:
    links = set(
        re.findall(r'href="(/[^"]*cnsfails\d{6}[ab][^"]*\.zip)"', get(PAGE).decode("latin-1"))
    )
    for link in sorted(links):
        half = re.search(r"\d{6}[ab]", link)[0]
        if half >= "200907a":  # the SEC does not vouch for the prices of earlier files
            fetch(ROOT / "fails" / f"{half}.zip", f"https://www.sec.gov{link}")


def frame(concept: str, quarter: str) -> dict[int, float]:
    url = f"{API}/api/xbrl/frames/us-gaap/{concept}/USD/{quarter}.json"
    raw = fetch(ROOT / "frames" / f"{concept}-{quarter}.json", url)
    return {r["cik"]: r["val"] for r in json.loads(raw)["data"]} if raw else {}


def candidates() -> list[int]:
    """Companies with nearly all their assets in a trust at the end of some quarter, whatever they
    became later: their present industry code or name would leave out those that merged."""
    out = set()
    for quarter in QUARTERS:
        assets = frame("Assets", quarter)
        for concept in TRUST:
            out |= {
                c for c, v in frame(concept, quarter).items() if v > SHARE * assets.get(c, 9e99)
            }
    return sorted(out)


def company(cik: int) -> None:
    """Facts about the trust and list of filings of one company, reduced to what is used."""
    path = ROOT / "companies" / f"{cik}.json"
    if path.exists():
        return
    facts = json.loads(get(f"{API}/api/xbrl/companyfacts/CIK{cik:010d}.json"))["facts"]
    kept = {
        name: fact["units"]
        for group in facts.values()
        for name, fact in group.items()
        if KEEP.search(name)
    }
    about = json.loads(get(f"{API}/submissions/CIK{cik:010d}.json"))
    lists = [about["filings"]["recent"]]
    lists += [json.loads(get(f"{API}/submissions/{f['name']}")) for f in about["filings"]["files"]]
    filings = [
        row
        for t in lists
        for row in zip(t["form"], t["filingDate"], t["items"], t["accessionNumber"], strict=True)
        if not re.match(r"[345](/A)?$|SC 13", row[0])
    ]
    keys = ("name", "sic", "tickers", "exchanges", "formerNames")
    save(
        path, json.dumps({k: about[k] for k in keys} | {"facts": kept, "filings": filings}).encode()
    )


def lines(page: bytes) -> str:
    """The text of a table of a filing, one cell after another, without its notes."""
    text = html.unescape(re.sub(r"\s*<[^>]+>\s*", "|", page.decode("utf8", "replace")))
    return (
        re.sub(r"[|\s]*\|[|\s]*", "|", text)
        .split("- Definition|")[0]
        .split("|+ References")[0][:6000]
    )


def pages(path: Path) -> bool:
    """Done? The notes of the balances whose figures by class of share are not in the facts. Only
    before SEALED: nothing later is compared with a price."""
    out = ROOT / "pages" / path.name
    about = json.loads(path.read_bytes())
    span = life(about)
    if out.exists() or span is None:
        return True
    backed = {accn for _, _, accn in cash(about["facts"], {})}
    found = {}
    for form, filed, _, accn in about["filings"]:
        inside = str(span[0]) < filed <= min(str(span[1]), str(SEALED))
        if form not in ("10-Q", "10-K") or not inside or accn in backed:
            continue
        for n in (3, 4):  # the page after the balance; an annual report may have one more before
            url = f"https://www.sec.gov/Archives/edgar/data/{path.stem}/{accn.replace('-', '')}"
            try:
                text = lines(get(f"{url}/R{n}.htm"))
            except urllib.error.HTTPError as e:
                if e.code != 404:
                    return False  # the server is busy; the next run asks again
                break
            if re.search("parenthetical", text[:400], re.I):
                found[accn] = text
                break
    save(out, json.dumps(found).encode())
    return True


def redeemable(text: str) -> dict[str, float]:
    """Shares that can be redeemed and their stated price, from the first column of those notes."""
    out: dict[str, float] = {}
    label = ""
    for cell in text.split("|"):
        value = re.fullmatch(r"\$?\s*([\d,]+(\.\d+)?)", cell)
        if not value:
            label = label if re.fullmatch(r"[$/\s]*shares", cell) else cell  # the unit
            continue
        number = float(value[1].replace(",", ""))
        if re.search(r"redempt|redeem|temporary|purchase price", label, re.I):
            if CASH[0] <= number <= CASH[1]:
                out.setdefault(STATED, number)
            elif number > 1e5:
                out.setdefault(SHARES[0], number)
        label = ""  # the other columns are earlier balances
    return out


def download() -> None:
    fails()
    found = candidates()
    print("candidates", len(found), flush=True)
    with ThreadPoolExecutor(12) as pool:  # they share the queue of src.sec, 5 requests a second
        for i, _ in enumerate(pool.map(company, found)):
            if i % 100 == 0:
                print(i, flush=True)
        paths = sorted((ROOT / "companies").glob("*.json"))
        done = sum(pool.map(pages, paths))
    print("notes missing", len(paths) - done, "(run it again if not 0)")


VALUE = [
    "TemporaryEquityCarryingAmountAttributableToParent",
    "TemporaryEquityRedemptionValue",
    "TemporaryEquityAggregateAmountOfRedemptionRequirement",
    "TemporaryEquityCarryingAmountIncludingPortionAttributableToNoncontrollingInterests",
]
SHARES = [
    "TemporaryEquitySharesOutstanding",
    "SharesSubjectToMandatoryRedemptionSettlementTermsNumberOfShares",
]
STATED = "TemporaryEquityRedemptionPricePerShare"
WRONG = 0.1  # a price this far from equal neighbours is an error of the file
LEAST = 1e7  # dollars in the trust
HIGHEST = 10.35  # dollars a share at the listing
CASH = (9.70, 12.50)  # dollars a share; other figures are errors or another kind of company
ALL_REDEEMABLE = "2021-09"  # from here every public share counts as redeemable in the balance
SEALED = date(2024, 1, 1)
LIFE = 36  # months from the listing


def cash(facts: dict, notes: dict[str, str]) -> list[tuple[str, float, str]]:
    """Date of filing, cash per share and filing of each balance (PROTOCOL §19)."""
    seen: dict[tuple[str, str], dict[str, float]] = {}
    filed = {}
    for name in (*VALUE, *TRUST, *SHARES, STATED):
        for unit in facts.get(name, {}).values():
            for f in unit:
                seen.setdefault((f["end"], f["accn"]), {})[name] = f["val"]
                filed[f["end"], f["accn"]] = f["filed"]
    for accn, text in notes.items():
        if ends := [end for end, a in seen if a == accn]:
            known = seen[max(ends), accn]
            known |= {k: v for k, v in redeemable(text).items() if k not in known}
    out, latest = [], ""
    for key in sorted(sorted(seen, reverse=True), key=filed.get):  # the newest of a filing first
        end, known = key[0], seen[key]
        if end < latest:  # the comparative balance of a later filing
            continue
        shares = next((known[s] for s in SHARES if known.get(s)), None)
        ways = [known[v] / shares for v in VALUE if shares and v in known]
        if shares and end >= ALL_REDEEMABLE:
            ways += [known[t] / shares for t in TRUST if t in known]
        ways += [known[STATED]] if STATED in known else []
        good = [w for w in ways if CASH[0] <= w <= CASH[1]]
        if good:
            latest = end
            out.append((filed[key], good[0], key[1]))
    return out


def trusts(facts: dict) -> dict[str, float]:
    """Date of each balance -> the largest trust stated for it."""
    out: dict[str, float] = {}
    for name in TRUST:
        for unit in facts.get(name, {}).values():
            for f in unit:
                out[f["end"]] = max(out.get(f["end"], 0), f["val"])
    return out


def life(about: dict) -> tuple[date, date] | None:
    """Listing and end as a SPAC. The listing is the last prospectus before the first balance with a
    trust. The end is the closing of a merger (item 5.06 of form 8-K, or 2.01 when the company never
    uses it), the exit from the exchange, or LIFE months."""
    assets = {f["end"]: f["val"] for u in about["facts"].get("Assets", {}).values() for f in u}
    held = min(
        (
            d
            for d, v in trusts(about["facts"]).items()
            if v >= LEAST and v > SHARE * assets.get(d, 9e99)
        ),
        default="",
    )
    rows = [(f[1], f[0], f[2] or "") for f in about["filings"]]
    first = max((d for d, form, _ in rows if re.match("424B[1-4]", form) and d <= held), default="")
    if not first:
        return None
    start = date.fromisoformat(first)
    later = [(d, form, items) for d, form, items in rows if d > first]
    closed = [d for d, _, items in later if "5.06" in items]
    closed = closed or [d for d, _, items in later if "2.01" in items]
    left = [d for d, form, _ in later if form in ("25", "25-NSE", "15-12G", "15-12B")]
    limit = start + timedelta(days=round(LIFE * 30.44))
    return start, min([date.fromisoformat(d) for d in closed + left] + [limit])


def tokens(name: str) -> list[str]:
    drop = {
        "CORP",
        "CORPORATION",
        "CO",
        "COMPANY",
        "INC",
        "LTD",
        "LIMITED",
        "THE",
        "PLC",
        "LLC",
        "HOLDINGS",
        "HOLDING",
        "HLDGS",
        "HLDG",
    }
    words = re.sub(r"[.,'’]", "", name.upper())
    words = re.sub(r"\b([A-Z]) (?=[A-Z]\b)", r"\1", words)  # H. I. G.
    return [w for w in re.findall(r"[A-Z0-9&]+", words) if w not in drop]


PLAIN = {"CL", "CLASS", "A", "COM", "COMMON", "STK", "ORD", "SHS", "USD", "NEW"}
ROMAN = re.compile(r"[IVX]+$|\d$")


def short(a: str, b: str) -> bool:
    """CAP for CAPITAL, INVT for INVESTMENT: the letters of `a` in order, the first one shared."""
    letters = iter(b)
    return 2 <= len(a) <= 5 and a[0] == b[0] and not ROMAN.match(a) and all(c in letters for c in a)


def same(company: list[str], text: str) -> bool:
    """Does the description of a security, cut at 30 characters, name the company?"""
    words = tokens(text)
    for i, word in enumerate(company):
        if i == len(words):  # cut, which only a full description can be
            return len(text) >= 29 and i >= 2
        a, b = sorted((word, words[i]), key=len)
        last = i == len(words) - 1 and len(text) >= 29
        if not (a == b or a[:3] == b[:3] == "ACQ" or short(a, b) or (last and b.startswith(a))):
            return False
    rest = words[len(company) :]
    if len(company) == 1 and (words[0] != company[0] or not set(rest) <= PLAIN):
        return False  # one word is the start of many names
    return not (rest and ROMAN.match(rest[0]) and not ROMAN.match(company[-1]))


def closes(path: Path) -> pl.DataFrame:
    """One file of fails: day on which the price was known, which is the session after its close."""
    with zipfile.ZipFile(path) as z:
        raw = z.read(z.namelist()[0])
    rows = pl.read_csv(raw, separator="|", quote_char=None, infer_schema=False,
                       encoding="utf8-lossy", truncate_ragged_lines=True)  # fmt: skip
    rows.columns = ["day", "cusip", "symbol", "fails", "text", "price"]
    return (
        rows.with_columns(
            pl.col("day").str.to_date("%Y%m%d", strict=False),
            pl.col("price").str.strip_chars().cast(pl.Float64, strict=False),
            pl.col("symbol", "text").str.strip_chars(),
        )
        .filter(pl.col("price").is_between(5, 20), pl.col("day").is_not_null())
        .drop("fails")
    )


def companies() -> pl.DataFrame:
    rows = []
    for path in sorted((ROOT / "companies").glob("*.json")):
        about = json.loads(path.read_bytes())
        notes = ROOT / "pages" / path.name
        notes = json.loads(notes.read_bytes()) if notes.exists() else {}
        span, known = life(about), cash(about["facts"], notes)
        if span:
            # what a trust can hold at its age; more is a value over shares counted another way
            known = [
                (f, c)
                for f, c, _ in known
                if c <= HIGHEST * 1.06 ** max((date.fromisoformat(f) - span[0]).days / 365, 0)
            ]
            names = {about["name"], *(n["name"] for n in about["formerNames"])}
            rows.append((int(path.stem), sorted(names), *span, known))
    kind = pl.List(pl.Struct({"filed": pl.String, "cash": pl.Float64}))
    return pl.DataFrame(
        [(*r[:4], [{"filed": f, "cash": float(c)} for f, c in r[4]]) for r in rows],
        schema={"cik": pl.Int64, "names": pl.List(pl.String), "start": pl.Date, "end": pl.Date,
                "known": kind}, orient="row")  # fmt: skip


def matched(prices: pl.DataFrame, spacs: pl.DataFrame) -> pl.DataFrame:
    """Company of each security, by name and dates. One that fits two companies is left out."""
    spans = prices.group_by("cusip", "symbol", "text").agg(
        first=pl.col("day").min(), last=pl.col("day").max()
    )
    by_word: dict[str, list] = {}
    for cik, names, start, end in spacs.select("cik", "names", "start", "end").iter_rows():
        for name in names:
            if words := tokens(name):
                by_word.setdefault(words[0][:3], []).append((words, cik, start, end))
    found = set()
    for cusip, symbol, text, first, last in spans.iter_rows():
        words = tokens(text or "")
        for company, cik, start, end in by_word.get(words[0][:3], []) if words else []:
            if first <= end and last >= start and same(company, text):
                found.add((cusip, symbol, text, cik))
    out = pl.DataFrame(sorted(found), schema=["cusip", "symbol", "text", "cik"], orient="row")
    out = out.filter(pl.col("cik").n_unique().over("cusip") == 1)
    # units and rights: their own words, a fifth letter, or the symbol of the share and one more
    shares = out.group_by("cik").agg(others=pl.col("symbol").unique())
    unit = (
        pl.col("text").str.contains(r"\b(UNITS?|SUBU\w*|UTS?|WTS?|WARR|RIGHTS?|RTS?)\b")
        | pl.col("symbol").str.contains(r"^[A-Z]{4}[UWR]$")
        | (
            pl.col("symbol").str.contains(r"[UWR]$")
            & pl.col("others").list.contains(pl.col("symbol").str.head(-1))
        )
        | pl.col("symbol").str.contains(r"^[A-Z]{3,4}(WS|WT|UN|RT)[A-Z]?$")
    )
    return out.join(shares, on="cik").filter(~unit.any().over("cusip")).drop("others")


def load() -> pl.DataFrame:
    """Prices of the shares while they are SPACs, with the cash per share known before that day.
    From SEALED on it only says whether they exist, in `priced` and `backed` (PROTOCOL §19)."""
    files = sorted((ROOT / "fails").glob("*.zip"))
    with ThreadPoolExecutor(4) as pool:
        prices = pl.concat(pool.map(closes, files))
    spacs = companies()
    rows = (
        prices.join(matched(prices, spacs), on=["cusip", "symbol", "text"])
        .join(spacs.select("cik", "start", "end"), on="cik")
        .filter(
            pl.col("day") > pl.col("start"), pl.col("day") <= pl.col("end") - pl.duration(days=7)
        )
        .unique(["cik", "day"], keep="none")
        .sort("day")
    )
    before, after = (pl.col("price").shift(n).over("cik", order_by="day") for n in (1, -1))
    alone = ((before / after - 1).abs() < WRONG / 2) & (
        (pl.col("price") / before - 1).abs() > WRONG
    )
    rows = rows.filter(~alone.fill_null(False)).sort("day")
    known = (
        spacs.select("cik", "known").explode("known").unnest("known").drop_nulls()
        .with_columns(filed=pl.col("filed").str.to_date()).sort("filed")
    )  # fmt: skip
    rows = rows.join_asof(known, left_on="day", right_on="filed", by="cik", strategy="backward",
                          allow_exact_matches=False, check_sortedness=False)  # fmt: skip
    open_ = pl.col("day") < SEALED
    return rows.with_columns(
        priced=pl.col("price").is_not_null(),
        backed=pl.col("cash").is_not_null(),
        price=pl.when(open_).then("price"),
        cash=pl.when(open_).then("cash"),
    )


GAP, YIELD, SHORTEST = 0.005, 0.02, 0.5  # least difference, least yearly difference, years
TERM = 24  # months from the listing
MOST = 0.05  # of the capital in one company
TAX, TRIAL = 0.21, 10
HALF, FEE = 0.02, 0.005  # dollars a share: least half spread, and commission


def signals(rows: pl.DataFrame) -> pl.DataFrame:
    """Days on which the price is below the cash known before by more than both thresholds."""
    end = pl.col("start") + pl.duration(days=round(TERM * 30.44))
    return (
        rows.filter(pl.col("price").is_not_null(), pl.col("cash").is_not_null())
        .with_columns(
            gap=1 - pl.col("price") / pl.col("cash"),
            term=((end - pl.col("day")).dt.total_days() / 365.25).clip(lower_bound=SHORTEST),
        )
        .with_columns(rate=(pl.col("cash") / pl.col("price") - 1) / pl.col("term"))
        .filter(pl.col("gap") >= GAP, pl.col("rate") >= YIELD)
    )


def half_spread(rows: pl.DataFrame) -> pl.DataFrame:
    """Half of Roll's spread in dollars by year, from prices on three sessions in a row. Changes
    over 2 % are news and are left out."""
    days = rows["day"].unique().sort()
    order = pl.DataFrame({"day": days, "n": range(len(days))})
    step = pl.col("price").diff().over("cik", order_by="day")
    near = pl.col("n").diff().over("cik", order_by="day") == 1
    moves = (
        rows.filter(pl.col("price").is_not_null())
        .join(order, on="day")
        .sort("cik", "day")
        .with_columns(step=pl.when(near & (step.abs() < 0.02 * pl.col("price"))).then(step))
        .with_columns(before=pl.col("step").shift(1).over("cik", order_by="day"))
        .drop_nulls(["step", "before"])
    )
    return (
        moves.group_by(year=pl.col("day").dt.year())
        .agg(pairs=pl.len(), roll=(-pl.cov("step", "before")).clip(lower_bound=0).sqrt())
        .sort("year")
    )


def number(day: date) -> int:
    return 12 * day.year + day.month - 1


def book(rows: pl.DataFrame) -> dict[str, np.ndarray]:
    """Months by companies: weights, price changes `r`, difference with the cash earned each month
    (`rate`) and the cost paid in the first one; and by month, the tax on the interest. A signal of
    one month is held from the next."""
    spread = {y: max(HALF, r or 0) for y, _, r in half_spread(rows).iter_rows()}
    bills = official._read("DTB3").drop_nulls().group_by(m=pl.col("date").dt.truncate("1mo"))
    bills = {number(m): v / 100 for m, v in bills.agg(pl.col("value").mean()).iter_rows()}
    marks = rows.filter(pl.col("price").is_not_null()).sort("day")
    first, last = number(marks["day"].min()), number(SEALED)
    prices = np.full((last - first, rows["cik"].n_unique()), np.nan)
    column = {c: i for i, c in enumerate(rows["cik"].unique().sort())}
    for cik, day, price in marks.select("cik", "day", "price").iter_rows():
        prices[number(day) - first, column[cik]] = price
    prices = pl.DataFrame(prices).fill_nan(None).fill_null(strategy="forward").to_numpy()
    moves = np.zeros_like(prices)
    moves[1:] = np.nan_to_num(prices[1:] / prices[:-1] - 1)
    held, rate, cost = (np.zeros_like(prices) for _ in range(3))
    free: dict[int, int] = {}
    for r in signals(rows).sort("day").iter_rows(named=True):
        now, i = number(r["day"]) - first, column[r["cik"]]
        if now < free.get(i, 0):
            continue
        over = min(r["day"] + timedelta(days=round(365.25 * r["term"])), r["end"])
        stop = free[i] = number(over) - first + 1
        held[now + 1 : stop, i] = 1
        rate[now + 1 : stop, i] = r["rate"] / 12
        if now + 1 < min(stop, len(held)):
            cost[now + 1, i] = (spread[r["day"].year] + FEE) / r["price"]
    count = held.sum(axis=1)
    tax = np.array([TAX * bills[first + m] / 12 for m in range(len(held))])
    used = slice(int(np.argmax(count > 0)), None)
    weight = held * np.minimum(1 / np.maximum(count, 1), MOST)[:, None]
    year = np.array([(first + m) // 12 for m in range(len(held))])
    out = {"r": moves, "weight": weight, "rate": rate, "cost": cost, "tax": tax, "year": year}
    return {k: v[used] for k, v in out.items()}


def criteria(x: np.ndarray, year: np.ndarray, invested: np.ndarray, seed: int) -> dict[str, bool]:
    years = [x[year == y].sum() for y in np.unique(year[invested])]
    quarter = np.arange(len(x)) // 3
    return {
        "deflated": psr_z(x) - expected_max(TRIAL) > N.inv_cdf(0.95),
        "bootstrap": bootstrap_test(x, quarter, seed=seed)["p"] < 0.05,
        "years": np.mean(np.array(years) > 0) >= 2 / 3,
        "best": np.sort(x)[:-3].sum() > 0 and sum(years) - max(years) > 0,
        "drawdown": max_drawdown(x) <= x.std(ddof=1) * len(x) ** 0.5,
    }


# share of the difference that is kept, factor on the costs, largest monthly move in the noise
CASES = [(2 / 3, 1, 9), (1, 1, 9), (1 / 3, 1, 9), (0, 1, 9), (2 / 3, 2, 9), (2 / 3, 0, 9),
         (1, 0, 9), (2 / 3, 1, 0.05), (1, 1, 0.05), (1, 0, 0.05)]  # fmt: skip


def chance(b: dict[str, np.ndarray], job: tuple[float, float, float], reps: int = 1000) -> dict:
    kept, charge, largest = job
    w, on = b["weight"], b["weight"] > 0
    moves = np.clip(b["r"], -largest, largest)
    noise = (w * (moves - moves[on].mean())).sum(axis=1)
    gain = (w * (kept * b["rate"] - b["tax"][:, None] - charge * b["cost"])).sum(axis=1)
    rng, met = np.random.default_rng(0), []
    for i in range(reps):
        x = gain + noise * rng.choice([-1, 1], len(noise))
        met.append(criteria(x, b["year"], on.any(axis=1), i))
    met = pl.DataFrame(met)
    return (
        {"kept": kept, "costs": charge, "largest": largest}
        | {"year_pct": 1200 * gain.mean(), "noise_pct": 100 * noise.std() * 12**0.5}
        | {"all": met.select(pl.all_horizontal(pl.all()).mean()).item()}
        | {c: met[c].mean() for c in met.columns}
    )


def power() -> None:
    b = book(load())
    on = b["weight"] > 0
    count = on.sum(axis=1)
    print("months", len(count), "with positions", int((count > 0).sum()), "positions", on.sum(),
          "capital in use", b["weight"].sum(axis=1).mean().round(2))  # fmt: skip
    by_year = pl.DataFrame({"year": b["year"], "companies": count, "used": b["weight"].sum(axis=1)})
    with get_context("spawn").Pool(4) as pool:
        table = pl.DataFrame(pool.map(partial(chance, b), CASES, chunksize=1))
    with pl.Config(tbl_rows=-1, tbl_cols=-1, tbl_width_chars=160, float_precision=3):
        print(by_year.group_by("year").mean().sort("year"))
        print(table)


def quality() -> None:
    spacs, rows = companies(), load()
    year = pl.col("day").dt.year().alias("year")
    alive = spacs.select(
        "cik",
        year=pl.int_ranges(pl.col("start").dt.year(), pl.col("end").dt.year() + 1),
    ).explode("year")
    alive = alive.group_by("year").agg(alive=pl.len())
    table = rows.group_by(year.cast(pl.Int64)).agg(
        priced=pl.col("cik").n_unique(),
        backed=pl.col("cik").filter("backed").n_unique(),
        days=pl.len(),
        months=pl.struct("cik", pl.col("day").dt.truncate("1mo")).n_unique(),
    )
    with pl.Config(tbl_rows=-1):
        print("companies", len(spacs), "matched", rows["cik"].n_unique())
        print(alive.join(table, on="year", how="left").sort("year"))
        print(half_spread(rows))
        print(
            signals(rows)
            .group_by(year)
            .agg(
                companies=pl.col("cik").n_unique(),
                gap_pct=100 * pl.col("gap").median(),
                yearly_pct=100 * pl.col("rate").median(),
                term=pl.col("term").median(),
            )
            .sort("year")
        )


if __name__ == "__main__":
    {"download": download, "quality": quality, "power": power}[sys.argv[1]]()
