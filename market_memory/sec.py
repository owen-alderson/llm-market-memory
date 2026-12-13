"""SEC EDGAR client: cached on disk, rate limited, and identified by the user's own contact."""

import gzip
import os
import ssl
import time
import urllib.error
import urllib.request
from pathlib import Path

import certifi

USER_AGENT_VAR = "MARKET_MEMORY_USER_AGENT"
MIN_INTERVAL = 0.11  # the SEC allows at most 10 requests a second


class SecError(Exception):
    pass


def user_agent() -> str:
    """The contact the SEC asks every automated client to send, read from the environment."""
    value = os.environ.get(USER_AGENT_VAR, "").strip()
    if "@" not in value:
        raise SecError(
            f"Set {USER_AGENT_VAR} to your name and email, which the SEC requires of "
            f'automated clients: export {USER_AGENT_VAR}="Your Name you@example.com"'
        )
    return value


def _urllib_fetch(url: str, headers: dict) -> bytes:
    request = urllib.request.Request(url, headers=headers)
    # certifi's CA bundle: python.org builds on macOS ship without system certificates.
    context = ssl.create_default_context(cafile=certifi.where())
    try:
        with urllib.request.urlopen(request, timeout=30, context=context) as response:
            body = response.read()
            if response.headers.get("Content-Encoding") == "gzip":
                body = gzip.decompress(body)
            return body
    except urllib.error.HTTPError as e:
        raise SecError(_http_message(e.code, url)) from e
    except urllib.error.URLError as e:
        raise SecError(f"Could not reach the SEC ({e.reason}).") from e


def _http_message(code: int, url: str) -> str:
    if code == 403:
        return f"The SEC refused the request (403). Check {USER_AGENT_VAR} has a name and email."
    if code == 404:
        return f"Not found on EDGAR: {url}"
    if code == 429:
        return "The SEC rate-limited this machine (429). Wait a few minutes and try again."
    return f"SEC returned HTTP {code} for {url}"


class Sec:
    """Fetches EDGAR URLs once and keeps them on disk.

    Filings never change once made, so a cached copy is reused for good. That also keeps a
    dataset build reproducible: a second run reads exactly what the first one fetched.
    `fetch(url, headers) -> bytes`, `clock` and `sleep` are injectable so tests never touch
    the network.
    """

    def __init__(
        self,
        cache_dir: Path,
        user_agent: str,
        fetch=_urllib_fetch,
        clock=time.monotonic,
        sleep=time.sleep,
    ):
        self.cache_dir, self.user_agent = Path(cache_dir), user_agent
        self._fetch, self._clock, self._sleep = fetch, clock, sleep
        self._last_request: float | None = None

    def get(self, url: str) -> bytes:
        path = self.cache_dir / url.split("://", 1)[1]
        if path.exists():
            return path.read_bytes()
        body = self._request(url)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
        return body

    def _request(self, url: str) -> bytes:
        if self._last_request is not None:
            wait = MIN_INTERVAL - (self._clock() - self._last_request)
            if wait > 0:
                self._sleep(wait)
        self._last_request = self._clock()
        return self._fetch(url, {"User-Agent": self.user_agent, "Accept-Encoding": "gzip"})
