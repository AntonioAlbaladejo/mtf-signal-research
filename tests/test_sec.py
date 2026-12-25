import io
import urllib.error
import urllib.request

import pytest

from src import sec

URL = "https://www.sec.gov/files/x.zip"
SOMEONE = "someone@example.org"


@pytest.fixture
def contact(tmp_path, monkeypatch):
    file = tmp_path / "sec-contact"
    file.write_text(SOMEONE + "\n")
    monkeypatch.setattr(sec, "CONTACT", file)
    monkeypatch.setattr(sec, "GAP", 0.0)
    monkeypatch.setattr(sec.time, "sleep", lambda s: None)
    return file


def answers(monkeypatch, *replies):
    """Serve the replies in order and return the requests made."""
    asked, left = [], list(replies)

    def open_(request, timeout):
        asked.append(request)
        reply = left.pop(0)
        if isinstance(reply, int):
            raise urllib.error.HTTPError(request.full_url, reply, "", {}, None)
        return io.BytesIO(reply)

    monkeypatch.setattr(sec.OPENER, "open", open_)
    return asked


def test_the_contact_goes_in_the_user_agent(contact, monkeypatch):
    asked = answers(monkeypatch, b"data")
    assert sec.get(URL) == b"data"
    assert asked[0].get_header("User-agent").endswith(SOMEONE)


@pytest.mark.parametrize("text", ["", "nobody", "a@b", "two@example.org words", "a@b.org\nX: y"])
def test_without_a_valid_contact_nothing_is_asked(contact, monkeypatch, text):
    contact.write_text(text)
    asked = answers(monkeypatch)
    with pytest.raises(sec.Refused) as e:
        sec.get(URL)
    assert not asked and (not text or text not in str(e.value))


@pytest.mark.parametrize(
    "url",
    [
        "http://www.sec.gov/x",
        "https://sec.gov.example.org/x",
        "https://notsec.gov/x",
        "https://example.org/sec.gov",
    ],
)
def test_the_contact_is_not_sent_elsewhere(contact, monkeypatch, url):
    asked = answers(monkeypatch)
    with pytest.raises(ValueError):
        sec.get(url)
    request = urllib.request.Request(URL)
    with pytest.raises(sec.Refused):
        sec.SameSite().redirect_request(request, None, 302, "", {}, url)
    assert not asked


@pytest.mark.parametrize("code", [403, 429])
def test_a_refusal_is_not_repeated_and_does_not_show_the_contact(contact, monkeypatch, code):
    asked = answers(monkeypatch, code, b"data")
    with pytest.raises(sec.Refused) as e:
        sec.get(URL)
    assert len(asked) == 1 and SOMEONE not in str(e.value)


def test_a_server_error_is_tried_again(contact, monkeypatch):
    asked = answers(monkeypatch, 503, b"data")
    assert sec.get(URL) == b"data" and len(asked) == 2
