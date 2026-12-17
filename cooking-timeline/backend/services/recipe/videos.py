"""수집기가 만든 trending 데이터를 Redis에서 읽기(2026-12-17, 로컬 파일 바인드마운트에서 전환).
이전엔 worker2의 trending.json 파일을 직접 읽어서 recipe 서비스가 worker2에 고정돼 있었음(단일 장애점).
수집기(youtube-collector/collect.py)가 같은 내용을 Redis 키 2개(KEY_DATA·KEY_HISTORY)에도 저장하도록 바꿨고,
여기서는 그 키를 읽는다 — REDIS_HOST가 db_net 경유라 recipe가 어느 노드에 떠도 상관없다."""
import json
from datetime import datetime, timedelta, timezone
from functools import lru_cache

from common.config import get_settings

KEEP = timedelta(days=30)
KEY_DATA = "yorijori:trending:data"        # trending.json과 같은 내용(JSON 문자열)
KEY_HISTORY = "yorijori:trending:history"  # trending-history.jsonl과 같은 내용(줄바꿈으로 이어붙인 문자열)


def _redis_enabled() -> bool:
    return bool(get_settings().redis_host)


@lru_cache
def _redis():
    import redis  # 필요할 때만 import

    s = get_settings()
    return redis.Redis(host=s.redis_host, port=s.redis_port, password=s.redis_password or None, decode_responses=True,
                       socket_connect_timeout=2, socket_timeout=3)


def _previous_day_ranks(history_text: str | None) -> dict[str, tuple[int, int]]:
    """history_text(trending-history.jsonl과 같은 형식)에서, 가장 최근 날짜 바로 전날의 video_id -> (rank, views_per_day)를
    돌려준다(12-15 추가: 추이 배지용. 날짜가 하루뿐이거나 없으면 빈 맵 — NEW로 처리됨)."""
    if not history_text:
        return {}
    rows = [json.loads(line) for line in history_text.splitlines() if line.strip()]
    dates = sorted({r["date"] for r in rows})
    if len(dates) < 2:
        return {}
    prev_date = dates[-2]
    return {r["video_id"]: (r["rank"], r["views_per_day"]) for r in rows if r["date"] == prev_date}


def _with_trend(rank: int, video: dict, prev: dict[str, tuple[int, int]]) -> dict:
    info = prev.get(video["video_id"])
    if info is None:
        return {**video, "rank": rank, "rank_change": None, "views_per_day_change": None, "trend": "new"}
    prev_rank, prev_vpd = info
    rank_change = prev_rank - rank  # 양수면 순위가 올랐다(숫자가 작아짐)
    return {**video, "rank": rank, "rank_change": rank_change,
            "views_per_day_change": video["views_per_day"] - prev_vpd,
            "trend": "up" if rank_change > 0 else "down" if rank_change < 0 else "same"}


def trending_videos(limit: int) -> dict:
    """Redis에서 trending 데이터를 읽는다. Redis 미설정·키 없음·만료(30일)·연결 실패는 전부 빈 목록
    (부가 정보라 검색·추천 같은 핵심 기능을 막지 않는 설계, 기존 '파일 없으면 빈 목록'과 동일한 성격)."""
    if not _redis_enabled():
        return {"fetched_at": None, "videos": []}
    import redis

    try:
        raw = _redis().get(KEY_DATA)
    except redis.RedisError:
        return {"fetched_at": None, "videos": []}
    if not raw:
        return {"fetched_at": None, "videos": []}
    data = json.loads(raw)
    if datetime.now(timezone.utc) - datetime.fromisoformat(data["fetched_at"]) >= KEEP:
        return {"fetched_at": None, "videos": []}
    try:
        history_text = _redis().get(KEY_HISTORY)
    except redis.RedisError:
        history_text = None
    prev = _previous_day_ranks(history_text)
    videos = [_with_trend(rank, v, prev) for rank, v in enumerate(data["videos"][:limit], start=1)]
    return {"fetched_at": data["fetched_at"], "videos": videos}
