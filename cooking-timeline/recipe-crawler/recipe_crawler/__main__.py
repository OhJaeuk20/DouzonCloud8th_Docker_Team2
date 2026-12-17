"""사용법: python -m recipe_crawler {diagnose,backfill,watch,all,status,retry-failed,reparse,categories}"""
from __future__ import annotations

import argparse
import glob
import gzip
import json
import logging
import os
import signal
import sys
import threading
from datetime import datetime

from .categories import DEFAULT_MIN_ID, Categorizer, collect as collect_categories, crawler_running
from .config import Config
from .crawler import backfill, check_once, watch
from .fetcher import FetchError, Fetcher, RobotsDisallowed
from .parser import is_usable, parse_list_page, parse_recipe
from .storage import StateDB, build_sinks


def cmd_diagnose(cfg: Config, rid: int | None) -> int:
    """실제 사이트에서 목록 1페이지와 상세 1건을 읽어, 파서가 잘 맞는지 한눈에 보여 준다."""
    f = Fetcher(cfg)
    print(f"[설정] 목록 URL: {cfg.list_url(1)}")
    try:
        page = f.get(cfg.list_url(1))
    except RobotsDisallowed as e:
        print(f"[robots] 수집 불가: {e}")
        return 3
    except FetchError as e:
        print(f"[목록] 요청 실패: {e}")
        return 1
    ids = parse_list_page(page.text) if page.status == 200 else []
    print(f"[목록] HTTP {page.status}, 레시피 링크 {len(ids)}개")
    if ids:
        desc = ids == sorted(ids, reverse=True)
        print(f"       첫 ID {ids[0]} / 끝 ID {ids[-1]} / ID 내림차순(=최신순으로 보임): {desc}")
        if not desc:
            print("       ※ 최신순이 아니면 LIST_ORDER 값을 바꿔야 신규 감시가 정확합니다.")
    target = rid or (ids[0] if ids else None)
    if not target:
        print("[상세] 확인할 레시피 ID가 없습니다.")
        return 1
    d = f.get(cfg.recipe_url(target))
    print(f"[상세] {cfg.recipe_url(target)} HTTP {d.status}")
    if d.status != 200:
        return 1
    rec = parse_recipe(target, cfg.recipe_url(target), d.text)
    print(f"  제목: {rec['title']!r}")
    print(f"  인분: {rec['servings_text']!r} → {rec['servings']} / 시간: {rec['cook_time_text']!r} → {rec['cook_time_min']}분 / 난이도: {rec['difficulty_text']!r}")
    print(f"  재료 {len(rec['ingredients'])}개: {rec['ingredients'][:3]}")
    print(f"  단계 {len(rec['steps'])}개: {[s['text'][:30] for s in rec['steps'][:3]]}")
    print(f"  태그 {len(rec['tags'])}개 / 조회수 {rec['views']} / 별점 {rec['rating']} / 등록일 {rec['registered_at']!r}")
    print(f"  parse_flags: {rec['parse_flags']}")
    ok = is_usable(rec)
    print("  판정:", "사용 가능" if ok else "파서 수정 필요 (재료·단계가 비어 있음)")
    return 0 if ok else 2


