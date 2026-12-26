from datetime import date

import numpy as np
import polars as pl

from src import spacs
from src.spacs import cash, half_spread, life, redeemable, same, signals, tokens


def fact(end, val, filed, accn):
    return {"end": end, "val": val, "filed": filed, "accn": accn}


def test_names_cut_and_abbreviated():
    def named(company, text):
        return same(tokens(company), text)

    assert named("Good Works II Acquisition Corp.", "GOOD WKS II ACQUISITION CORP C")
    assert named("H.I.G. Acquisition Corp.", "H. I. G. ACQUISITION CORP ORD ")
    assert named("Gores Holdings II, Inc.", "GORES HLDGS II INC CL A")
    assert not named("Horizon Acquisition Corp", "HORIZON ACQUISITION CORP II")
    assert not named("Horizon Acquisition Corp II", "HORIZON ACQUISITION CORP III")
    assert not named("Prospector Capital Corp.", "PROSPECT CAPITAL CORP COM")
    assert not named("one", "ONE STOP SYSTEMS INC")
    assert not named("Cheer Holding, Inc.", "CHEMOCENTRYX INC")


def test_cash_uses_the_first_filing_and_not_the_comparative():
    usd = "TemporaryEquityCarryingAmountAttributableToParent"
    number = "TemporaryEquitySharesOutstanding"
    facts = {
        usd: {"USD": [fact("2022-03-31", 1000.0, "2022-05-10", "b"),
                      fact("2021-12-31", 990.0, "2022-03-20", "a"),
                      fact("2021-12-31", 999.0, "2022-05-10", "b")]},
        number: {"shares": [fact("2022-03-31", 99.0, "2022-05-10", "b"),
                            fact("2021-12-31", 99.0, "2022-03-20", "a"),
                            fact("2021-12-31", 99.0, "2022-05-10", "b")]},
    }  # fmt: skip
    assert cash(facts, {}) == [("2022-03-20", 10.0, "a"), ("2022-05-10", 1000 / 99, "b")]


def test_trust_over_shares_only_once_every_share_is_redeemable():
    def one(end):
        facts = {
            "AssetsHeldInTrustNoncurrent": {"USD": [fact(end, 1010.0, "2022-01-05", "a")]},
            "TemporaryEquitySharesOutstanding": {"shares": [fact(end, 100.0, "2022-01-05", "a")]},
        }
        return [c for _, c, _ in cash(facts, {})]

    assert one("2021-12-31") == [10.1]
    assert one("2020-12-31") == []


def test_notes_give_the_first_column_and_no_par_value():
    text = (
        "|Balance Sheets (Parenthetical) - $ / shares|Jun. 30, 2021|Dec. 31, 2020|"
        "Common stock redemption per shares|$ 0.0001|$ 0.0001|"
        "Shares subject to possible redemption|28,598,208|31,000,000|"
        "Temporary equity redemption price per share|$ / shares|$ 10.05|$ 10.00|"
        "Common stock authorized|500,000,000|"
    )
    assert redeemable(text) == {spacs.SHARES[0]: 28598208.0, spacs.STATED: 10.05}


def test_life_ends_with_the_merger():
    trust = {"USD": [fact("2021-03-31", 2e8, "2021-05-01", "a")]}
    filings = [
        ("424B3", "2023-01-05", "", "x"),
        ("8-K", "2022-12-20", "2.01,5.06", "x"),
        ("8-K", "2021-06-01", "2.01", "x"),
        ("424B4", "2021-01-15", "", "x"),
    ]
    facts = {"AssetsHeldInTrustNoncurrent": trust, "Assets": trust}
    about = {"facts": facts, "filings": filings}
    assert life(about) == (date(2021, 1, 15), date(2022, 12, 20))


def rows(prices, cash=10.0):
    days = pl.date_range(date(2022, 1, 3), date(2022, 12, 30), "1d", eager=True)[: len(prices)]
    return pl.DataFrame({"cik": 1, "day": days, "price": prices, "cash": cash}).with_columns(
        start=pl.lit(date(2021, 1, 4)), end=pl.lit(date(2023, 6, 1))
    )


def test_signals_need_both_thresholds():
    got = signals(rows([9.97, 9.90, 9.70, 10.2]))
    # a year left: 1 % is not enough for 2 % a year, and 3 % is
    assert got["price"].to_list() == [9.70]


def test_signals_do_not_use_later_rows():
    full = rows([9.7, 9.9, 9.6, 10.0, 9.5])
    assert signals(full.head(3)).equals(signals(full).filter(pl.col("day") <= full["day"][2]))


def test_roll_recovers_a_known_half_spread():
    rng = np.random.default_rng(0)
    prices = 10 + 0.03 * rng.choice([-1, 1], 300)
    assert abs(half_spread(rows(prices))["roll"][0] - 0.03) < 0.004


def test_load_hides_the_sealed_years(tmp_path, monkeypatch):
    days = [date(2023, 12, 29), date(2024, 1, 2)]
    prices = pl.DataFrame({"day": days, "cusip": "c", "symbol": "ABCD", "text": "ALPHA BETA ACQ",
                           "price": [10.0, 10.1]})  # fmt: skip
    known = [{"filed": "2023-12-29", "cash": 10.3}]
    company = pl.DataFrame({"cik": [1], "names": [["Alpha Beta Acquisition Corp"]],
                            "start": [date(2023, 1, 1)], "end": [date(2025, 1, 1)],
                            "known": [known]})  # fmt: skip
    (tmp_path / "fails").mkdir()
    (tmp_path / "fails" / "202312b.zip").touch()
    monkeypatch.setattr(spacs, "ROOT", tmp_path)
    monkeypatch.setattr(spacs, "closes", lambda path: prices)
    monkeypatch.setattr(spacs, "companies", lambda: company)
    got = spacs.load()
    assert got["price"].to_list() == [10.0, None] and got["cash"].null_count() == 2
    # a balance filed on a day is known only from the next one
    assert got["backed"].to_list() == [False, True] and got["priced"].all()
