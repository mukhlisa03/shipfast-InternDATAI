import datetime as dt
import pathlib
import sys

import pytest
import requests

from shipfast.api import ApiClient, ApiError

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "mock_api"))
from server import make_server  # noqa: E402


class Resp:
    def __init__(self, status, body=None, headers=None):
        self.status_code, self._body, self.headers = status, body, headers or {}

    def json(self):
        return self._body


def fake_get(script, calls):
    items = iter(script)

    def get(url, headers=None, params=None, timeout=None):
        calls.append((url, params, headers, timeout))
        item = next(items)
        if isinstance(item, Exception):
            raise item
        return item
    return get


def client(monkeypatch, script, **kw):
    calls, sleeps = [], []
    monkeypatch.setattr(requests, "get", fake_get(script, calls))
    return ApiClient("http://x", "KEY", sleep=sleeps.append, **kw), calls, sleeps


def test_success_sends_key_and_timeout(monkeypatch):
    c, calls, sleeps = client(monkeypatch, [Resp(200, {"a": 1})], timeout=1.5)
    assert c.get_json("/p", {"q": 1}) == {"a": 1}
    assert calls[0] == ("http://x/p", {"q": 1}, {"X-API-Key": "KEY"}, 1.5) and sleeps == []


def test_retry_backoff_and_retry_after(monkeypatch):
    script = [Resp(503), Resp(429, headers={"Retry-After": "3"}), requests.Timeout(), Resp(500), Resp(200, {"ok": 1})]
    c, calls, sleeps = client(monkeypatch, script)
    assert c.get_json("/p") == {"ok": 1}
    assert sleeps == [0.5, 3.0, 2.0, 4.0] and len(calls) == 5


def test_gives_up_after_max_retries(monkeypatch):
    c, calls, sleeps = client(monkeypatch, [Resp(503)] * 5)
    with pytest.raises(ApiError) as e:
        c.get_json("/p")
    assert e.value.status == 503 and len(calls) == 5 and sleeps == [0.5, 1.0, 2.0, 4.0]


def test_timeout_gives_status_none(monkeypatch):
    c, calls, _ = client(monkeypatch, [requests.ConnectionError()] * 3, max_retries=2)
    with pytest.raises(ApiError) as e:
        c.get_json("/p")
    assert e.value.status is None and len(calls) == 3


@pytest.mark.parametrize("status", [401, 404, 400])
def test_no_retry_on_other_statuses(monkeypatch, status):
    c, calls, sleeps = client(monkeypatch, [Resp(status), Resp(200, {})])
    with pytest.raises(ApiError) as e:
        c.get_json("/p")
    assert e.value.status == status and len(calls) == 1 and sleeps == []


def test_rates_fallback_cache_and_usd(monkeypatch):
    d = dt.date(2026, 11, 8)                                    # a Sunday
    c, calls, _ = client(monkeypatch, [Resp(404), Resp(404), Resp(200, {"rates": {"UZS": 12000.0}})])
    assert c.get_rates(d) == {"UZS": 12000.0}
    assert [x[1]["date"] for x in calls] == ["2026-11-08", "2026-11-07", "2026-11-06"]
    assert c.get_rate(d, "uzs") == 12000.0 and len(calls) == 3  # cached
    assert c.get_rate(d, "USD") == 1.0 and len(calls) == 3      # USD: no request


def test_rates_give_up_after_7_days(monkeypatch):
    c, calls, _ = client(monkeypatch, [Resp(404)] * 10)
    with pytest.raises(ApiError):
        c.get_rates(dt.date(2026, 11, 8))
    assert len(calls) == 8


def test_customers_follow_pages(monkeypatch):
    script = [Resp(200, {"items": [1, 2], "page": 1, "next_page": 2}), Resp(200, {"items": [3], "page": 2, "next_page": None})]
    c, calls, _ = client(monkeypatch, script)
    assert c.get_all_customers() == [1, 2, 3] and [x[1] for x in calls] == [{"page": 1}, {"page": 2}]


def test_against_the_flaky_mock_server():
    srv = make_server(port=0)
    import threading
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        sleeps = []
        c = ApiClient(f"http://127.0.0.1:{srv.server_port}", "dev-key", timeout=1.0, sleep=sleeps.append)
        assert len(c.get_all_customers()) == 2500             # survives the 500 and the slow page
        assert c.get_rate(dt.date(2026, 11, 3), "UZS") > 10000
        assert c.get_rates(dt.date(2026, 11, 8)) == c.get_rates(dt.date(2026, 11, 7))   # Sunday -> Saturday
        with pytest.raises(ApiError) as e:
            ApiClient(f"http://127.0.0.1:{srv.server_port}", "wrong", sleep=sleeps.append).get_json("/rates")
        assert e.value.status == 401
    finally:
        srv.shutdown()
