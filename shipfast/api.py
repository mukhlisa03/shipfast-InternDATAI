"""T7: client for the ShipFast partner API (mock_api/server.py)."""
from __future__ import annotations

import datetime as dt
import time

import requests

RETRY_STATUSES = {429, 500, 502, 503, 504}


class ApiError(Exception):
    """Raised for API failures. `status` is the HTTP status code, or None for a timeout/connection error."""

    def __init__(self, status, message=""):
        super().__init__(f"API error {status}: {message}")
        self.status = status


class ApiClient:
    def __init__(self, base_url, api_key, timeout=2.0, max_retries=4, backoff=0.5, sleep=time.sleep):
        """Keep every argument. Always wait with self.sleep (never time.sleep directly): tests replace it."""
        self.base_url = base_url
        self.api_key = api_key
        self.timeout = timeout
        self.max_retries = max_retries
        self.backoff = backoff
        self.sleep = sleep
        self._rates_cache: dict[dt.date, dict] = {}
        self._no_rates: set[dt.date] = set()

    def _wait_time(self, attempt: int, response) -> float:
        """Seconds to wait before retry number `attempt` (0, 1, 2, ...)."""
        if response is not None:
            header = response.headers.get("Retry-After")
            if header is not None:
                try:
                    seconds = float(str(header).strip())
                    if seconds >= 0:
                        return seconds
                except ValueError:
                    pass
        return self.backoff * 2 ** attempt

    def get_json(self, path, params=None):
        """GET base_url + path with retries. Returns the parsed JSON body."""
        url = self.base_url + path
        headers = {"X-API-Key": self.api_key}
        status = None
        for attempt in range(self.max_retries + 1):
            response = None
            status = None
            try:
                response = requests.get(url, headers=headers, params=params, timeout=self.timeout)
                status = response.status_code
            except (requests.exceptions.Timeout, requests.exceptions.ConnectionError,
                    requests.exceptions.ChunkedEncodingError):
                pass                                            # status stays None -> retry
            else:
                if status == 200:
                    try:
                        return response.json()
                    except ValueError:
                        raise ApiError(status, "invalid JSON") from None
                if status not in RETRY_STATUSES:
                    raise ApiError(status, "request failed")    # 401, 404, ...: no retry
            if attempt < self.max_retries:
                self.sleep(self._wait_time(attempt, response))
        raise ApiError(status, f"gave up after {self.max_retries + 1} requests")

    def get_rates(self, day: dt.date) -> dict:
        """Rates for `day` (or the closest earlier day that has rates, at most 7 days back). Cached."""
        if isinstance(day, dt.datetime):
            day = day.date()
        if day in self._rates_cache:
            return self._rates_cache[day]
        for back in range(8):                                   # the day itself + 7 days back
            d = day - dt.timedelta(days=back)
            if d in self._rates_cache:
                rates = self._rates_cache[d]
            elif d in self._no_rates:
                continue
            else:
                try:
                    rates = self.get_json("/rates", params={"date": d.isoformat()})["rates"]
                except ApiError as exc:
                    if exc.status == 404:
                        self._no_rates.add(d)
                        continue
                    raise
                self._rates_cache[d] = rates
            self._rates_cache[day] = rates
            return rates
        raise ApiError(404, f"no rates for {day} or the 7 days before")

    def get_rate(self, day: dt.date, currency: str) -> float:
        """Units of `currency` per 1 USD on `day`. USD is always 1.0 (no request)."""
        code = str(currency).strip().upper()
        if code == "USD":
            return 1.0
        return float(self.get_rates(day)[code])

    def get_all_customers(self) -> list:
        """Every customer, following next_page until it is null."""
        customers: list = []
        page = 1
        visited = set()
        while page is not None and page not in visited:
            visited.add(page)
            body = self.get_json("/customers", params={"page": page})
            customers.extend(body.get("items", []))
            page = body.get("next_page")
        return customers
