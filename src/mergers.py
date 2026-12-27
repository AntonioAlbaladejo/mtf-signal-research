"""Companies with a cash offer to buy them (PROTOCOL §34, DATA §36).

    uv run python -m src.mergers download    # filings of the SEC, 2 h; it resumes
    uv run python -m src.mergers build       # reads the offers and how they ended, 10 min
    uv run python -m src.mergers quality     # counts by year and by end, no gains
    uv run python -m src.mergers power       # costs, noise and power, no gains
    uv run python -m src.mergers random      # validation on random signs, logged, only if it enters

An offer is taken from the first public document that states its price, never from what came later.
"""

import gzip
import html
import json
import math
import re
import sys
from bisect import bisect_right
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import date, timedelta
from functools import cache
from multiprocessing import get_context

import numpy as np
import polars as pl

from src import indices, insiders, registry, spacs, stocks
from src.cells import chance
from src.data import DATA
from src.sec import get
from src.stats import N, block_bootstrap, bootstrap_test

ROOT = DATA / "mergers"
START, END = date(2010, 1, 1), date(2021, 1, 1)  # nothing is read from END on
SITE = "https://www.sec.gov/Archives/"
API = "https://data.sec.gov/submissions/"
DIRECT = ("SC14D9C", "SC TO-C", "PREM14A", "PREM14C", "SC TO-T", "SC 14D9", "DEFM14A", "DEFM14C")
LETTER = "DEFA14A"  # also used for ordinary meetings, so it needs a signed agreement next to it
KEPT = re.compile(r"(8-K|25|25-NSE|15-12[BG]|SC TO-T|SC 14D9|DEFM14[AC]|10-[KQ]|SC TO-I|S-4|N-CSR"
                  r"|SC 13E3|DEFA14A|S-1|424B\d)(/A)?")  # fmt: skip
LONGEST = 730  # days followed after an offer
WAIT, NEAR, WORST = 5, 0.25, 0.25  # sessions to enter, distance of the entry, loss if unknown
BETA = 0.145
RATES = {"assumed": 0.024 * 2 / 3, "a third": 0.024 / 3, "two thirds of the old": 0.04 * 2 / 3}
FIRST = 400_000  # bytes read of each document

# documents read one by one and found not to offer that cash for every share of the company:
# buyers, part of the shares, payment in shares, new shares, a price that is not the offer
WRONG = set(
    """
    0001615774-18-003381 0001193125-13-265771 0001193125-11-241027 0000064803-15-000029
    0000950123-10-111556 0001193125-11-166771 0000902664-13-000085 0001193125-13-155216
    0001193125-20-304075 0001193125-12-423563 0001193125-16-510930 0001104659-14-084686
    0001437749-12-004391 0001047469-13-009421 0000743316-13-000046 0001104659-18-011110
    0001140361-14-034624 0001193125-11-115603 0001157523-13-000054 0001193125-17-186204
    0001193125-13-421802 0001178913-14-003225 0001193125-10-044136 0001193125-10-238166
    0001193125-12-468906 0001193125-10-062480 0001193125-17-348194 0001193125-10-127271
    0001104659-10-058116 0001193125-15-243295 0001193125-17-271289 0001193125-15-237430
    0001144204-13-013986 0001193125-13-440296 0001104659-14-051333 0001193125-10-154991
    0001299933-10-002593 0001193125-18-107761 0001104659-18-004779 0001193125-10-007851
    0001213900-20-000994 0001144204-13-002776 0001193125-15-058446 0001193125-17-220188
    0001193125-16-436189 0001104659-16-133782 0001213900-20-041096 0001193125-19-296164
    """.split()
)
MISREAD = {1478950}  # its closing 8-K gives another figure: the last offer is used


