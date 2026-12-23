import hashlib
import io
import zipfile
from datetime import date, timedelta

import polars as pl
import pytest

from src import indices, registry

HEADER = "Created from a database.\n\nMissing data are -99.99.\n\n,Mkt-RF,SMB,HML,RF\n"
FOOTER = "\nCopyright 2026\n"


def library(rows: str, footer: str = FOOTER) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr("f.csv", HEADER + rows + footer)
    return buffer.getvalue()


ROWS = "20260331,   1.00,  9.00,  9.00,  0.01\n20260401 ,  -2.00,  9.00,  9.00,  0.01\n"


@pytest.fixture
def snapshot(tmp_path, monkeypatch):
    """A frozen snapshot with one session on each side of the end of the research period."""
    monkeypatch.setattr(indices, "ROOT", tmp_path / "indices")
    monkeypatch.setattr(registry, "TRIALS", tmp_path / "trials.jsonl")
    fred = b"observation_date,X\n2026-03-31,5\n2026-04-01,\n"
    monkeypatch.setattr(indices, "get", lambda url: fred if "fred" in url else library(ROWS))
    out = indices.download("2026-12-23")
    digest = hashlib.sha256((out / "manifest.json").read_bytes()).hexdigest()
    monkeypatch.setattr(indices, "FROZEN", (out.name, digest))
    return out


def test_library_files_are_read_as_fractions_without_the_other_factors():
    df = indices.parse_library(library(ROWS + "20260402, -99.99, 0, 0, 0.01\n"))
    assert df.columns == ["date", "mkt_rf", "rf"]
    assert df["mkt_rf"].to_list() == [0.01, -0.02, None]
    assert df["date"][1] == date(2026, 4, 1)


def test_a_file_with_anything_but_daily_rows_is_refused():
    with pytest.raises(ValueError, match="not daily rows"):
        indices.parse_library(library(ROWS + "Annual\n2026, 1, 1, 1, 1\n"))


def test_fred_holidays_are_null():
    df = indices.parse_fred(b"observation_date,X\n2026-03-31,5\n2026-04-01,\n2026-04-02,.\n")
    assert df["value"].to_list() == [5.0, None, None]


def test_a_snapshot_is_never_overwritten(snapshot):
    before = (snapshot / "manifest.json").read_bytes()
    with pytest.raises(FileExistsError):
        indices.download(snapshot.name)
    assert (snapshot / "manifest.json").read_bytes() == before


def test_a_bad_source_leaves_no_snapshot(snapshot, monkeypatch):
    monkeypatch.setattr(indices, "get", lambda url: b"<html>\nunavailable\n</html>")
    with pytest.raises(pl.exceptions.PolarsError):
        indices.download("2026-12-24")
    assert [p.name for p in snapshot.parent.iterdir()] == [snapshot.name]


def test_changed_files_are_not_read(snapshot, monkeypatch):
    (snapshot / indices.US).chmod(0o644)
    (snapshot / indices.US).write_bytes(library(ROWS.replace("1.00", "3.00")))
    with pytest.raises(ValueError, match="changed after"):
        indices.research()
    monkeypatch.setattr(indices, "FROZEN", (snapshot.name, "0" * 64))
    with pytest.raises(ValueError, match="not the frozen"):
        indices.research()


def test_research_ends_where_the_sealed_dates_begin(snapshot):
    assert indices.research()["date"].to_list() == [date(2026, 3, 31)]
    assert registry.records() == []


def test_regions_open_once_per_family_and_apart_from_crypto(snapshot):
    registry.unseal("H13", "crypto access")
    assert set(indices.holdout("H13")) == set(indices.REGIONS)
    with pytest.raises(PermissionError):
        indices.holdout("H13.b")
    with pytest.raises(PermissionError):
        registry.unseal("H13", "crypto again")
    assert [r["config"]["sample"] for r in registry.records()] == ["crypto", "indices"]


def test_a_holdout_that_cannot_be_read_is_not_spent(snapshot):
    (snapshot / indices.REGIONS["japan"]).unlink()
    with pytest.raises(FileNotFoundError):
        indices.holdout("H13")
    assert registry.records() == []


def sessions(n: int = 60) -> pl.DataFrame:
    """Alternating returns of 0.5 % over consecutive days from Monday 2 January 2023."""
    days = [date(2023, 1, 2) + timedelta(days=i) for i in range(n)]
    returns = [0.005 * (-1) ** i for i in range(n)]
    return pl.DataFrame({"date": days, "mkt_rf": returns, "rf": [0.0001] * n})


def test_structure_finds_planted_faults():
    clean = indices.structure(sessions())
    assert (clean["duplicates"], clean["missing"], clean["jumps"]) == (0, 0, [])
    assert clean["closures_over_4_days"] == [] and clean["in_order"]
    df = sessions().with_row_index("i")
    # a misprint on day 20, undone on day 21; a real jump on day 40; a missing week; a repeated row
    df = df.with_columns(
        mkt_rf=pl.when(pl.col("i").is_in([20, 40]))
        .then(0.2)
        .when(pl.col("i") == 21)
        .then(-0.19)
        .when(pl.col("i") == 5)
        .then(None)
        .otherwise("mkt_rf")
    ).filter(~pl.col("i").is_between(50, 56))
    found = indices.structure(pl.concat([df, df.tail(1)]).drop("i"))
    assert found["duplicates"] == 1 and found["missing"] == 1
    assert found["closures_over_4_days"] == ["7 days to 2023-02-28"]
    assert found["jumps"] == ["2023-01-22", "2023-01-23", "2023-02-11"]
    assert found["jumps_undone_next_day"] == ["2023-01-22"]


def test_dividends_show_as_the_excess_over_the_price_index():
    us = sessions(300)
    # the price index misses 0.01 % a day, and one of its sessions
    price = us.select("date", value=100 * (pl.col("mkt_rf") + pl.col("rf") - 0.0001 + 1).cum_prod())
    r = indices.against_sp500(us, price)
    assert r["excess_a_year"] == pytest.approx(0.0001 * 365.25, rel=0.01)
    assert r["sessions_only_library"] == r["sessions_only_sp500"] == []
    r = indices.against_sp500(us, price.filter(pl.col("date") != date(2023, 5, 1)))
    assert r["sessions_only_library"] == [date(2023, 5, 1)]


def test_the_two_bills_agree_when_they_are_the_same_rate():
    us = sessions(364)
    # simple yield of 3.65 % as a discount on 91 days
    y = 0.0365
    discount = 100 * 360 * y / (365 + 91 * y)
    r = indices.against_dtb3(us, us.select("date", value=pl.lit(discount)))
    assert r["months"] == 12
    assert abs(r["median_gap"]) < 0.002


def test_revisions_count_what_a_later_copy_changes():
    old, new = sessions(10), sessions(12).with_row_index("i")
    new = new.filter(pl.col("i") != 3).with_columns(
        mkt_rf=pl.when(pl.col("i") == 4).then(0.006).otherwise("mkt_rf")
    )
    r = indices.revisions(old, new.drop("i"))
    assert (r["dropped"], r["inserted"], r["added"], r["changed"]) == (1, 0, 2, 1)
    assert r["largest_change"] == pytest.approx(0.001)
    assert r["last_changed"] == date(2023, 1, 6)
