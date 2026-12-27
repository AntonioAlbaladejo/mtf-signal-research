"""Downloads from the SEC, which asks programs to declare a contact.

    uv run python -m src.sec check    # is the contact accepted? One request, prints the columns

The contact is the only line of ~/.config/sec-contact, outside the repository. It travels in the
User-Agent of requests to sec.gov and nowhere else: it is never printed, logged or stored.
"""

import io
import re
import sys
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

CONTACT = Path.home() / ".config" / "sec-contact"
GAP = 0.2  # seconds between requests: half of the ten a second that the SEC allows
FAILS = "https://www.sec.gov/files/data/fails-deliver-data/cnsfails{0}.zip"  # 202203a, 202203b...

LOCK, LAST = threading.Lock(), [0.0]


class Refused(Exception):
    """The SEC does not serve this client. Asking again only makes the block longer."""


def agent() -> str:
    text = CONTACT.read_text().strip() if CONTACT.exists() else ""
    if not re.fullmatch(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", text, re.ASCII):
        raise Refused(f"no valid contact in {CONTACT.name}")
    return f"Independent research {text}"


def official(url: str) -> bool:
    parts = urlsplit(url)
    host = parts.hostname or ""
    return parts.scheme == "https" and (host == "sec.gov" or host.endswith(".sec.gov"))


class SameSite(urllib.request.HTTPRedirectHandler):
    """A redirect repeats the headers, and the contact is only for the SEC."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not official(newurl):
            raise Refused("redirected outside sec.gov")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


OPENER = urllib.request.build_opener(SameSite)


def get(url: str, attempts: int = 4, limit: int | None = None) -> bytes:
    """The file, or only its first `limit` bytes."""
    if not official(url):
        raise ValueError(f"not an address of the SEC: {url}")
    request = urllib.request.Request(url, headers={"User-Agent": agent()})
    for i in range(attempts):
        with LOCK:  # one queue for every thread
            time.sleep(max(0.0, LAST[0] + GAP - time.monotonic()))
            LAST[0] = time.monotonic()
        try:
            with OPENER.open(request, timeout=60) as r:
                return r.read(limit)
        except urllib.error.HTTPError as e:
            if e.code in (403, 429):
                raise Refused(f"HTTP {e.code} from {urlsplit(url).hostname}") from None
            if e.code == 404 or i == attempts - 1:
                raise
        except OSError:
            if i == attempts - 1:
                raise
        time.sleep(2**i)
    raise AssertionError("unreachable")


def check() -> list[str]:
    """The columns of one file of fails to deliver, to see that the contact is accepted."""
    with zipfile.ZipFile(io.BytesIO(get(FAILS.format("202203a")))) as z:
        with z.open(z.namelist()[0]) as f:
            return f.readline().decode("latin-1").strip().split("|")


def main() -> None:
    if sys.argv[1:] != ["check"]:
        sys.exit(__doc__)
    try:
        print("accepted; columns:", ", ".join(check()))
    except Refused as e:
        sys.exit(f"refused: {e}")


if __name__ == "__main__":
    main()