def index() -> pl.DataFrame:
    """Every filing of those forms in 2010-2020: form, cik, day and path."""
    out = []
    for year in range(START.year, END.year):
        for q in (1, 2, 3, 4):
            url = f"{SITE}edgar/full-index/{year}/QTR{q}/form.gz"
            raw = spacs.fetch(ROOT / "index" / f"{year}q{q}.gz", url)
            for line in gzip.decompress(raw).decode("latin-1").splitlines():
                if (form := line[:12].strip()) in (*DIRECT, LETTER):
                    _, cik, day, path = line.rstrip().rsplit(None, 3)
                    out.append((form, int(cik), date.fromisoformat(day), path))
    return pl.DataFrame(out, schema=["form", "cik", "day", "path"], orient="row").unique()


def listed(rows: pl.DataFrame) -> pl.DataFrame:
    """Those of companies with some price in the 30 days before."""
    px = stocks.load(END).select("cik", "session").sort("session")
    return (
        rows.sort("day")
        .join_asof(px, left_on="day", right_on="session", by="cik", tolerance="30d",
                   check_sortedness=False)
        .drop_nulls("session")
        .drop("session")
    )  # fmt: skip


def history(cik: int) -> None:
    """Forms, days, items and numbers of the filings of one company, until END."""
    path = ROOT / "companies" / f"{cik}.json"
    if path.exists():
        return
    about = json.loads(get(f"{API}CIK{cik:010d}.json"))
    lists = [about["filings"]["recent"]]
    lists += [json.loads(get(API + f["name"])) for f in about["filings"]["files"]
              if f["filingTo"] >= str(START)]  # fmt: skip
    rows = {
        row
        for t in lists
        for row in zip(t["filingDate"], t["form"], t["items"], t["accessionNumber"], strict=True)
        if str(START) <= row[0] < str(END) and KEPT.fullmatch(row[1])
    }
    out = {"sic": about["sic"], "name": about["name"], "filings": sorted(rows)}
    spacs.save(path, json.dumps(out).encode())


@cache
def filings(cik: int) -> list[tuple[date, str, set[str], str]]:
    raw = json.loads((ROOT / "companies" / f"{cik}.json").read_bytes())
    return [(date.fromisoformat(d), f, set(i.split(",")), a) for d, f, i, a in raw["filings"]]


def signed(cik: int, day: date) -> bool:
    """Is there an 8-K with a new agreement (item 1.01) around that day? It is due in four
    business days, so this only saves downloads: it says nothing of how the offer ends."""
    near = (day - timedelta(days=5), day + timedelta(days=6))
    return any(near[0] <= d <= near[1] and "1.01" in i for d, _, i, _ in filings(cik))


def document(path: str) -> str | None:
    """The first part of a filing, as downloaded."""
    file = ROOT / "documents" / (path.rsplit("/", 1)[1] + ".gz")
    if not file.exists():
        try:
            raw = get(SITE + path, limit=FIRST)
        except OSError as e:
            if getattr(e, "code", 0) != 404:
                raise
            return None
        spacs.save(file, gzip.compress(raw))
    return gzip.decompress(file.read_bytes()).decode("latin-1")


def attempted(path: str) -> bool:
    """Is the document on disk, or missing for good? False if the site failed."""
    try:
        document(path)
    except OSError:
        return False
    return True


def candidates() -> pl.DataFrame:
    rows = listed(index())
    keep = [f != LETTER or signed(c, d) for f, c, d in rows.select("form", "cik", "day").rows()]
    return rows.filter(pl.Series(keep, dtype=pl.Boolean)).sort("day", "path")


def download() -> None:
    rows = listed(index())
    with ThreadPoolExecutor(12) as pool:  # they share the queue of src.sec, 5 requests a second
        for i, _ in enumerate(pool.map(history, rows["cik"].unique().sort())):
            if i % 500 == 0:
                print("companies", i, flush=True)
        paths = candidates()["path"].unique().sort()
        print("documents", len(paths), flush=True)
        lost = 0
        for i, got in enumerate(pool.map(attempted, paths)):
            lost += not got
            if i % 500 == 0:
                print(i, lost, flush=True)
    print("failed", lost, "(run it again if not 0)")


