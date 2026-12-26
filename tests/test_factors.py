import hashlib
import io
import zipfile
from datetime import date

import numpy as np
import polars as pl
import pytest

from src import factors, indices

MONTHS = [date(y, m, 1) for y in range(1963, 2026) for m in range(1, 13)][6:]


def zipped(text: str) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("x.csv", text)
    return out.getvalue()


def table(values: np.ndarray, columns, title: str = "") -> str:
    rows = [f"{d:%Y%m}," + ",".join(f"{v:.4f}" for v in r)
            for d, r in zip(MONTHS, values, strict=True)]  # fmt: skip
    return f"notes\n\n{title}\n," + ",".join(map(str, columns)) + "\n" + "\n".join(rows) + "\n\n"


@pytest.fixture
def library(tmp_path, monkeypatch):
    """A made-up library: 23 files of random percentages, frozen as the real one is."""
    rng, raws = np.random.default_rng(0), {}
    title = "Average Value Weighted Returns -- Monthly"
    for f in factors.FILES:
        if f in factors.MARKETS.values():
            names = ("Mkt-RF", "SMB", "HML", "RF")
            raws[f] = zipped(table(rng.normal(1, 4, (len(MONTHS), 4)), names))
        else:
            n = 35 if "_NI_" in f else 25
            text = table(rng.normal(1, 4, (len(MONTHS), n)), [f"p{i}" for i in range(n)], title)
            raws[f] = zipped(text + table(np.full((len(MONTHS), n), 9.0), range(n), "Other"))
    monkeypatch.setattr(factors, "ROOT", tmp_path)
    out = indices.store(tmp_path / "day", dict.fromkeys(raws, "url"), raws, factors.parse)
    digest = hashlib.sha256((out / "manifest.json").read_bytes()).hexdigest()
    monkeypatch.setattr(factors, "FROZEN", ("day", digest))
    return raws


def test_a_table_is_read_alone_and_its_missing_codes_are_nulls():
    values = np.arange(len(MONTHS) * 25, dtype=float).reshape(-1, 25) / 100
    values[1, 3], values[2, 4] = -99.99, -999
    title = "Average Value Weighted Returns -- Monthly"
    raw = zipped(table(values, range(25), title) + table(values, range(25), "Equal"))
    d = factors.parse("25_Portfolios_5x5", raw)
    assert d.height == len(MONTHS) and d.columns[1:7] == ["1_1", "1_2", "1_3", "1_4", "1_5", "2_1"]
    assert d["1_2"][0] == pytest.approx(0.0001)
    assert d["1_4"][1] is None and d["1_5"][2] is None
    assert sum(d.null_count().row(0)) == 2


def test_a_gain_is_the_good_group_less_its_size_and_less_the_market():
    sizes = {f"{s}_{k}": [s * 0.1 + k * 0.01] for s in range(1, 6) for k in range(1, 6)}
    portfolios = pl.DataFrame({"date": [date(2000, 1, 1)]} | sizes)
    market = pl.DataFrame({"date": [date(2000, 1, 1)], "market": [0.3]})
    high = factors.difference(portfolios, market, -1).row(0)[1:]
    low = factors.difference(portfolios, market, 0).row(0)[1:]
    assert high == pytest.approx((0.02, 0.4 + 0.05 - 0.3))
    assert low == pytest.approx((-0.02, 0.4 + 0.01 - 0.3))
    gap = portfolios.with_columns(pl.lit(None, pl.Float64).alias("4_3"))
    assert factors.difference(gap, market, -1)["groups"][0] is None


def test_the_sealed_parts_are_refused(library):
    d = factors.load()
    assert d["date"].max() == date(2023, 12, 1) and set(d["signal"]) == set(factors.SIGNALS)
    for region in factors.REGIONS:
        with pytest.raises(PermissionError):
            factors.load(region)
    with pytest.raises(PermissionError):
        factors.load(end=date(2024, 2, 1))


def test_the_noise_tells_nothing_about_a_mean(library):
    for region in ("us", *factors.REGIONS):
        d = factors.noise(region)
        assert d["date"].max() < factors.SEALED
        means = d.group_by("signal").agg(pl.col("groups", "market").mean())
        assert np.abs(means.select("groups", "market").to_numpy()).max() < 1e-12
    first = factors.noise().group_by("signal").agg(pl.col("date").min()).rows()
    assert dict(first) == {s: date(x.counts_from, 1, 1) for s, x in factors.SIGNALS.items()}


