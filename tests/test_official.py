import io
import zipfile
from datetime import date

import pytest

from src import countries, official, premia


def release(name: str, series: dict[str, str]) -> bytes:
    body = "".join(f'<kf:Series FREQ="9" SERIES_NAME="{n}" UNIT="X">{o}</kf:Series>'
                   for n, o in series.items())  # fmt: skip
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr(f"{name}_data.xml", body)
    return buffer.getvalue()


OBS = (
    '<frb:Obs OBS_STATUS="A" OBS_VALUE="1.5" TIME_PERIOD="2026-01-02" />\n'
    '<frb:Obs OBS_STATUS="ND" OBS_VALUE="-9999" TIME_PERIOD="2026-01-01" />'
)


def test_a_holiday_of_the_federal_reserve_is_null_and_similar_names_are_not_mixed():
    names = {theirs: OBS for r, theirs in official.RELEASES.values() if r == "H15"}
    other = OBS.replace("1.5", "9")
    df = official.parse("H15", release("H15", {"H0.RIFLGFCY10_N.B": other} | names))
    assert df.filter(series="DGS10").select("date", "value").rows() == [
        (date(2026, 1, 1), None),
        (date(2026, 1, 2), 1.5),
    ]
    with pytest.raises(ValueError):  # a series renamed at the source
        official.parse("H15", release("H15", {"RIFLGFCY10_N.B": OBS}))


HEAD = "REF_AREA,MEASURE,TIME_PERIOD,OBS_VALUE\n"


def test_months_of_the_oecd_and_of_japan_carry_their_first_day():
    df = official.parse("oecd", (HEAD + "DEU,IR3TIB,1998-11,3.6\nNOR,SHARE,1998-11,1\n").encode())
    assert df.rows() == [("IR3TIB01DEM156N", date(1998, 11, 1), 3.6)]
    boj = b"STATUS,200\nSERIES_CODE,NAME,SURVEY_DATES,VALUES\nMADR1M,a,195301,5.84\n"
    assert official.parse("boj", boj).rows() == [(official.JAPAN, date(1953, 1, 1), 5.84)]


def test_two_values_on_one_date_are_refused():
    with pytest.raises(ValueError, match="two values"):
        official.parse("oecd", (HEAD + "DEU,IRLT,1998-11,3\nDEU,IRLT,1998-11,4\n").encode())


def test_every_series_that_the_loaders_ask_for_has_a_source():
    asked = {*countries.OFFICIAL, *(f for f, _, _ in premia.CURRENCIES.values())}
    asked |= {f for names in premia.RATES.values() for f in names} | {"DTB3", "DGS10"}
    assert asked == set(official.NAMES)