MONEY = r"\$ ?(\d{1,3}(?:,\d{3})*(?:\.\d{1,4})?)(?!\d|\.\d| ?(?:million|billion|[MB]N?\b))"
PRICE = [re.compile(p, re.I) for p in (
    MONEY + r"(?:,? net)?(?: per (?:common |ordinary )?(?:share|unit))?[^.$;]{0,60}?,? in cash",
    r"(?:receive|cash|(?:offer|purchase|acquisition|merger) price|(?<!aggregate )consideration)"
    r"[^.$;]{0,80}? " + MONEY + r",?(?: in cash)?,? (?:per|for each|a|for every)"
    r" (?:\w+ ){0,3}(?:share|unit)",
    r"right to receive (?:an amount )?(?:in cash )?(?:equal to )?(?:the )?" + MONEY,
)]  # fmt: skip
MIXED = re.compile(
    r"exchange ratio|contingent (?:value|payment) right|\bCVRs?\b|stock election|cash election"
    r"|\bup to [\d,]+ (?:of its |of the )?(?:issued |outstanding )*(?:shares|units)"
    r"|\d ?% of (?:the )?(?:current|outstanding) (?:\w+ )?(?:shares|stock)"
    r"[^.]{0,40}(?:exchanged|for \$)"
    r"|in cash and (?:\w+ ){0,3}\d*\.\d+|(?:and|plus) \d*\.\d+ (?:of an? )?(?:\w+ ){0,5}shares?",
    re.I,
)
DEAL = re.compile(r"merger agreement|agreement and plan of merger|tender offer|definitive agreement"
                  r"|to acquire all|proposal to acquire|transaction agreement", re.I)  # fmt: skip
THIRD = re.compile(
    r"merger agreement|purchase agreement|be acquired by|to acquire all|hostile"
    r"|unsolicited",
    re.I,
)  # someone else buys, though the company files
TAKEOVER = re.compile(
    r"right to receive|acquire all|(?:be|been) acquired by|for all (?:of )?(?:the |our )?outstand"
    r"|acquisition (?:of [\w ,.&']{1,60} )?by |for each (?:outstanding )?share|net to the seller"
    r"|(?:holders|you) (?:will|would) (?:be entitled to )?receive",
    re.I,
)
OTHER = re.compile(  # what comes before the price of something else
    r"(conversion|exercise|strike|floor|closing|sales?|average|trading|market|reported)"
    r" (sales? )?(price|value)[^$]{0,60}$|floor of $|(dividend|be issued)[^$]{0,60}$",
    re.I,
)
READ = 80_000  # characters read of each text


def plain(raw: str) -> str:
    body = raw[max(raw.find("</SEC-HEADER>"), 0) :]
    body = re.sub(r"(?is)<(script|style|title).*?</\1>", " ", body)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", body)))


def cash_price(text: str) -> float | None:
    """The price a share in cash that a text repeats most, by the clearest wording it has."""
    for pattern in PRICE:
        found = [
            float(x[1].replace(",", ""))
            for x in pattern.finditer(text[:READ])
            if not OTHER.search(text[max(0, x.start(1) - 90) : x.start(1) - 1].rstrip("$ "))
        ]
        if found := [x for x in found if x >= 0.5]:
            return max(found, key=found.count)  # the first one if they tie
    return None


def parties(raw: str) -> tuple[set[int], set[int]]:
    """Companies whose shares are the subject of a filing, and those that filed it."""
    head = raw[: raw.find("</SEC-HEADER>")]
    subject, filer = set(), set()
    for part in re.split(r"\n(?=(?:SUBJECT COMPANY|FILED BY|FILER):)", head)[1:]:
        found = re.search(r"CENTRAL INDEX KEY:\s*(\d+)", part)
        if found:
            (filer if part.startswith("FILED BY") else subject).add(int(found[1]))
    return subject, filer