def test_no_study_nor_weight_reaches_the_months_that_count(library, monkeypatch):
    for x in factors.SIGNALS.values():
        assert x.sample[1] <= date(x.counts_from, 1, 1)
    before = factors.published(), factors.weights()
    real = factors._differences()
    counts = {s: date(x.counts_from, 1, 1) for s, x in factors.SIGNALS.items()}
    later = pl.col("date") >= pl.col("signal").replace_strict(counts, return_dtype=pl.Date)
    changed = real.with_columns(
        pl.when(later).then(9.0).otherwise(pl.col("groups")).alias("groups")
    )
    monkeypatch.setattr(factors, "_differences", lambda region="us", sizes=None: changed)
    assert (factors.published(), factors.weights()) == before


def test_the_weights_abroad_do_not_see_the_future():
    dates = MONTHS[6:126]
    x = np.random.default_rng(1).normal(0, [1, 2, 4], (len(dates), 3))
    w = factors.trailing(x, dates)
    assert (w[:36] == 1).all() and w[36, 0] > w[36, 2]
    for k in (36, 40, 59, 60, 90):
        other = x.copy()
        other[k:] = 50 * np.random.default_rng(k).normal(size=other[k:].shape)
        assert np.array_equal(factors.trailing(other, dates)[: k + 1], w[: k + 1])


def test_the_book_shares_its_money_among_the_signals_that_count():
    x = np.array([[1.0, np.nan], [1.0, 4.0]])
    assert factors.combine(x, np.array([2.0, 1.0])) == pytest.approx([1.0, 2.0])
    q = np.array([1, 1, 2, 3])
    sign = factors.flipped(q, np.random.default_rng(0))
    assert sign.shape == (4, 1) and sign[0] == sign[1] and set(np.abs(sign[:, 0])) == {1}


def test_a_fund_costs_its_trading_and_its_fee():
    c = factors.costs()
    assert c["momentum"] == pytest.approx(0.345 * 26e-4 + 0.0013 / 12)
    assert factors.costs(2 * factors.ROUND_TRIP)["value"] > c["value"] > factors.FEE


def test_the_criteria_tell_a_gain_from_nothing():
    dates = [d for d in MONTHS if date(1991, 1, 1) <= d < factors.SEALED]
    noise = np.random.default_rng(3).normal(0, 0.005, (len(dates), 12))
    w, cost = np.ones_like(noise), np.full(12, 0.0005)
    assert all(factors.criteria(noise + 0.003, noise + 0.003, w, cost, dates).values())
    nothing = factors.criteria(noise, noise, w, cost, dates)
    assert not nothing["deflated"] and not nothing["over_market"]
    # a gain that ends before the signals were published is not one that can be earned
    old = np.array([[0.004 if d.year < 1993 or (d.year < 2014 and k % 4 > 1) else -0.001
                     for k in range(12)] for d in dates])  # fmt: skip
    assert not factors.criteria(noise / 9 + old, noise + 0.003, w, cost, dates)["after_publication"]

    seven, w7 = noise[36:, :7].copy(), np.ones(7)
    seven[:180, 4:] = np.nan
    found = factors.answers(seven + 0.003, seven + 0.003, w7, cost[:7], dates[36:])
    assert all(found.values())
    none = factors.answers(seven, seven, w7, cost[:7], dates[36:])
    assert not none["found"] and not none["pays"]


def test_the_matrices_keep_the_order_of_the_signals(library):
    dates, x, m = factors.us()
    assert x.shape == m.shape == (360, 7) and dates[0] == factors.BOOK
    live = [(dates[i].year) for i in np.isnan(x).sum(axis=0)]
    assert live == [max(1994, s.counts_from) for s in factors.SIGNALS.values()]
    dates, x, _ = factors.abroad()
    assert x.shape == (396, 12)
    second = factors.noise("Japan").filter(pl.col("signal") == "momentum")["groups"].to_numpy()
    assert np.array_equal(x[:, 5], second)
