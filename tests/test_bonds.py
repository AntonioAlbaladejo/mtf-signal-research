import hashlib
import io
import json
import zipfile
from datetime import date

import numpy as np
import polars as pl
import pytest

from src import bonds, indices, official, registry

EDGES = [date(2023, 2, 17), date(2023, 2, 20), date(2023, 7, 31), date(2023, 8, 1),
         date(2026, 5, 29), date(2026, 6, 1)]  # fmt: skip


def workbook(rows: str) -> bytes:
    """A Bank of England workbook with its spot curve on the second sheet."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("xl/workbook.xml", '<sheet name="3. spot, short end" r:id="rId1"/>'
                   '<sheet name="4. spot curve" sheetId="30" r:id="rId2"/>')  # fmt: skip
        z.writestr(
            "xl/_rels/workbook.xml.rels", '<Relationship Id="rId2" Target="worksheets/s.xml"/>'
        )
        z.writestr("xl/worksheets/s.xml", f"<sheetData>{rows}</sheetData>")
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("daily.xlsx", out.getvalue())
    return archive.getvalue()


SHEET = (
    '<row r="1"><c r="B1" t="s"><v>14</v></c></row><row r="2"/>'
    '<row r="4"><c r="A4" t="s"><v>2</v></c><c r="B4"><v>0.5</v></c><c r="U4"><v>10</v></c></row>'
    '<row r="5"><c r="A5" t="s"><v>24</v></c><c r="U5" t="s"><v>24</v></c></row>'
    '<row r="6"><c r="A6" s="19"><v>45658</v></c><c r="B6" s="20"/><c r="U6" s="20"/></row>'
    '<row r="7"><c r="A7" s="19"><v>45659</v></c><c r="U7"><v>4.6</v></c></row>'
)


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setattr(bonds, "ROOT", tmp_path / "bonds")
    monkeypatch.setattr(registry, "TRIALS", tmp_path / "trials.jsonl")
    serial = {d: (d - date(1899, 12, 30)).days for d in EDGES}
    raws = {n: json.dumps([{"date": str(d), "value": 4.0} for d in EDGES]) for n in bonds.SERIES}
    raws |= {
        "fed": "A note, with a comma\nDate,SVENY10,SVENPY10\n"
        + "".join(f"{d},9,4.0\n" for d in EDGES),
        "mof": "Interest Rate,,(Unit : %)\nDate,9Y,10Y\n"
        + "".join(f"{d.year}/{d.month}/{d.day},9,4.0\n" for d in EDGES),
        "boc": '"date","BD"\n' + "".join(f'"{d}","4.0"\n' for d in EDGES),
        "boc_bill": '"date","TB"\n' + "".join(f'"{d}","4.0"\n' for d in EDGES),
        "bundesbank": '"",X,X_FLAGS\n' + "".join(f"{d},4.0,\n" for d in EDGES),
    }
    raws = {k: v.encode() for k, v in raws.items()}
    rows = "".join(f'<row r="9"><c r="A9"><v>{n}</v></c><c r="U9"><v>4</v></c></row>'
                   for n in serial.values())  # fmt: skip
    raws["boe"] = workbook(SHEET + rows)
    out = indices.store(bonds.ROOT / "day", dict.fromkeys(raws, "url"), raws, bonds.parse)
    digest = hashlib.sha256((out / "manifest.json").read_bytes()).hexdigest()
    monkeypatch.setattr(bonds, "FROZEN", ("day", digest))
    monkeypatch.setattr(bonds, "UNPLANNED", {})
    mark = pl.DataFrame({"date": [date(1998, 11, 1)], "value": [3.6]})
    monkeypatch.setattr(official, "_read", lambda name: mark)
    monkeypatch.setattr(bonds, "GERMANY", date(1990, 1, 1))
    return out


def test_research_ends_with_the_other_markets_in_every_country(root):
    data = bonds.load()
    assert set(data) == set(bonds.COUNTRIES) == set(bonds.COST_BP)
    assert all(df["date"].to_list() == EDGES[:1] for df in data.values())
    assert all(df.select("yield", "short").row(0) == (0.04, 0.04) for df in data.values())
    assert registry.records() == []


def test_the_holdout_opens_once_for_every_country_and_never_past_its_end(root):
    data = bonds.load("H21")
    held = [EDGES[0], EDGES[3], date(2025, 1, 2), EDGES[4]]
    assert data["UK"]["date"].to_list() == held
    assert all(d["date"].to_list() == [EDGES[0], *EDGES[3:5]] for c, d in data.items() if c != "UK")
    assert [r["config"]["sample"] for r in registry.records()] == ["markets"]
    with pytest.raises(PermissionError):
        bonds.load("H21.b")


def test_a_changed_file_is_refused(root):
    (root / "boc").chmod(0o644)
    (root / "boc").write_text('"date","BD"\n"2020-01-02","1.0"\n')
    with pytest.raises(ValueError, match="changed"):
        bonds.load()


def test_the_10_year_column_of_the_spot_curve_is_read_and_holidays_are_null():
    df = bonds.parse("boe", workbook(SHEET))
    assert df.rows() == [(date(2025, 1, 1), None), (date(2025, 1, 2), 4.6)]


def test_a_planned_session_without_a_yield_keeps_its_row(root, monkeypatch):
    monkeypatch.setattr(bonds, "UNPLANNED", {"US": "2023-02-16 2023-02-20"})
    raw = bonds._raw()
    raw["fed"] = pl.DataFrame({"date": [date(2023, 2, 15), EDGES[0]], "value": [3.0, 4.0]})
    raw["DEGVB10Y"] = raw["fed"]
    data = bonds._load(raw)
    assert data["US"]["date"].to_list() == [date(2023, 2, 15), date(2023, 2, 16), *EDGES[:2]]
    assert data["US"]["yield"].to_list() == [0.03, None, 0.04, None]
    # Germany trades on the days of the Bundesbank, with or without a yield from the Riksbank
    assert data["DE"]["date"].to_list() == [date(2023, 2, 15), *EDGES]
    assert data["DE"]["yield"].null_count() == 5


def test_no_row_depends_on_later_yields_or_rates(root):
    raw = bonds._raw()
    changed = {
        n: df.with_columns(
            value=pl.when(pl.col("date") > EDGES[2]).then(9.0).otherwise(pl.col("value"))
        )
        for n, df in raw.items()
    }
    before, after = bonds._load(raw), bonds._load(changed)
    for c in bonds.COUNTRIES:
        past = pl.col("date") <= EDGES[2]
        assert before[c].filter(past).equals(after[c].filter(past))
        assert not before[c].equals(after[c])


def test_a_monthly_average_serves_only_once_the_month_has_ended(root):
    raw = bonds._raw()
    days = [date(1998, 11, 30), date(1998, 12, 1)]
    raw["DEGVB10Y"] = pl.DataFrame({"date": days, "value": [4.0, 4.0]})
    assert bonds._load(raw)["DE"]["short"].to_list()[:2] == [None, pytest.approx(0.036)]


def test_prices_match_those_the_bundesbank_publishes():
    """List of 2 May 2022: coupon, maturity, yield and dirty price; settlement two days later."""
    published = [
        (4.75, date(2034, 7, 4), 0.92, 147.806),
        (5.50, date(2031, 1, 4), 0.80, 140.988),
        (0.25, date(2029, 2, 15), 0.75, 96.773),
        (0.00, date(2032, 2, 15), 0.92, 91.420),
    ]
    for coupon, end, y, dirty in published:
        years = (end - date(2022, 5, 4)).days / 365.25
        # the yield is rounded to 0.005 points, times a duration of 7 to 11 years
        assert 100 * bonds.price(coupon / 100, y / 100, years, 1) == pytest.approx(dirty, abs=0.08)


@pytest.mark.parametrize("country", bonds.COUNTRIES)
def test_an_unchanged_yield_earns_the_yield_less_the_short_rate(country):
    earned = bonds.hold(country, 0.05, 0.05, 5, 0.02)
    # five days of a compounded 5 % less five of a simple 2 %
    assert earned == pytest.approx(5 / 365 * (np.log(1.05) - 0.02), abs=2e-5)


def test_a_zero_coupon_bond_moves_more_than_one_at_par():
    par, zero = (-bonds.hold(c, 0.04, 0.041, 3, 0.04) * 1e3 for c in ("US", "UK"))
    assert par == pytest.approx(8.2, abs=0.1)  # its modified duration at 4 %
    assert zero == pytest.approx(10, abs=0.1)


def test_prices_exist_at_zero_and_negative_yields():
    assert bonds.price(0.0, 0.0, 10, 1) == 1
    assert bonds.hold("DE", 0.0, 0.0, 3, 0.0) == 0
    assert bonds.hold("DE", -0.001, -0.002, 3, -0.005) > 0.009