def offer(raw: str, cik: int) -> tuple[float | None, str]:
    """Price in cash that a filing offers for the shares of a company, or why there is none."""
    subject, filer = parties(raw)
    text = plain(raw)[:READ]
    if cik not in subject:
        return None, "of another company"
    if re.search(r"self[- ]tender|to repurchase", text, re.I) and "SC TO" in raw[:3000]:
        return None, "own shares"
    if filer == {cik} and not THIRD.search(text):
        return None, "own shares"
    if not DEAL.search(text) or not TAKEOVER.search(text):
        return None, "no purchase"
    if len(re.findall(r"trust account", text, re.I)) > 2:
        return None, "blank check"
    price = cash_price(text)
    if price is None:
        return None, "no price in cash"
    return (None, "mixed") if MIXED.search(text) else (price, "read")


def read(row: tuple[str, int, date, str]) -> tuple:
    form, cik, day, path = row
    raw = document(path)
    return (form, cik, day, path, *(offer(raw, cik) if raw else (None, "missing")))


def readings() -> pl.DataFrame:
    """What was read in every candidate, kept on disk: 1 min."""
    rows = candidates()
    with ProcessPoolExecutor(4, mp_context=get_context("spawn")) as pool:
        out = list(pool.map(read, rows.select("form", "cik", "day", "path").rows(), chunksize=50))
    schema = {"form": pl.String, "cik": pl.Int64, "day": pl.Date, "path": pl.String,
              "price": pl.Float64, "why": pl.String}  # fmt: skip
    return pl.DataFrame(out, schema=schema, orient="row")


def bought(cik: int, day: date, last: date) -> tuple[date, str] | None:
    """Day and number of the filing that says the company was bought: the 8-K of the closing with
    the shares withdrawn at about the same time or, without it, the withdrawal of a company that
    never reports again and did not go bankrupt."""
    rows = [x for x in filings(cik) if day < x[0] <= last]
    gone = [(d, a) for d, f, _, a in rows if f in ("25", "25-NSE", "15-12B", "15-12G")]
    for d, f, items, number in rows:
        closing = "5.01" in items or "3.01" in items and items & {"2.01", "3.03", "5.03"}
        if f == "8-K" and closing and any(-10 <= (g - d).days <= 30 for g, _ in gone):
            return d, number
    if gone and not any("1.03" in i for _, _, i, _ in rows):
        # those with bonds go on reporting, but leave the exchange and the register together
        first = gone[0][0]
        both = {f[:2] for d, f, _, _ in rows if f[:2] in ("25", "15") and (d - first).days <= 90}
        later = any(f in ("10-K", "10-Q") and d > first for d, f, _, _ in filings(cik))
        if len(both) == 2 or not later:
            return gone[0]
    return None


def broken(cik: int, day: date, last: date) -> date | None:
    """Day of the 8-K that ends the agreement, unless it comes with a better one."""
    rows = [x for x in filings(cik) if day < x[0] <= last and x[1].startswith("8-K")]
    for d, _, items, number in rows:
        if "1.02" not in items or items & {"5.01", "3.01", "2.01"}:
            continue
        if any("1.01" in i and abs((e - d).days) <= 5 for e, _, i, _ in rows):
            continue
        text = plain(document(f"edgar/data/{cik}/{number}.txt") or "")[:READ]
        if re.search(r"terminat[^.]{0,200}(merger|offer|purchase) agreement"
                     r"|(merger|offer|purchase) agreement[^.]{0,200}terminat"
                     r"|terminat[^.]{0,100}agreement and plan of merger", text, re.I):  # fmt: skip
            return d
    return None


def ending(cik: int, day: date, price: float) -> tuple[str, date | None, float | None]:
    """How an offer ended by documents: what happened, when it was known and the cash paid."""
    last = min(day + timedelta(days=LONGEST), END - timedelta(days=1))
    done, fell = bought(cik, day, last), broken(cik, day, last)
    if fell and (done is None or fell < done[0]):
        return "broken", fell, None
    if done:
        text = plain(document(f"edgar/data/{cik}/{done[1]}.txt") or "")
        paid = None if cik in MISREAD or MIXED.search(text) else cash_price(text)
        return "bought", done[0], paid if paid and 0.7 < paid / price < 2 else None
    alive = [d for d, f, _, _ in filings(cik) if f in ("10-K", "10-Q") and (d - day).days >= 365]
    if alive:
        return "lapsed", alive[0], None
    return ("open" if (END - day).days < 365 + 91 else "unknown"), None, None


