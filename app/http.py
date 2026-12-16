"""Kibar HTTP istemcisi: User-Agent, sunucu başına bekleme, robots.txt, yeniden deneme."""
from __future__ import annotations

import logging
import threading
import time
from typing import Callable
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx

log = logging.getLogger(__name__)

RETRY_STATUSES = {429, 500, 502, 503, 504}
ROBOTS_AGENT = "FinansHaberRadari"
ROBOTS_TTL = 24 * 3600        # robots.txt günde bir yeniden okunur
ROBOTS_RETRY = 30 * 60        # okunamazsa (5xx / ağ hatası) 30 dk boyunca hiç istek yapılmaz, sonra yeniden denenir


class _Robots:
    """Önbellekteki robots.txt kararı: kurallar, 'hepsi serbest' ya da 'hepsi yasak'."""

    def __init__(self, parser: RobotFileParser | None, allow_all: bool, expires: float) -> None:
        self.parser, self.allow_all, self.expires = parser, allow_all, expires

    def can_fetch(self, url: str) -> bool:
        if self.parser is not None:
            return self.parser.can_fetch(ROBOTS_AGENT, url)
        return self.allow_all


class FetchError(Exception):
    """Bir kaynaktan veri alınamadı."""


class RobotsDisallowed(FetchError):
    """robots.txt bu adresi yasaklıyor."""


class PoliteClient:
    def __init__(
        self,
        user_agent: str,
        *,
        timeout: float = 20.0,
        min_delay: float = 2.0,
        retries: int = 3,
        backoff: float = 2.0,
        respect_robots: bool = True,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.min_delay = min_delay
        self.retries = retries
        self.backoff = backoff
        self.respect_robots = respect_robots
        self._sleep = sleep
        self._clock = clock
        self._last_request: dict[str, float] = {}
        self._robots: dict[str, _Robots] = {}
        self._lock = threading.Lock()
        self._client = httpx.Client(
            headers={
                "User-Agent": user_agent,
                "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.5",
            },
            timeout=timeout,
            follow_redirects=True,
            transport=transport,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "PoliteClient":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # ------------------------------------------------------------------ robots
    def allowed(self, url: str) -> bool:
        if not self.respect_robots:
            return True
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        entry = self._robots.get(origin)
        if entry is None or self._clock() >= entry.expires:
            entry = self._robots[origin] = self._load_robots(origin)
        return entry.can_fetch(url)

    def _load_robots(self, origin: str) -> _Robots:
        """RFC 9309: 4xx → robots yok, serbest; 5xx ya da erişilemezse → tamamen yasak (geçici)."""
        robots_url = f"{origin}/robots.txt"
        now = self._clock()
        try:
            resp = self._request(robots_url, retries=1)
        except httpx.HTTPError as exc:
            log.warning("robots.txt alınamadı (%s): %s; 30 dk boyunca istek yapılmayacak", robots_url, exc)
            return _Robots(None, False, now + ROBOTS_RETRY)
        if resp.status_code >= 500:
            log.warning("robots.txt okunamadı (%s, HTTP %s); 30 dk boyunca istek yapılmayacak",
                        robots_url, resp.status_code)
            return _Robots(None, False, now + ROBOTS_RETRY)
        body = resp.text
        if resp.status_code >= 400 or "<html" in body[:500].lower():
            # 404: robots yok → serbest. 403/Cloudflare sayfası: kural okunamadı → serbest, ama logla.
            if resp.status_code != 404:
                log.warning("robots.txt okunamadı (%s, HTTP %s); izinli sayılıyor", robots_url, resp.status_code)
            return _Robots(None, True, now + ROBOTS_TTL)
        rp = RobotFileParser()
        rp.parse(body.splitlines())
        return _Robots(rp, True, now + ROBOTS_TTL)

    # ----------------------------------------------------------------- request
    def _wait_for_host(self, url: str) -> None:
        host = urlsplit(url).netloc
        with self._lock:
            last = self._last_request.get(host)
            now = self._clock()
            if last is not None:
                wait = self.min_delay - (now - last)
                if wait > 0:
                    self._sleep(wait)
            self._last_request[host] = self._clock()

    @property
    def user_agent(self) -> str:
        return self._client.headers.get("User-Agent", "")

    def _request(
        self, url: str, *, params: dict | None = None, headers: dict | None = None, retries: int | None = None
    ) -> httpx.Response:
        attempts = (self.retries if retries is None else retries) + 1
        last_exc: Exception | None = None
        for attempt in range(1, attempts + 1):
            self._wait_for_host(url)
            try:
                resp = self._client.get(url, params=params, headers=headers)
            except httpx.TransportError as exc:
                last_exc = exc
                log.warning("İstek hatası %s (deneme %d/%d): %s", url, attempt, attempts, exc)
            else:
                if resp.status_code not in RETRY_STATUSES or attempt == attempts:
                    return resp
                log.warning("HTTP %s %s (deneme %d/%d)", resp.status_code, url, attempt, attempts)
                retry_after = resp.headers.get("Retry-After", "")
                if retry_after.isdigit():
                    self._sleep(min(int(retry_after), 60))
                    continue
            if attempt < attempts:
                self._sleep(self.backoff ** attempt)
        assert last_exc is not None
        raise last_exc

    def get(
        self, url: str, *, params: dict | None = None, headers: dict | None = None, check_robots: bool = True
    ) -> httpx.Response:
        if check_robots and not self.allowed(url):
            raise RobotsDisallowed(f"robots.txt izin vermiyor: {url}")
        try:
            resp = self._request(url, params=params, headers=headers)
        except httpx.HTTPError as exc:
            raise FetchError(f"{url}: {exc}") from exc
        if resp.status_code >= 400:
            raise FetchError(f"{url}: HTTP {resp.status_code}")
        return resp
