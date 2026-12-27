import io
import zipfile
from datetime import date

import numpy as np
import polars as pl
import pytest

from src import centuries
from src.centuries import CLASSES, REGISTERED, SIGNALS

HERE = (centuries.ROOT / centuries.FROZEN[0]).exists()
copy = pytest.mark.skipif(not HERE, reason="the copy is not on this machine")


def made_up(last: int = 2016, seed: int = 0) -> pl.DataFrame:
    dates = [date(y, m, 1) for y in range(1800, last + 1) for m in range(1, 13)]
    x = np.random.default_rng(seed).normal(0, 0.03, (len(dates), 20))
    names = [f"{s} {k}" for k in CLASSES for s in SIGNALS]
    return pl.DataFrame({"date": dates} | {n: x[:, i] for i, n in enumerate(names)})


def with_all(d: pl.DataFrame) -> pl.DataFrame:
    return d.with_columns(centuries.together(s).alias(f"{s} all") for s in SIGNALS)


def test_nothing_from_1972_on_and_no_currencies_after_1939():
    d = centuries.closed(made_up())
    assert d["date"].max() == date(1971, 12, 1) and d.height == 172 * 12
    late = d.filter(pl.col("date") >= date(1940, 1, 1))
    assert late["trend currencies"].null_count() == late.height == 32 * 12
    assert late["trend stocks"].null_count() == 0
    early = d.filter(pl.col("date") < date(1940, 1, 1))
    assert early["trend currencies"].null_count() == 0


@copy
def test_both_loaders_are_closed_and_later_years_change_nothing(monkeypatch):
    d, other = centuries.load(), centuries.load_other()
    assert max(d["date"].max(), other["date"].max()) == date(1971, 12, 1)
    whole = centuries.parse

    def changed(name, raw):
        late = pl.col("date") >= centuries.CLOSED
        x = whole(name, raw)
        assert x.filter(late).height > 0
        return x.with_columns(pl.when(late).then(9.0).otherwise(pl.exclude("date")).name.keep())

    monkeypatch.setattr(centuries, "parse", changed)
    assert centuries.load().equals(d) and centuries.load_other().equals(other)


@copy
def test_the_columns_are_those_of_the_file():
    d = centuries.load()
    assert set(d.columns) == {"date"} | {f"{s} {k}" for k in (*CLASSES, "all") for s in SIGNALS}
    raw = centuries.indices.verified(centuries.ROOT / centuries.FROZEN[0], None)[centuries.MAIN]
    rows = centuries.sheet(raw, "Data BSV_JFE")
    row = next(r for r in rows[6:] if (r["A"], r["B"]) == (1930, 5))
    mine = d.row(by_predicate=pl.col("date") == date(1930, 5, 1), named=True)
    columns = {"trend stocks": "C", "trend commodities": "E", "momentum bonds": "J",
               "value commodities": "Q", "carry stocks": "U", "month currencies": "AD"}  # fmt: skip
    assert {n: mine[n] for n in columns} == {n: row[c] for n, c in columns.items()}


def test_the_reader_keeps_columns_and_kinds():
    main = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    link = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    cells = '<c r="A1" t="s"><v>1</v></c><c r="AB1"><v>2.5</v></c><c r="C1" t="e"><v>#N/A</v></c>'
    tab = '<sheet name="s" r:id="r1"/>'
    files = {
        "sharedStrings.xml": f"<sst {main}><si><t>a</t></si><si><t>b</t></si></sst>",
        "_rels/workbook.xml.rels": '<x><r Id="r1" Target="worksheets/sheet1.xml"/></x>',
        "workbook.xml": f"<workbook {main} {link}><sheets>{tab}</sheets></workbook>",
        "worksheets/sheet1.xml": f"<worksheet {main}><row>{cells}</row></worksheet>",
    }
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, text in files.items():
            z.writestr(f"xl/{name}", text)
    assert centuries.sheet(out.getvalue(), "s") == [{"A": "b", "AB": 2.5}]


def test_both_kinds_of_dates():
    assert centuries._month("1/31/1927") == centuries._month(9893.0) == date(1927, 1, 1)


def test_the_error_does_not_depend_on_the_mean():
    d = with_all(centuries.closed(made_up()))
    s, n = centuries.by_year(d, "trend stocks")
    e = centuries.year_error(s, n)
    assert e == pytest.approx(0.03 / (172 * 12) ** 0.5, rel=0.12)
    assert centuries.year_error(s + 0.05 * n, n) == pytest.approx(e)


def test_the_assumed_ratio():
    d = with_all(centuries.closed(made_up()))
    assert centuries.sharpe(d, "trend stocks") == pytest.approx(0.62 * 2 / 3)
    # two unrelated classes: (0.62 + 0.88) / root of 2 is 1.06, above the published 1.04
    r = d.select(pl.corr("trend stocks", "trend commodities")).item()
    assert abs(r) < 0.05
    assert centuries.sharpe(d, "trend all") == pytest.approx(1.04 * 2 / 3, rel=0.03)
    assert len(centuries.cells()) == 19 and not any("bonds" in c for c in centuries.cells())
    assert set(REGISTERED) <= set(centuries.cells())