def events(rows: pl.DataFrame) -> pl.DataFrame:
    """One row per offer: the first document with a price, how it ended and the prices traded.
    Only of offers whose first document has a price read within five sessions near the offer."""
    known_prices = prices().join(rows.select("cik").unique(), on="cik", how="semi")
    px = {c: g.sort("session") for (c,), g in known_prices.group_by("cik")}
    out = []
    for (cik,), g in (
        rows.filter(pl.col("price").is_not_null())
        .sort("day", "path")
        .group_by("cik", maintain_order=True)
    ):
        free = START
        for form, day, path, price in g.select("form", "day", "path", "price").iter_rows():
            if day < free or path.rsplit("/", 1)[1].removesuffix(".txt") in WRONG:
                continue
            row = {"cik": cik, "form": form, "day": day, "path": path, "price": price}
            if blocked(cik):
                break
            how, known, paid = ending(cik, day, price)
            trade = traded(px[cik], day, price, how, known, paid, last_offer(g, day, known, price))
            out.append(row | {"how": how, "known": known, "paid": paid} | trade)
            free = (
                known if how == "broken" else day + timedelta(LONGEST if how == "bought" else 365)
            )
    return pl.DataFrame(out, infer_schema_length=None)


def blocked(cik: int) -> bool:
    """Funds and blank-check companies."""
    about = json.loads((ROOT / "companies" / f"{cik}.json").read_bytes())
    return about["sic"] == "6770" or any(f.startswith("N-CSR") for _, f, _, _ in filings(cik))


def last_offer(g: pl.DataFrame, day: date, known: date | None, price: float) -> float:
    """The last price in the documents before the end that is plausible as a change of the first."""
    late = g.filter(pl.col("day") >= day, pl.col("day") <= (known or END),
                    pl.col("price").is_between(0.7 * price, 2 * price))  # fmt: skip
    return late["price"][-1] if late.height else price


@cache
def prices() -> pl.DataFrame:
    return stocks.load(END).select("cik", "session", "price", "adjusted", "split")


def traded(px, day, price, how, known, paid, last) -> dict:
    """Entry and exit of an offer. `status` says why it cannot be used, if so."""
    calendar = sessions()
    first = bisect_right(calendar, day)  # the session after the document
    window = px.filter(pl.col("session").is_in(calendar[first : first + WAIT]))
    none = {"status": "no price", "entry": None, "paid_in": None, "exit": None, "out": None}
    if not window.height:
        return none
    e = window.row(0, named=True)
    if known and known <= e["session"]:
        return none | {"status": "over"}
    if abs(e["price"] / price - 1) > NEAR:
        return none | {"status": "far"}
    later = px.filter(pl.col("session") > e["session"])
    in_units = later.with_columns(value=pl.col("adjusted") * e["price"] / e["adjusted"])
    if how == "bought":
        end, value = known, paid or last
    else:
        after = in_units.filter(pl.col("session") > known) if known else in_units[:0]
        row = after[:1] if after.height else in_units[-1:]
        if not row.height and how == "open":
            return none
        if not row.height:
            how, end, value = "unknown", e["session"], e["price"]
        else:
            if known and not after.height:
                how = "unknown"  # it ended, but no price came later
            end, value = row["session"][0], row["value"][0]
        value *= 1 - WORST if how == "unknown" else 1
    return {"status": "used", "entry": e["session"], "paid_in": e["price"], "exit": end,
            "out": value, "how": how}  # fmt: skip


@cache
def market() -> pl.DataFrame:
    return indices._read(indices.US).filter(pl.col("date") < END).sort("date")


@cache
def sessions() -> list[date]:
    return market()["date"].to_list()