def cmd_reparse(cfg: Config, out_path: str | None = None) -> int:
    """저장해 둔 원본 HTML(data/raw/*.html.gz)을 새 파서로 다시 읽어 새 JSONL 파일로 저장한다.
    사이트에는 요청하지 않는다. 진행 중인 수집 결과 파일에는 섞지 않고 out/reparsed-시각.jsonl 로 따로 쓴다."""
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir = os.path.join(cfg.data_dir, "out")
    os.makedirs(out_dir, exist_ok=True)
    out_path = out_path or os.path.join(out_dir, f"reparsed-{stamp}.jsonl")
    bad_path = os.path.join(out_dir, f"reparsed-unusable-{stamp}.txt")
    files = sorted(glob.glob(os.path.join(cfg.data_dir, "raw", "*.html.gz")))
    ok = bad = err = 0
    with open(out_path, "w", encoding="utf-8") as fo, open(bad_path, "w", encoding="utf-8") as fb:
        for i, path in enumerate(files, 1):
            rid = int(os.path.basename(path).split(".")[0])
            try:
                with gzip.open(path, "rt", encoding="utf-8", errors="replace") as fh:
                    rec = parse_recipe(rid, cfg.recipe_url(rid), fh.read())
            except Exception as e:  # 한 파일이 깨져도 계속
                err += 1
                fb.write(f"{rid}\t오류 {e!r}\n")
                continue
            if is_usable(rec):
                fo.write(json.dumps(rec, ensure_ascii=False) + "\n")
                ok += 1
            else:
                bad += 1
                fb.write(f"{rid}\t재료·단계 없음 {rec['parse_flags']}\n")
            if i % 1000 == 0:
                print(f"  {i}/{len(files)}")
    print(f"재파싱 완료: 성공 {ok}건 · 재료·단계 없음 {bad}건 · 오류 {err}건 (원본 {len(files)}개)")
    print(f"  결과: {out_path}")
    print(f"  실패 목록: {bad_path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="recipe_crawler")
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("diagnose", help="사이트 구조와 파서가 맞는지 확인 (먼저 실행 권장)")
    d.add_argument("--id", type=int, default=None)
    b = sub.add_parser("backfill", help="전체 수집")
    b.add_argument("--rescan", action="store_true", help="목록을 처음부터 다시 훑기")
    sub.add_parser("watch", help="신규 레시피 감시 (루프, 계속 떠 있음)")
    sub.add_parser("watch-once", help="신규 레시피를 한 번만 확인하고 끝남 (cron으로 매일 돌릴 때)")
    a = sub.add_parser("all", help="전체 수집이 끝나면 이어서 감시")
    a.add_argument("--rescan", action="store_true")
    sub.add_parser("status", help="진행 상황")
    sub.add_parser("retry-failed", help="실패로 기록된 것을 다시 대기열로")
    rp = sub.add_parser("reparse", help="저장해 둔 원본 HTML(data/raw)을 새 파서로 다시 읽어 새 JSONL로 저장")
    rp.add_argument("--out", default=None, help="결과 파일 경로 (기본: data/out/reparsed-시각.jsonl)")
    c = sub.add_parser("categories", help="분류(종류별 등) 목록을 훑어 recipe_id↔분류 CSV 저장")
    c.add_argument("--groups", default="종류별", help="쉼표로: 종류별,상황별,재료별,방법별")
    c.add_argument("--min-id", type=int, default=DEFAULT_MIN_ID, help=f"이 번호보다 작은(옛날) 글은 받지 않음 (기본 {DEFAULT_MIN_ID} = 2021년 이후, 0이면 전부)")
    c.add_argument("--force", action="store_true", help="본 수집기가 떠 있어도 실행")
    args = ap.parse_args(argv)

    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s %(message)s",
    )
    cfg = Config.from_env()

    if args.cmd == "diagnose":
        return cmd_diagnose(cfg, args.id)
    if args.cmd == "reparse":
        return cmd_reparse(cfg, args.out)

    if args.cmd == "categories":
        running = crawler_running()
        if running and not args.force:
            print(f"본 수집기가 실행 중입니다(PID {running}). 끝난 뒤에 실행하거나 --force 를 붙이세요.")
            return 4
        stop = threading.Event()
        signal.signal(signal.SIGINT, lambda *_: stop.set())
        progress = collect_categories(cfg, Fetcher(cfg), [g.strip() for g in args.groups.split(",") if g.strip()], stop, args.min_id)
        done = sum(1 for v in progress.values() if v.get("done"))
        print(f"분류 {done}/{len(progress)}개 완료. 결과: {os.path.join(cfg.data_dir, 'categories', 'recipe_categories.csv')}")
        return 0

    db = StateDB(os.path.join(cfg.data_dir, "state.db"))
    if args.cmd == "status":
        print("상태:", db.counts(), "| 전체 수집 완료:", db.get_kv("backfill_done") == "1", "| 다음 목록 페이지:", db.get_kv("backfill_next_page", "1"))
        return 0
    if args.cmd == "retry-failed":
        print("대기열로 되돌린 건수:", db.retry_failed())
        return 0

    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())

    fetcher = Fetcher(cfg)
    sink = build_sinks(cfg)
    try:
        if args.cmd in ("backfill", "all"):
            done = backfill(cfg, fetcher, db, sink, stop, rescan=getattr(args, "rescan", False))
            if args.cmd == "backfill" or not done:
                return 0
        if args.cmd == "watch-once":
            n = check_once(cfg, fetcher, db, sink, Categorizer(cfg, fetcher))
            print(f"신규 {n}건 처리 완료 | 상태: {db.counts()}")
            return 0
        watch(cfg, fetcher, db, sink, stop, Categorizer(cfg, fetcher))
    except RobotsDisallowed as e:
        logging.error("수집을 중단합니다: %s", e)
        return 3
    finally:
        sink.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