@copy
def test_the_registered_cells_are_those_with_power():
    p = centuries.power()
    assert {c for c, v in p.items() if v >= centuries.MIN_POWER} == set(REGISTERED)


def test_reliability_needs_every_window():
    d = with_all(centuries.closed(made_up()))
    assert centuries.reliable(d, d.drop("trend stocks"), "trend stocks")[0] == "not confirmed"
    assert centuries.reliable(d, d, "carry stocks")[0] == "yes"
    late = pl.col("date") >= date(1950, 1, 1)
    noise = with_all(centuries.closed(made_up(seed=1)))["carry stocks"]
    half = d.with_columns(pl.when(late).then("carry stocks").otherwise(noise).alias("carry stocks"))
    answer, r = centuries.reliable(d, half, "carry stocks")
    assert answer == "no" and r[0] > 0.3 and r[2] > 0.99


def test_costs_follow_the_construction():
    held, traded = centuries.simulated("stocks", "month", 0.3, years=120)
    slow = centuries.simulated("stocks", "value", 0.3, years=120)
    assert traded > 4 * slow[1] and held == pytest.approx(slow[0], rel=0.1)
    # one market held whole: 10 % over 18 % of volatility
    assert held > 0.10 / 0.18
    c = centuries.cost("stocks", "carry")
    assert c["cost"] == pytest.approx(6e-4 * (2 * 6.2 + 4) * c["held"])
    parts = [centuries.cost(k, "carry")["cost"] for k in ("stocks", "commodities")]
    assert centuries.cost("all", "carry")["cost"] == pytest.approx(sum(parts) / 2**0.5)


def test_averages_do_not_help_a_trend_that_skips_a_month():
    r = {(x["prices"], x["rule"]): x["sharpe"] for x in centuries.averages()}
    assert r["averages", "trend"] > 0.12
    assert abs(r["averages", "trend, last month skipped"]) < 0.06
    assert r["averages", "buy what fell in five years"] < -0.04
    assert all(abs(v) < 0.06 for (prices, _), v in r.items() if prices == "closes")


def test_the_validation_passes_on_noise():
    d = with_all(centuries.closed(made_up()))
    out = centuries.validate(d, list(REGISTERED), maps=1000)
    assert 0.03 < out["all_cells"] < 0.075 and out["any_discovery"] < 0.06
    # the real signs are never used: a large gain in every month changes little
    gain = d.with_columns(pl.exclude("date") + 0.02)
    assert max(centuries.validate(gain, list(REGISTERED), maps=1000)["cells"].values()) < 0.12


def test_the_answers_of_a_known_gain():
    d = centuries.closed(made_up())
    year = pl.col("date").dt.year()
    early = pl.when(year < 1875).then(0.02).otherwise(-0.002).alias("momentum stocks")
    d = d.with_columns(pl.col("carry stocks") + 0.006, pl.col("trend stocks") - 0.006, early)
    d = with_all(d)
    names = ("carry stocks", "trend stocks", "momentum stocks", "momentum commodities")
    out = {c: centuries.evaluate(d, d.drop("trend stocks"), c) for c in names}
    centuries.discoveries(out)
    up, down, early, noise = out.values()
    assert up["all"] and up["decades"] == 17 and "1970s" in up["described"]
    assert up["effect"] == pytest.approx(d["carry stocks"].mean())
    assert up["described"]["since 1920"]["n"] == 52 * 12
    assert up["described"]["without the world wars"]["n"] == (172 - 12) * 12
    three = up["described"]["without the 3 best years"]
    assert three["n"] == 169 * 12 and three["effect"] < up["effect"]
    assert up["described"]["blocks of ten years"]["blocks"] == 18
    # a loss is not an effect, however sure, and AQR has no trend
    assert down["p"] < 0.001 and not down["answers"]["exists"]
    assert down["source"] == "not confirmed" and not down["answers"]["reliable"]
    # a gain that ended in 1875 is not stable
    assert early["answers"]["exists"] and not early["answers"]["stable"]
    assert not noise["answers"]["exists"]


def test_the_threshold_counts_every_candidate():
    out = {c: {"p": 0.004, "effect": 1.0, "answers": {}} for c in ("a", "b")}
    centuries.discoveries(out)
    # 0.05 x 2 / 25 is 0.004: two pass together, and one alone would not
    assert all(r["answers"]["exists"] for r in out.values())
    one = {"a": {"p": 0.004, "effect": 1.0, "answers": {}}}
    centuries.discoveries(one)
    assert not one["a"]["answers"]["exists"]
