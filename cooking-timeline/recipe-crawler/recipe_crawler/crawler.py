"""전체 수집(backfill)과 신규 감시(watch)."""
from __future__ import annotations

import logging
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from .config import Config
from .fetcher import FetchError, Fetcher, RobotsDisallowed
from .parser import is_usable, parse_list_page, parse_recipe
from .storage import Sink, SinkError, StateDB

log = logging.getLogger(__name__)

RESUME_OVERLAP_PAGES = 3  # 재시작 때 몇 페이지 앞에서 다시 시작할지 (중간에 글이 지워져 밀린 경우 대비)


def process_recipe(rid: int, cfg: Config, fetcher: Fetcher, db: StateDB, sink: Sink, categorizer=None) -> bool:
    """상세 페이지 한 건을 가져와 저장한다. 성공이면 True. categorizer가 켜져 있으면 분류(category, category_code)를 붙인다."""
    url = cfg.recipe_url(rid)
    db.set_kv("heartbeat", str(int(time.time())))   # 컨테이너 헬스체크용
    try:
        page = fetcher.get(url)
    except RobotsDisallowed:
        raise
    except FetchError as e:
        db.mark_failed(rid, str(e))
        log.warning("실패 %s: %s", rid, e)
        return False

    if page.status in (404, 410):
        db.mark_gone(rid, f"HTTP {page.status}")
        return False

    rec = parse_recipe(rid, url, page.text)
    if not is_usable(rec):
        # 구조가 바뀌어 읽지 못한 경우. 빈 데이터를 저장하지 않고 실패로 기록한다.
        db.mark_failed(rid, f"파싱 실패 flags={rec['parse_flags']}")
        log.warning("파싱 실패 %s flags=%s", rid, rec["parse_flags"])
        return False

    if categorizer is not None and categorizer.ready():
        rec["category_code"], rec["category"] = categorizer.lookup(rid) or (None, None)
    try:
        sink.write(rec, page.text)
    except SinkError as e:
        # sink(예: Kafka) 쪽 문제로 이 레시피만 실패 처리한다. 전체 수집은 계속 돈다.
        db.mark_failed(rid, str(e))
        log.warning("저장 실패 %s: %s", rid, e)
        return False
    db.mark_done(rid)
    log.info("저장 %s %s (재료 %d, 단계 %d)", rid, rec["title"][:30], len(rec["ingredients"]), len(rec["steps"]))
    return True


def _drain_pending(cfg: Config, fetcher: Fetcher, db: StateDB, sink: Sink, stop: threading.Event) -> None:
    while not stop.is_set():
        batch = db.pending(limit=200)
        if not batch:
            return
        with ThreadPoolExecutor(max_workers=max(1, cfg.backfill_workers)) as ex:
            futs = [ex.submit(_guarded, rid, cfg, fetcher, db, sink, stop) for rid in batch]
            for f in futs:
                f.result()


def _guarded(rid: int, cfg: Config, fetcher: Fetcher, db: StateDB, sink: Sink, stop: threading.Event) -> None:
    if stop.is_set():
        return
    process_recipe(rid, cfg, fetcher, db, sink)


def backfill(cfg: Config, fetcher: Fetcher, db: StateDB, sink: Sink, stop: threading.Event, rescan: bool = False) -> bool:
    """목록을 앞에서부터 끝까지 넘기며 모든 레시피를 수집한다. 끝까지 갔으면 True."""
    if db.get_kv("backfill_done") == "1" and not rescan:
        log.info("전체 수집은 이미 끝났습니다. 다시 훑으려면 --rescan")
        return True

    saved = int(db.get_kv("backfill_next_page", "1") or 1)
    page = 1 if rescan else max(1, saved - RESUME_OVERLAP_PAGES)
    log.info("전체 수집 시작: 목록 %d페이지부터 (상태 %s)", page, db.counts())
    _drain_pending(cfg, fetcher, db, sink, stop)  # 이전 실행에서 남은 것부터

    while page <= cfg.max_pages and not stop.is_set():
        resp = fetcher.get(cfg.list_url(page))
        ids = parse_list_page(resp.text) if resp.status == 200 else []
        if not ids:
            log.info("목록 %d페이지가 비어 있어 전체 수집을 마칩니다 (HTTP %s)", page, resp.status)
            db.set_kv("backfill_done", "1")
            return True
        new = db.add_discovered(ids)
        log.info("목록 %d페이지: %d건 중 신규 %d건 | %s", page, len(ids), len(new), db.counts())
        _drain_pending(cfg, fetcher, db, sink, stop)
        db.set_kv("backfill_next_page", str(page + 1))
        page += 1

    if page > cfg.max_pages:
        log.warning("MAX_PAGES(%d)에 도달해 중단했습니다. 카테고리별 수집(LIST_EXTRA_PARAMS)을 추가하세요.", cfg.max_pages)
    return False


def check_once(cfg: Config, fetcher: Fetcher, db: StateDB, sink: Sink, categorizer=None) -> int:
    """목록 앞쪽을 한 번만 확인해 처음 보는 레시피를 가져오고, 실패했던 것도 조금씩 재시도한다.
    루프 없이 한 번 실행하고 끝나므로, cron 등으로 주기적으로 띄워서 쓸 수 있다. 새로 발견한 건수를 돌려준다."""
    db.set_kv("heartbeat", str(int(time.time())))
    found: list[int] = []
    for p in range(1, cfg.watch_pages + 1):
        resp = fetcher.get(cfg.list_url(p))
        if resp.status == 200:
            found.extend(parse_list_page(resp.text))
    new = db.add_discovered(found)
    if new:
        log.info("신규 레시피 %d건 발견: %s", len(new), new[:10])
        for rid in new:
            process_recipe(rid, cfg, fetcher, db, sink, categorizer)
    # 이전에 실패했던 것도 조금씩 재시도
    for rid in db.retryable(limit=3):
        process_recipe(rid, cfg, fetcher, db, sink, categorizer)
    return len(new)


def watch(cfg: Config, fetcher: Fetcher, db: StateDB, sink: Sink, stop: threading.Event, categorizer=None) -> None:
    """목록 앞쪽을 주기적으로 확인해, 처음 보는 레시피가 있으면 바로 가져온다."""
    log.info("신규 감시 시작: %.1f초 간격, 앞쪽 %d페이지", cfg.watch_interval, cfg.watch_pages)
    failures = 0
    while not stop.is_set():
        try:
            check_once(cfg, fetcher, db, sink, categorizer)
            failures = 0
            wait = cfg.watch_interval + random.uniform(0, cfg.watch_jitter)
        except RobotsDisallowed:
            raise
        except FetchError as e:
            failures += 1
            wait = min(cfg.watch_interval * (2 ** failures), 300)
            log.warning("감시 중 오류(%d회 연속): %s → %.0f초 대기", failures, e, wait)
        stop.wait(wait)