def gains(used: pl.DataFrame, bent: bool = False) -> np.ndarray:
    """Gain of each offer over the bill and the market part (PROTOCOL §34)."""
    m = market()
    days = m["date"].to_numpy()
    a = np.searchsorted(days, used["entry"].to_numpy(), side="right")
    b = np.searchsorted(days, used["exit"].to_numpy(), side="right")
    over = np.append(0, np.cumsum(m["mkt_rf"].to_numpy()))
    bill = np.append(0, np.cumsum(m["rf"].to_numpy()))
    part = BETA * (over[b] - over[a])
    if bent:  # two exposures, by the month of the market
        month = days.astype("datetime64[M]")
        fell = {x: m["mkt_rf"].to_numpy()[month == x].sum() < -0.04 for x in np.unique(month)}
        slope = np.array([0.7745 if fell[x] else 0.1024 for x in month])
        run = np.append(0, np.cumsum(slope * m["mkt_rf"].to_numpy()))
        part = run[b] - run[a]
    return (used["out"] / used["paid_in"] - 1).to_numpy() - (bill[b] - bill[a]) - part


def build() -> None:
    """The offers and how they ended, on disk. Fetches the 8-K that end them: 10 min at first."""
    path = ROOT / "readings.parquet"
    if not path.exists():
        readings().write_parquet(path)
    events(pl.read_parquet(path)).write_parquet(ROOT / "events.parquet")


def load(unknown: bool = False) -> pl.DataFrame:
    """Offers with an entry. Those of unknown end only if asked."""
    d = pl.read_parquet(ROOT / "events.parquet").filter(pl.col("status") == "used")
    assert d["exit"].max() < END and d["entry"].min() >= START
    return d if unknown else d.filter(pl.col("how") != "unknown")


