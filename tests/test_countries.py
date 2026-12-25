import json
from datetime import date

import numpy as np
import polars as pl
import pytest

from src import countries, registry

YEARS = range(1870, 2021)


@pytest.fixture
def source(monkeypatch, tmp_path):
    """A database of year-end stocks and averaged rates, and the monthly walks they come from."""
    monkeypatch.setattr(registry, "TRIALS", tmp_path / "trials.jsonl")
    rng = np.random.default_rng(1)
    months = [date(y, m, 1) for y in range(1869, 1991) for m in range(1, 13)]
    names = {
        n.removeprefix("price:")
        for k in countries.REFERENCES.values()
        for r in k.values()
        for n in r
    }
    walk = np.exp(np.cumsum(rng.normal(0, 0.05, len(months))))
    refs = {n: pl.DataFrame({"date": months, "value": walk}) for n in names}
    refs = {n: df.filter(pl.col("date").dt.year() <= 1989) for n, df in refs.items()}
    dec = dict(zip([d.year for d in months[11::12]], walk[11::12], strict=True))
    mean = dict(zip([d.year for d in months[::12]], walk.reshape(-1, 12).mean(1), strict=True))
    gain = [dec[y] / dec[y - 1] - 1 if y <= 1989 else 0.5 for y in YEARS]
    rate = [mean[y] if y <= 1989 else 5.0 for y in YEARS]
    db = pl.concat(
        pl.DataFrame({"iso": iso, "year": YEARS, "eq_tr": gain, "eq_capgain": gain, "eq_dp": 0.0,
                      "bond_tr": gain, "stir": rate, "ltrate": rate},
                     schema_overrides={"year": pl.Int32})
        for iso in countries.STRETCHES["stock"]
    )  # fmt: skip
    monkeypatch.setattr(countries, "_raws", lambda: {"jst": b""})
    monkeypatch.setattr(countries, "_database", lambda _: db)
    monkeypatch.setattr(countries, "monthly", lambda _: refs)
    return db, refs


def test_research_ends_in_1989_and_the_sealed_years_open_once(source):
    df = countries.load()
    assert df["year"].max() == 1989
    assert registry.records() == []
    opened = countries.load("H99")
    assert opened["year"].max() == 2020
    later = opened.filter(pl.col("year") > 1989)
    assert later["stock"].null_count() == 0
    assert set(later["stock_clock"]) == {"unchecked"} == set(later["bond_clock"])
    assert opened.filter(pl.col("year") <= 1989).equals(df)
    assert [r["config"]["sample"] for r in registry.records()] == ["countries"]
    with pytest.raises(PermissionError):
        countries.load("H99.b")


def test_only_accepted_and_usable_years_are_served(source):
    df = countries.load()
    usa = df.filter(pl.col("iso") == "USA")
    assert set(usa.filter(pl.col("year") >= 1872)["stock_clock"]) == {"year-end"}
    assert df.filter(pl.col("stock_clock").is_null())["stock"].is_null().all()
    assert df.filter(pl.col("stock_clock").is_null())["dividend_yield"].is_null().all()
    # nothing dates the bonds of Italy
    assert df.filter(pl.col("iso") == "ITA")["bond"].is_null().all()
    for kind, by_country in countries.UNUSABLE.items():
        for iso, years in by_country.items():
            gone = df.filter(pl.col("iso") == iso, pl.col("year").is_in(list(years)))
            assert gone[kind].is_null().all(), (kind, iso)


def test_no_verdict_depends_on_the_sealed_years(source):
    db, refs = source
    changed = db.with_columns(
        pl.when(pl.col("year") > 1989).then(-0.9).otherwise(pl.col(c)).alias(c)
        for c in ("eq_tr", "eq_capgain", "bond_tr", "stir", "ltrate")
    )
    assert countries.clocks(db, refs) == countries.clocks(changed, refs)


