"""메뉴 이름으로 유튜브 영상을 검색해 JSONL로 저장한다 (표준 라이브러리만 사용. Kafka 전송은 KAFKA_BOOTSTRAP을 줄 때만
kafka-python 필요. Redis 전송은 docker CLI로 1회용 컨테이너를 띄우는 방식이라 별도 파이썬 패키지가 필요 없다).

사용법: python3 collect.py            메뉴별 검색 → videos.jsonl
        python3 collect.py trending   최근 7일 레시피 영상 중 하루 조회수 상위 100개 → trending.json (한글 제목만, 하루 1번이면 충분)
환경변수: YOUTUBE_API_KEY(필수), KAFKA_BOOTSTRAP(trending만: 있으면 그날 순위표를 Kafka에도 보냄), KAFKA_TOPIC_TRENDING(기본 trend),
          REDIS_HOST(trending만: 있으면 trending.json·trending-history.jsonl 내용을 Redis에도 저장 — recipe 서비스가
          2026-12-17부터 파일 대신 이걸 읽음. Swarm 서비스 이름, 기본 "redis"), REDIS_NETWORK(그 서비스가 있는 overlay
          네트워크 이름, 기본 "db_net" — 이 스크립트를 돌리는 호스트가 Docker Swarm에 속해 있고 그 네트워크가
          --attachable이어야 함), REDIS_PASSWORD,
          DATA_DIR(기본 ./data), MAX_SEARCHES(한 번에 검색할 메뉴 수, 기본 50), REFRESH_DAYS(이 기간 안에 받은 메뉴는 건너뜀, 기본 7)
30일이 지난 데이터는 갱신하지 못하면 삭제한다(YouTube API 저장 기간 제한).
"""
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

API = "https://www.googleapis.com/youtube/v3/"
KEEP_DAYS = 30
TREND_DAYS = 7
TREND_TOP = 100  # 하루 조회수 순 상위 몇 개를 저장할지
KST = timezone(timedelta(hours=9))
MIN_AGE_DAYS = 0.5  # 올라온 지 12시간 안 된 영상은 12시간으로 쳐서 하루 조회수가 부풀지 않게 한다
TREND_QUERIES = ["레시피", "집밥 레시피", "요리 레시피", "찌개 레시피", "반찬 레시피", "국 레시피",
                 "간단 요리", "자취 요리", "디저트 레시피", "간식 레시피"]
