from datetime import date

import numpy as np
import polars as pl
import pytest

from src import mergers


def filing(body: str, subject: int = 1, filer: int | None = 2) -> str:
    head = f"\nSUBJECT COMPANY:\n CENTRAL INDEX KEY:\t\t{subject:010d}\n"
    head += f"\nFILED BY:\n CENTRAL INDEX KEY:\t\t{filer:010d}\n" if filer else ""
    return f"<SEC-HEADER>{head}</SEC-HEADER><p>Under the merger agreement, {body}</p>"


@pytest.mark.parametrize(
    "body, price, why",
    [
        ("holders will receive $12.50 per share in cash", 12.5, "read"),
        ("each share becomes the right to receive $1,040.00 in cash", 1040, "read"),
        ("a purchase price of $&nbsp;7.25 per share, net to the seller", 7.25, "read"),
        (
            "to acquire all shares, whose closing price was $9.10 per share",
            None,
            "no price in cash",
        ),
        ("an offer to acquire all for cash, up to 3,000 shares at $9.00 per share", None, "mixed"),
        ("holders will receive $40 million in cash", None, "no price in cash"),
        ("you will receive $14.44 in cash and 0.716 shares of Buyer", None, "mixed"),
        (
            "holders will receive $27.00 per share in cash plus a contingent value right",
            None,
            "mixed",
        ),
    ],
)
def test_the_price_of_an_offer(body, price, why):
    assert mergers.offer(filing(body), 1) == (price, why)


def test_whose_shares_they_are():
    body = "holders will receive $12.50 per share in cash"
    assert mergers.offer(filing(body), 2)[1] == "of another company"
    own = filing(body, 1, 1).replace("Under the merger agreement", "In our tender offer")
    assert mergers.offer(own, 1)[1] == "own shares"


D = date(2015, 3, 2)


def told(monkeypatch, *rows, text="the merger agreement was terminated"):
    listed = [(d, f, set(i.split(",")), "n") for d, f, i in rows]
    monkeypatch.setattr(mergers, "filings", lambda cik: listed)
    monkeypatch.setattr(mergers, "document", lambda path: text)
    return mergers.ending(1, D, 10.0)


def test_endings_come_from_documents(monkeypatch):
    closing = [(date(2015, 6, 1), "8-K", "2.01,3.01,5.01"), (date(2015, 6, 1), "25-NSE", "")]
    text = "converted into the right to receive $11.00 in cash"
    assert told(monkeypatch, *closing, text=text) == ("bought", date(2015, 6, 1), 11.0)
    ended = (date(2015, 5, 1), "8-K", "1.02")
    assert told(monkeypatch, ended, *closing)[:2] == ("broken", date(2015, 5, 1))
    better = (date(2015, 5, 2), "8-K", "1.01")
    assert told(monkeypatch, ended, better, *closing)[0] == "bought"
    assert told(monkeypatch, ended, text="the lease was terminated")[0] == "unknown"
    assert told(monkeypatch, (date(2016, 3, 9), "10-K", ""))[:2] == ("lapsed", date(2016, 3, 9))
    # an ending after the cut is not known
    assert mergers.ending(1, date(2020, 12, 1), 10.0)[0] == "open"


def test_entry_waits_a_session_and_a_break_exits_later(monkeypatch):
    days = pl.date_range(date(2015, 3, 2), date(2015, 3, 31), eager=True)
    days = days.filter(days.dt.weekday() < 6)
    monkeypatch.setattr(mergers, "sessions", lambda: days.to_list())
    price = 9.5 + np.arange(len(days)) / 100
    px = pl.DataFrame({"session": days, "price": price, "adjusted": price})
    row = mergers.traded(px, D, 10.0, "broken", date(2015, 3, 10), None, 10.0)
    assert (row["entry"], row["exit"]) == (date(2015, 3, 3), date(2015, 3, 11))
    assert row["out"] == pytest.approx(9.57)
    row = mergers.traded(px, D, 10.0, "bought", date(2015, 3, 10), None, 11.0)
    assert row["out"] == 11.0
    row = mergers.traded(px, D, 10.0, "unknown", None, None, 10.0)
    assert row["out"] == pytest.approx(price[-1] * 0.75)
    assert mergers.traded(px, D, 20.0, "bought", None, None, 20.0)["status"] == "far"
    late = px.filter(pl.col("session") > date(2015, 3, 9))
    assert mergers.traded(late, D, 10.0, "bought", None, None, 10.0)["status"] == "no price"


def test_nothing_is_kept_from_the_cut_on(monkeypatch, tmp_path):
    monkeypatch.setattr(mergers, "ROOT", tmp_path)
    about = {"sic": "1", "name": "x", "filings": {"files": [], "recent": {
        "filingDate": ["2020-12-31", "2021-01-01"], "form": ["8-K", "8-K"], "items": ["", ""],
        "accessionNumber": ["a", "b"]}}}  # fmt: skip
    monkeypatch.setattr(mergers, "get", lambda url: mergers.json.dumps(about).encode())
    mergers.history(5)
    mergers.filings.cache_clear()
    assert [d for d, *_ in mergers.filings(5)] == [date(2020, 12, 31)]
    mergers.filings.cache_clear()
    assert mergers.END == date(2021, 1, 1)
    row = {"status": "used", "how": "bought", "entry": date(2020, 12, 1), "exit": mergers.END}
    pl.DataFrame([row]).write_parquet(tmp_path / "events.parquet")
    with pytest.raises(AssertionError):
        mergers.load()


def test_the_market_part_and_the_bill_are_taken_away(monkeypatch):
    days = [date(2015, 3, d) for d in (2, 3, 4)]
    m = pl.DataFrame({"date": days, "mkt_rf": [0.5, 0.02, 0.02], "rf": [0.1, 0.001, 0.001]})
    monkeypatch.setattr(mergers, "market", lambda: m)
    used = pl.DataFrame({"entry": [days[0]], "exit": [days[2]], "paid_in": [10.0], "out": [11.0]})
    assert mergers.gains(used)[0] == pytest.approx(0.1 - 0.002 - 0.145 * 0.04)
