import pytest

from market_memory import sec
from market_memory.sec import Sec, SecError


class FakeFetch:
    def __init__(self, pages: dict[str, bytes]):
        self.pages, self.calls = pages, []

    def __call__(self, url, headers):
        self.calls.append((url, headers))
        if url not in self.pages:
            raise SecError(f"Not found on EDGAR: {url}")
        return self.pages[url]


class FakeClock:
    def __init__(self):
        self.now, self.slept = 0.0, []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds


def make_client(tmp_path, pages):
    fetch, clock = FakeFetch(pages), FakeClock()
    client = Sec(
        tmp_path, "Test Person test@example.com", fetch=fetch, clock=clock, sleep=clock.sleep
    )
    return client, fetch, clock


def test_user_agent_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv(sec.USER_AGENT_VAR, " Test Person test@example.com ")
    assert sec.user_agent() == "Test Person test@example.com"


@pytest.mark.parametrize("value", [None, "", "no email here"])
def test_user_agent_without_an_email_is_refused(monkeypatch, value):
    if value is None:
        monkeypatch.delenv(sec.USER_AGENT_VAR, raising=False)
    else:
        monkeypatch.setenv(sec.USER_AGENT_VAR, value)
    with pytest.raises(SecError, match=sec.USER_AGENT_VAR):
        sec.user_agent()


def test_requests_carry_the_user_agent(tmp_path):
    client, fetch, _ = make_client(tmp_path, {"https://www.sec.gov/a": b"x"})
    client.get("https://www.sec.gov/a")
    assert fetch.calls[0][1]["User-Agent"] == "Test Person test@example.com"


def test_a_cached_page_is_not_fetched_again(tmp_path):
    client, fetch, _ = make_client(tmp_path, {"https://www.sec.gov/Archives/a.htm": b"body"})
    assert client.get("https://www.sec.gov/Archives/a.htm") == b"body"
    assert client.get("https://www.sec.gov/Archives/a.htm") == b"body"
    assert len(fetch.calls) == 1
    assert (tmp_path / "www.sec.gov/Archives/a.htm").read_bytes() == b"body"


def test_a_new_client_reads_the_cache_from_disk(tmp_path):
    make_client(tmp_path, {"https://www.sec.gov/a": b"body"})[0].get("https://www.sec.gov/a")
    client, fetch, _ = make_client(tmp_path, {})
    assert client.get("https://www.sec.gov/a") == b"body"
    assert fetch.calls == []


def test_requests_are_spaced_to_stay_under_ten_a_second(tmp_path):
    pages = {f"https://www.sec.gov/{i}": b"x" for i in range(3)}
    client, _, clock = make_client(tmp_path, pages)
    for url in pages:
        client.get(url)
    assert clock.slept == [pytest.approx(sec.MIN_INTERVAL)] * 2


def test_a_failed_request_is_not_cached(tmp_path):
    client, _, _ = make_client(tmp_path, {})
    with pytest.raises(SecError):
        client.get("https://www.sec.gov/missing")
    assert not (tmp_path / "www.sec.gov/missing").exists()