TREND_DEEP = {"집밥 레시피", "요리 레시피"}  # 한국어 영상 비율이 높은 검색어만 2쪽까지 (쪽당 50건, 쿼터 100)
HANGUL = re.compile("[가-힣]")
# 제목에 드라마·썰이 있으면 제외. "썰기·썰어·썰고"는 요리 용어라 "썰" 뒤에 한글이 이어지면 통과시킨다
EXCLUDE = re.compile(r"드라마|썰(?![가-힣])")
DURATION = re.compile(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?")
HERE = Path(__file__).parent


class ApiFailed(Exception):
    pass


def call(resource: str, params: dict, key: str) -> dict:
    # 키는 URL이 아니라 헤더로 보낸다 (로그에 남지 않게)
    req = urllib.request.Request(f"{API}{resource}?{urllib.parse.urlencode(params)}", headers={"X-Goog-Api-Key": key})
    try:
        with urllib.request.urlopen(req, timeout=20) as res:
            return json.load(res)
    except urllib.error.HTTPError as e:
        raise ApiFailed(f"{resource} HTTP {e.code}: {e.read().decode(errors='replace')[:300]}") from None
    except urllib.error.URLError as e:
        raise ApiFailed(f"{resource} 연결 실패: {e.reason}") from None


def search_menu(menu: str, key: str, call=call) -> list[dict]:
    found = call("search", {"part": "id", "q": f"{menu} 레시피", "type": "video", "maxResults": 5, "regionCode": "KR",
                            "relevanceLanguage": "ko", "safeSearch": "strict", "videoEmbeddable": "true"}, key)
    ids = [i["id"]["videoId"] for i in found.get("items", [])]
    if not ids:
        return []
    detail = call("videos", {"part": "snippet,statistics", "id": ",".join(ids)}, key)
    by_id = {v["id"]: v for v in detail.get("items", [])}
    videos = []
    for vid in ids:  # 검색 관련도 순서 유지
        if vid not in by_id:
            continue
        s, st = by_id[vid]["snippet"], by_id[vid].get("statistics", {})
        videos.append({
            "video_id": vid, "url": f"https://www.youtube.com/watch?v={vid}", "title": s["title"],
            "channel": s.get("channelTitle"), "thumbnail_url": s.get("thumbnails", {}).get("medium", {}).get("url"),
            "published_at": s.get("publishedAt"), "view_count": int(st["viewCount"]) if "viewCount" in st else None,
        })
    return videos


def load(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    return {r["menu"]: r for r in map(json.loads, path.read_text(encoding="utf-8").splitlines())}


def save(path: Path, rows: dict[str, dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows.values()), encoding="utf-8")
    tmp.replace(path)


def run(menus: list[str], path: Path, key: str, limit: int, refresh_days: int, now: datetime, call=call) -> int:
    def age(menu):
        return now - datetime.fromisoformat(rows[menu]["fetched_at"]) if menu in rows else timedelta.max

    rows = load(path)
    rows = {m: r for m, r in rows.items() if now - datetime.fromisoformat(r["fetched_at"]) < timedelta(days=KEEP_DAYS)}
    save(path, rows)
    # 한 번도 안 받은 것, 그다음 오래된 것부터
    todo = sorted((m for m in menus if age(m) >= timedelta(days=refresh_days)), key=age, reverse=True)[:limit]
    done = 0
    for menu in todo:
        try:
            videos = search_menu(menu, key, call)
        except ApiFailed as e:
            print(f"중단: {e}", file=sys.stderr)  # 쿼터 초과·키 오류는 계속해도 실패한다
            return 1
        rows[menu] = {"menu": menu, "fetched_at": now.isoformat(), "videos": videos}
        save(path, rows)
        done += 1
        print(f"{menu}: {len(videos)}건")
    print(f"완료: {done}개 메뉴 갱신, 저장 {len(rows)}개 → {path}")
    return 0


def duration_sec(iso: str | None) -> int | None:
    m = DURATION.fullmatch(iso or "")
    return int(m[1] or 0) * 3600 + int(m[2] or 0) * 60 + int(m[3] or 0) if m else None


def views_per_day(video: dict, now: datetime) -> int:
    if not video.get("published_at"):  # 등록일을 모르면 가장 오래된 것으로 쳐서 순위를 낮춘다
        return int((video["view_count"] or 0) / TREND_DAYS)
    age = (now - datetime.fromisoformat(video["published_at"].replace("Z", "+00:00"))).total_seconds() / 86400
    return int((video["view_count"] or 0) / max(age, MIN_AGE_DAYS))


def search_trending(query: str, key: str, now: datetime, call=call, pages: int = 1) -> list[dict]:
    """최근 TREND_DAYS일 안에 올라온 영상을 조회수 순으로 쪽당 50건 (검색 1회 = 쿼터 100)."""
    after = (now - timedelta(days=TREND_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    videos, token = [], None
    for _ in range(pages):
        params = {"part": "id", "q": query, "type": "video", "order": "viewCount", "publishedAfter": after,
                  "maxResults": 50, "regionCode": "KR", "relevanceLanguage": "ko", "safeSearch": "strict"}
        if token:
            params["pageToken"] = token
        found = call("search", params, key)
        ids = [i["id"]["videoId"] for i in found.get("items", [])]
        if ids:
            detail = call("videos", {"part": "snippet,statistics,contentDetails", "id": ",".join(ids)}, key)
            for v in detail.get("items", []):
                s, st = v["snippet"], v.get("statistics", {})
                if not HANGUL.search(s["title"]) or EXCLUDE.search(s["title"]):
                    continue  # 한국어 영상만(regionCode·언어 지정만으로는 못 거름), 드라마·썰 제외
                videos.append({
                    "video_id": v["id"], "url": f"https://www.youtube.com/watch?v={v['id']}", "title": s["title"],
                    "channel": s.get("channelTitle"), "thumbnail_url": s.get("thumbnails", {}).get("medium", {}).get("url"),
                    "published_at": s.get("publishedAt"), "view_count": int(st["viewCount"]) if "viewCount" in st else None,
                    "duration_sec": duration_sec(v.get("contentDetails", {}).get("duration")),
                })
        token = found.get("nextPageToken")
        if not token:
            break
    return videos


def history_rows(videos: list[dict], now: datetime) -> list[dict]:
    today = now.astimezone(KST).strftime("%Y-%m-%d")
    return [{"date": today, "fetched_at": now.isoformat(), "rank": rank, "video_id": v["video_id"], "title": v["title"],
             "channel": v["channel"], "published_at": v["published_at"], "view_count": v["view_count"],
             "views_per_day": v["views_per_day"], "duration_sec": v["duration_sec"]} for rank, v in enumerate(videos, 1)]


def publish_kafka(rows: list[dict], bootstrap: str, topic: str, make_producer=None) -> bool:
    """순위표를 Kafka로 보낸다 (키=video_id, 최소 한 번 전송). 실패해도 예외를 내지 않고 False — 파일 저장은 이미 끝나 있다."""
    try:
        if make_producer is None:
            from kafka import KafkaProducer  # 선택 의존성: pip install kafka-python

            def make_producer():
                return KafkaProducer(bootstrap_servers=bootstrap.split(","), acks="all", retries=5,
                                     max_block_ms=10000, request_timeout_ms=10000)
        producer = make_producer()
        for r in rows:
            producer.send(topic, key=r["video_id"].encode(), value=json.dumps(r, ensure_ascii=False).encode("utf-8"))
        producer.flush(timeout=30)
        producer.close()
        return True
    except Exception as e:  # 패키지 없음·브로커 불가 모두
        print(f"Kafka 전송 실패(파일 저장은 끝남): {e}", file=sys.stderr)
        return False


# backend/services/recipe/videos.py와 반드시 같은 키 이름을 써야 한다
REDIS_KEY_DATA = "yorijori:trending:data"
REDIS_KEY_HISTORY = "yorijori:trending:history"
REDIS_IMAGE = "192.168.0.224/base/redis:1.0"


def publish_redis(data_text: str, history_text: str, network: str, host: str, password: str | None,
                  run=None) -> bool:
    """trending.json·trending-history.jsonl과 같은 내용을 Redis 문자열 2개로 저장한다.
    이 스크립트는 worker2 호스트에서 바로 돌아 db_net(Swarm overlay)에 직접 못 붙으므로(db_net은
    --internal --attachable라 컨테이너만 붙을 수 있음), redis-cli가 든 1회용 컨테이너를 db_net에 붙여 SET한다
    (ports: mode: host로 게시하는 방법은 이 클러스터에서 동작하지 않아 시도 후 포기 — stack-redis.yml 주석 참고).
    비밀번호는 `docker run -e REDISCLI_AUTH`(값 없이, 호출 프로세스의 환경변수를 그대로 전달)로 넘겨서
    커맨드라인 인자로 남지 않게 한다(ps로 안 보임). 실패해도 예외를 내지 않고 False."""
    import subprocess

    if run is None:
        run = subprocess.run
    try:
        env = {**os.environ, "REDISCLI_AUTH": password or ""}
        for key, text in ((REDIS_KEY_DATA, data_text), (REDIS_KEY_HISTORY, history_text)):
            cmd = ["docker", "run", "--rm", "-i", "--network", network, "-e", "REDISCLI_AUTH",
                  REDIS_IMAGE, "redis-cli", "-h", host, "--no-auth-warning", "-x", "SET", key]
            res = run(cmd, input=text, capture_output=True, text=True, timeout=30, env=env)
            if res.returncode != 0:
                raise RuntimeError((res.stderr or res.stdout).strip())
        return True
    except Exception as e:
        print(f"Redis 전송 실패(파일 저장은 끝남): {e}", file=sys.stderr)
        return False


def append_history(path: Path, videos: list[dict], now: datetime) -> int:
    """그날(한국 날짜) 순위표를 history에 덧붙인다. 같은 날 다시 돌리면 그날 줄만 바꾸고, 30일 지난 줄은 지운다."""
    today = now.astimezone(KST).strftime("%Y-%m-%d")
    cutoff = (now.astimezone(KST) - timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%d")
    keep = []
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip() and cutoff < (d := json.loads(line)["date"]) and d != today:
                keep.append(line)
    keep += [json.dumps(r, ensure_ascii=False) for r in history_rows(videos, now)]
    tmp = path.with_suffix(".tmp")
    tmp.write_text("\n".join(keep) + "\n", encoding="utf-8")
    tmp.replace(path)
    return len(videos)


def run_trending(queries: list[str], path: Path, key: str, now: datetime, call=call) -> int:
    """검색어마다 받아 영상 ID로 합치고, 하루 조회수(조회수÷올라온 지 며칠) 순 상위 TREND_TOP개만 저장한다. 하나라도 실패하면 이전 파일을 그대로 둔다."""
    merged: dict[str, dict] = {}
    for q in queries:
        try:
            found = search_trending(q, key, now, call, 2 if q in TREND_DEEP else 1)
        except ApiFailed as e:
            print(f"중단: {e}", file=sys.stderr)
            return 1
        for v in found:
            merged.setdefault(v["video_id"], v)
        print(f"{q}: {len(found)}건 (누적 {len(merged)}건)")
    for v in merged.values():
        v["views_per_day"] = views_per_day(v, now)
    videos = sorted(merged.values(), key=lambda v: v["views_per_day"], reverse=True)[:TREND_TOP]
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"fetched_at": now.isoformat(), "queries": queries, "videos": videos}, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)
    history_path = path.with_name("trending-history.jsonl")
    append_history(history_path, videos, now)
    bootstrap = os.environ.get("KAFKA_BOOTSTRAP")
    if bootstrap:
        ok = publish_kafka(history_rows(videos, now), bootstrap, os.environ.get("KAFKA_TOPIC_TRENDING", "trend"))
        print(f"Kafka 전송: {'성공' if ok else '실패'}")
    redis_host = os.environ.get("REDIS_HOST")
    if redis_host:
        ok = publish_redis(path.read_text(encoding="utf-8"), history_path.read_text(encoding="utf-8"),
                           os.environ.get("REDIS_NETWORK", "db_net"), redis_host, os.environ.get("REDIS_PASSWORD"))
        print(f"Redis 전송: {'성공' if ok else '실패'}")
    print(f"완료: {len(videos)}개 영상 → {path} (+ trending-history.jsonl)")
    return 0


def main() -> int:
    key = os.environ.get("YOUTUBE_API_KEY")
    if not key:
        print("YOUTUBE_API_KEY 환경변수가 없습니다", file=sys.stderr)
        return 2
    data_dir = Path(os.environ.get("DATA_DIR", HERE / "data"))
    if sys.argv[1:] == ["trending"]:
        queries = [q for q in os.environ.get("TREND_QUERIES", "").split(",") if q.strip()] or TREND_QUERIES
        return run_trending(queries, data_dir / "trending.json", key, datetime.now(timezone.utc))
    menus = [m.strip() for m in (HERE / "menus.txt").read_text(encoding="utf-8").splitlines() if m.strip()]
    return run(menus, data_dir / "videos.jsonl", key,
               int(os.environ.get("MAX_SEARCHES", 50)), int(os.environ.get("REFRESH_DAYS", 7)),
               datetime.now(timezone.utc))


if __name__ == "__main__":
    sys.exit(main())