def moves(kind: str) -> tuple[dict[int, float], dict]:
    """The yearly changes of a random walk measured in one way, and the candidates."""
    rng = np.random.default_rng(3)
    months = [date(y, m, 1) for y in range(1900, 1960) for m in range(1, 13)]
    walk = np.exp(np.cumsum(rng.normal(0, 0.05, len(months))))
    df = pl.DataFrame({"date": months, "value": walk})
    c = countries.candidates(df, lambda a, b: float(np.log(b / a)))
    return c[kind], c


@pytest.mark.parametrize(
    ("measured", "clock"),
    [("dec", "year-end"), ("mean", "wait"), ("mar", "rejected"), ("feb", "late"),
     ("dec-1", "rejected"), ("dec+1", "rejected"), ("mean+1", "rejected")],
)  # fmt: skip
def test_the_rule_tells_the_clocks_apart(measured, clock):
    assert countries.verdict(*moves(measured))["clock"] == clock


def test_noise_and_short_samples_are_not_accepted():
    target, c = moves("dec")
    noise = np.random.default_rng(5).normal(size=len(target))
    assert countries.verdict(dict(zip(target, noise, strict=True)), c)["clock"] == "rejected"
    short = {y: v for y, v in target.items() if y < 1910}
    assert countries.verdict(short, c)["clock"] is None


def test_candidates_are_dated_by_the_label_they_would_have():
    df = pl.DataFrame({"date": [date(y, m, 1) for y in (1900, 1901, 1902) for m in range(1, 13)],
                       "value": [float(v) for v in range(1, 37)]})  # fmt: skip
    c = countries.candidates(df, lambda a, b: b - a)
    assert c["dec"] == {1901: 12, 1902: 12} == c["mean"]
    assert list(c["dec-1"]) == [1902, 1903] and list(c["dec+1"]) == [1900, 1901]
    assert list(c["jan"]) == [1900, 1901]  # January of 1901 and of 1902


def test_the_stocks_of_other_countries_leave_out_the_country_itself(source):
    _, refs = source
    base = countries.world(refs, "USA")
    refs["us_stocks"] = refs["us_stocks"].with_columns(value=pl.lit(1.0))
    assert countries.world(refs, "USA").equals(base)
    assert not countries.world(refs, "GBR").equals(base)


def test_months_are_read_from_every_format():
    f = countries._month
    assert f(["1924 01"], None) == f(["1924:01"], None) == f([date(1924, 1, 31)], None)
    assert f([1871.1], None) == date(1871, 10, 1) and f([1871.01], None) == date(1871, 1, 1)
    assert f(["", "Aug"], 1753) == date(1753, 8, 1)
    assert f(["Notes"], 1753) is None and f([1900.0], None) is None


def test_every_stretch_is_in_order_and_has_a_country_with_references():
    assert {len(v) for v in countries.STRETCHES.values()} == {16}
    for kind, by_country in countries.STRETCHES.items():
        assert set(countries.REFERENCES[kind]) <= set(by_country)
        for iso in by_country:
            years = [y for a, b, *_ in countries.stretches(kind, iso) for y in range(a, b + 1)]
            assert years == sorted(set(years)) and years[-1] <= 1989, (kind, iso)


def test_a_snapshot_is_never_overwritten(monkeypatch, tmp_path):
    monkeypatch.setattr(countries, "ROOT", tmp_path)
    (tmp_path / str(countries.datetime.now(countries.UTC).date())).mkdir()
    with pytest.raises(FileExistsError):
        countries.download()


def test_useful_years_need_eight_countries_in_both_halves():
    rows = [{"kind": k, "accepted": range(1900, 1910 if k == "bond" else 1950)}
            for k in ("stock", "bond") for _ in range(8)]  # fmt: skip
    assert countries.useful(rows)["both"] == {"n": 10, "first": 1900}
    assert countries.useful(rows[1:])["both"]["n"] == 0
    json.dumps(countries.useful(rows))