def blocks(used: pl.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    day = used["entry"]
    year = day.dt.year().to_numpy()
    return year * 4 + day.dt.quarter().to_numpy(), year


def error(x: np.ndarray, used: pl.DataFrame) -> dict[str, float]:
    return {k: float(block_bootstrap(x, b, 10_000).std())
            for k, b in zip(("quarters", "years"), blocks(used), strict=True)}  # fmt: skip


def p_value(x: np.ndarray, used: pl.DataFrame, reps: int = 10_000) -> float:
    return max(bootstrap_test(x, b, "two-sided", reps)["p"] for b in blocks(used))


def quality() -> None:
    """Counts only: what was read, and offers by year and by end. No gains."""
    r = pl.read_parquet(ROOT / "readings.parquet")
    e = pl.read_parquet(ROOT / "events.parquet").with_columns(year=pl.col("day").dt.year())
    with pl.Config(tbl_rows=-1, tbl_cols=-1, tbl_width_chars=160):
        print(r.pivot("why", index="form", values="path", aggregate_function="len").fill_null(0))
        print(e.pivot("status", index="year", values="cik", aggregate_function="len").sort("year"))
        used = load(unknown=True).with_columns(
            year=pl.col("entry").dt.year(), held=(pl.col("exit") - pl.col("entry")).dt.total_days()
        )
        ends = used.pivot("how", index="year", values="cik", aggregate_function="len")
        print(ends.fill_null(0).sort("year"))
        print(used.group_by("how").agg(pl.len(), pl.col("held").mean(), median=pl.median("held")))
        print(used["form"].value_counts(sort=True))
        print("cash read in the closing 8-K:", used.filter(pl.col("how") == "bought")["paid"]
              .is_not_null().mean())  # fmt: skip


def spreads() -> pl.DataFrame:
    """Two estimates of the spread, in basis points, of shares with an offer, by price (§34)."""
    x = prices().join(load().select("cik", "entry", "exit"), on="cik").filter(
        pl.col("session").is_between("entry", "exit"), pl.col("split") == 1
    )  # fmt: skip
    key = ["cik", "entry"]
    order = pl.Series(sessions())
    x = x.sort(*key, "session").with_columns(
        at=order.search_sorted(x.sort(*key, "session")["session"])
    )
    near = pl.col("at").diff().over(key) == 1
    x = x.with_columns(
        move=pl.when(near).then(pl.col("price").log().diff().over(key)).clip(-0.1, 0.1)
    )
    x = x.with_columns(before=pl.when(near).then(pl.col("move").shift().over(key)),
                       band=band(pl.col("price")))  # fmt: skip
    out = []
    for (name,), g in x.group_by("band"):
        middle = g["price"].median()
        cents = (g["price"] * 100).round().cast(pl.Int64).to_numpy()
        clustering = insiders.spread_by_clustering(cents) / middle
        reversal = 2 * math.sqrt(max(-(g.select(pl.cov("move", "before")).item() or 0.0), 0))
        used = max(clustering, reversal, 0.01 / middle)
        out.append((name, g.height, middle, 1e4 * clustering, 1e4 * reversal, 1e4 * used))
    head = ["band", "days", "median", "clustering", "reversal", "spread"]
    return pl.DataFrame(out, schema=head, orient="row").sort("median")


def band(price: pl.Expr) -> pl.Expr:
    return price.cut([5, 10, 20, 50], labels=["<5", "5-10", "10-20", "20-50", ">50"]).cast(
        pl.String
    )


def costs(used: pl.DataFrame) -> np.ndarray:
    """Cost of each offer as a share of the price paid: one order, or two if it ends in a sale."""
    x = used.with_columns(band=band(pl.col("paid_in")))
    x = x.join(spreads().select("band", "spread"), on="band", how="left", maintain_order="left")
    orders = np.where(x["how"] == "bought", 1, 2)
    return orders * (x["spread"].to_numpy() / 2e4 + 0.005 / x["paid_in"].to_numpy())


def power() -> None:
    """Noise with the mean taken away, costs and power. It prints no gain, nor its sign."""
    used = load()
    held = (used["exit"] - used["entry"]).dt.total_days().to_numpy()
    cost = costs(used)
    with pl.Config(tbl_cols=-1):
        print(spreads())
    print(f"{len(used)} offers, {held.mean():.0f} days held, cost {cost.mean() * 1e4:.0f} bp")
    x = gains(used)
    x = x - x.mean()
    errors = error(x, used)
    worst = max(errors.values())
    print(f"noise of one offer {x.std():.2%}, error", {k: f"{v:.3%}" for k, v in errors.items()},
          f"if independent {x.std() / len(x) ** 0.5:.3%}")  # fmt: skip
    for name, rate in RATES.items():
        size = rate * held.mean() / 365
        found = [f"{chance(size + c, worst, 0.05):.0%}" for c in (0, cost.mean())]
        print(f"{name}: {rate:.1%} a year, {size:.2%} an offer, power and with cost added", *found)
    need = (N.inv_cdf(0.975) + N.inv_cdf(0.8)) * worst
    print(f"seen 80 % of the time: {need:.2%} an offer, {need * 365 / held.mean():.1%} a year")
    enters = chance(RATES["assumed"] * held.mean() / 365, worst, 0.05) >= 0.8
    print("enters" if enters else "cannot be known")


def validate(maps: int = 2000) -> dict:
    """Maps with the mean removed and a random sign by quarter, through the whole test."""
    used, rng = load(), np.random.default_rng(2)
    x = gains(used)
    x, (quarter, _) = x - x.mean(), blocks(used)
    names, at = np.unique(quarter, return_inverse=True)
    found = [p_value(x * rng.choice([-1.0, 1.0], len(names))[at], used, 1000) < 0.05
             for _ in range(maps)]  # fmt: skip
    return {"alarms": float(np.mean(found)), "passed": bool(np.mean(found) <= 0.058)}


def random() -> None:
    out = validate()
    registry.log("validation", "H37.random", {"cell": "offers", "maps": 2000, "limit": 0.058}, out)
    print(out)


COMMANDS = {"download": download, "build": build, "quality": quality, "power": power,
            "random": random}  # fmt: skip

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in COMMANDS:
        sys.exit(__doc__)
    COMMANDS[sys.argv[1]]()
