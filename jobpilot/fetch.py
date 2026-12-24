"""HTTP for every source: robots.txt, one paced queue per host, retries with backoff."""

import logging
import random
import threading
import time
from typing import Any

import httpx
from protego import Protego

from . import JobPilotError

USER_AGENT = "jobpilot/0.1 (personal job search tool)"
RETRY_STATUS = {429, 500, 502, 503, 504}
MAX_WAIT = 60.0

log = logging.getLogger(__name__)


class FetchError(JobPilotError):
    def __init__(self, url: str, reason: str, status: int | None = None):
        super().__init__(f"{reason} ({url})")
        self.status = status


class _Host:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.rules: Protego | None = None
        self.gap = 0.0
        self.next_slot = 0.0


class Fetcher:
    """Thread-safe. Use one per run so pacing and robots.txt are shared."""

    def __init__(self, min_gap: float = 0.3, attempts: int = 3):
        self._client = httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=30, follow_redirects=True)
        self._min_gap = min_gap
        self._attempts = attempts
        self._hosts: dict[str, _Host] = {}

    def __enter__(self) -> "Fetcher":
        return self

    def __exit__(self, *_: object) -> None:
        self._client.close()

    def get_json(self, url: str, params: dict | None = None) -> Any:
        response = self.get(url, params)
        try:
            return response.json()
        except ValueError as e:
            raise FetchError(str(response.url), "the reply was not JSON") from e

    def get(self, url: str, params: dict | None = None) -> httpx.Response:
        try:
            request = self._client.build_request("GET", url, params=params)
        except httpx.InvalidURL as e:
            raise FetchError(url, f"not a valid link: {e}") from e
        if request.url.scheme not in ("http", "https") or not request.url.host:
            raise FetchError(url, "not a valid link: it must start with https://")
        origin = f"{request.url.scheme}://{request.url.netloc.decode('ascii')}"
        host = self._hosts.setdefault(origin, _Host())
        with host.lock:  # only the first caller per host loads robots.txt; the rest wait for it
            if host.rules is None:
                host.rules = self._load_robots(origin, host)
                host.gap = max(self._min_gap, host.rules.crawl_delay(USER_AGENT) or 0)
        if not host.rules.can_fetch(str(request.url), USER_AGENT):
            raise FetchError(url, "robots.txt does not allow this page")
        return self._send(request, host)

    def _load_robots(self, origin: str, host: _Host) -> Protego:
        """RFC 9309: a 4xx means "no rules", a server error means "stay away".

        Python's urllib.robotparser gets two of our hosts wrong: it reads Ashby's 401 as
        "everything blocked" and ignores the more specific Allow lines Netflix uses.
        """
        try:
            text = self._send(self._client.build_request("GET", f"{origin}/robots.txt"), host).text
        except FetchError as e:
            if e.status is None or e.status >= 500:
                raise
            text = ""
        return Protego.parse(text)

    def _send(self, request: httpx.Request, host: _Host) -> httpx.Response:
        url, status, reason = str(request.url), None, ""
        for attempt in range(1, self._attempts + 1):
            self._wait_turn(host)
            retry_after = None
            try:
                response = self._client.send(request)
                if response.is_success:
                    return response
                status, reason = response.status_code, f"HTTP {response.status_code}"
                if status not in RETRY_STATUS:
                    raise FetchError(url, reason, status)
                retry_after = response.headers.get("Retry-After", "")
            except httpx.TransportError as e:
                status, reason = None, f"{type(e).__name__}: {e}"
            if attempt < self._attempts:
                wait = float(retry_after) if (retry_after or "").isdigit() else 2 ** (attempt - 1) + random.random()
                log.warning("retrying", extra={"data": {"url": url, "reason": reason, "attempt": attempt}})
                time.sleep(min(wait, MAX_WAIT))
        raise FetchError(url, f"gave up after {self._attempts} tries: {reason}", status)

    def _wait_turn(self, host: _Host) -> None:
        with host.lock:
            now = time.monotonic()
            start = max(now, host.next_slot)
            host.next_slot = start + max(host.gap, self._min_gap)
        time.sleep(start - now)
