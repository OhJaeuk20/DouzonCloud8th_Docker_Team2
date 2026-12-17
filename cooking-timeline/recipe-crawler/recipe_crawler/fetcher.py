"""요청 담당: 전역 속도 제한, 재시도(백오프), robots.txt 준수."""
from __future__ import annotations

import logging
import random
import threading
import time
from dataclasses import dataclass
from urllib import robotparser
from urllib.parse import urlparse

import requests

from .config import Config

log = logging.getLogger(__name__)


class FetchError(Exception):
    """재시도를 모두 소진했거나 재시도할 수 없는 오류."""


class RobotsDisallowed(FetchError):
    pass


@dataclass
class Page:
    url: str
    status: int
    text: str


class RateLimiter:
    """모든 스레드가 공유하는 최소 요청 간격 제한."""

    def __init__(self, interval: float):
        self.interval = interval
        self._lock = threading.Lock()
        self._next = 0.0

    def set_interval(self, interval: float) -> None:
        with self._lock:
            self.interval = max(self.interval, interval)

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            start = max(now, self._next)
            self._next = start + self.interval
        delay = start - now
        if delay > 0:
            time.sleep(delay)


class Fetcher:
    def __init__(self, cfg: Config, interval: float | None = None):
        self.cfg = cfg
        try:
            cfg.user_agent.encode("ascii")
        except UnicodeEncodeError as e:
            raise ValueError("USER_AGENT에는 ASCII 문자만 쓸 수 있습니다 (HTTP 헤더 제약)") from e
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": cfg.user_agent,
                "Accept": "text/html,application/xhtml+xml",
                "Accept-Language": "ko-KR,ko;q=0.9",
            }
        )
        self.limiter = RateLimiter(interval if interval is not None else cfg.backfill_interval)
        self._robots: robotparser.RobotFileParser | None = None
        self._robots_loaded_at = 0.0
        self._robots_lock = threading.Lock()

    # ---- robots.txt ----
    def _load_robots(self) -> None:
        url = f"{self.cfg.base_url}/robots.txt"
        rp = robotparser.RobotFileParser()
        try:
            r = self.session.get(url, timeout=self.cfg.timeout)
        except requests.RequestException as e:
            raise FetchError(f"robots.txt를 가져오지 못했습니다: {e}") from e
        if r.status_code == 404:
            rp.parse([])                      # robots.txt가 없으면 제한 없음
        elif r.status_code == 200:
            rp.parse(r.text.splitlines())
        else:
            raise FetchError(f"robots.txt 응답 이상: HTTP {r.status_code}")
        delay = rp.crawl_delay(self.cfg.user_agent) or rp.crawl_delay("*")
        if delay:
            log.info("robots.txt Crawl-delay=%s초 적용", delay)
            self.limiter.set_interval(float(delay))
        self._robots = rp
        self._robots_loaded_at = time.time()

    def _check_robots(self, url: str) -> None:
        if not self.cfg.respect_robots:
            return
        with self._robots_lock:
            if self._robots is None or time.time() - self._robots_loaded_at > 86400:
                self._load_robots()
            rp = self._robots
        if rp is not None and not rp.can_fetch(self.cfg.user_agent, url):
            raise RobotsDisallowed(f"robots.txt가 허용하지 않는 경로입니다: {urlparse(url).path}")

    # ---- 요청 ----
    def get(self, url: str) -> Page:
        """200/404/410은 Page로 돌려주고, 그 외는 재시도 후 FetchError."""
        self._check_robots(url)
        last_err = ""
        for attempt in range(1, self.cfg.max_retries + 1):
            self.limiter.wait()
            try:
                r = self.session.get(url, timeout=self.cfg.timeout)
            except requests.RequestException as e:
                last_err = f"{type(e).__name__}: {e}"
            else:
                if r.status_code in (200, 404, 410):
                    r.encoding = "utf-8"
                    return Page(url=url, status=r.status_code, text=r.text if r.status_code == 200 else "")
                last_err = f"HTTP {r.status_code}"
                if r.status_code not in (403, 429, 500, 502, 503, 504):
                    raise FetchError(f"{url} -> {last_err}")
                if r.status_code == 403:
                    # 403은 일시 차단으로 보고, 전역 요청 간격을 영구히 늘려서 다음부터는 덜 맞는다.
                    # (interval이 0에 가까우면 곱해도 안 늘어나므로 바닥값을 깔고 곱한다)
                    old = self.limiter.interval
                    bumped = max(old, 0.1) * self.cfg.forbidden_slowdown_factor
                    self.limiter.set_interval(min(bumped, self.cfg.forbidden_max_interval))
                    if self.limiter.interval > old:
                        log.warning("403 응답 — 전역 요청 간격 %.1f초 → %.1f초로 늘립니다", old, self.limiter.interval)
                    time.sleep(self.cfg.forbidden_cooldown_sec)
                retry_after = r.headers.get("Retry-After")
                if retry_after and retry_after.isdigit():
                    time.sleep(min(int(retry_after), 300))
            backoff = min(2 ** attempt, 120) + random.uniform(0, 1)
            log.warning("재시도 %d/%d (%s) %.1f초 후: %s", attempt, self.cfg.max_retries, last_err, backoff, url)
            time.sleep(backoff)
        raise FetchError(f"{url} -> 재시도 소진 ({last_err})")
