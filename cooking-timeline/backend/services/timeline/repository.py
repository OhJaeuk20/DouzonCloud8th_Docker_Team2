"""저장소. 레시피는 MARIADB_HOST가 있으면 MariaDB(읽기 전용), 없으면 샘플 JSON. 타임라인은 REDIS_HOST가 있으면 Redis, 없으면 메모리."""
import json
import math
import time
from functools import lru_cache
from pathlib import Path

from common import db
from common.config import get_settings
from common.errors import ApiError

from .classify import classify

SAMPLE = Path(__file__).parent / "sample" / "recipes.json"
TTL_SEC = 24 * 3600


@lru_cache
def _recipes() -> dict[int, dict]:
    rows = json.loads(SAMPLE.read_text(encoding="utf-8"))
    # 샘플은 문장만 갖는다. kind·heat·duration_min은 여기서 계산 (DB에서는 적재할 때 저장해 둘 값)
    return {r["recipe_id"]: {**r, "steps": [{"no": n, "text": t, **classify(t)} for n, t in enumerate(r["steps"], 1)]}
            for r in rows}


def _db_enabled() -> bool:
    return db.enabled()


def _query(sql: str, args: tuple) -> list[dict]:
    return db.query(sql, args)


def _minutes(sec: int) -> int:
    return math.ceil(sec / 60) if sec > 0 else 0


def build_db_recipe(recipe: dict, rows: list[dict]) -> dict:
    """recipe 1행 + recipe_step(cook_action 조인) 행들 → 스케줄러 입력.
    한 단계 = 손작업 active_sec → 방치 passive_sec. 기구(appliance)는 두 시간 내내 차지한다."""
    steps = []
    for r in rows:
        active, passive = _minutes(r["active_sec"]), _minutes(r["passive_sec"])
        steps.append({
            "no": r["step_no"], "text": r["description"], "hands_min": active, "duration_min": max(active + passive, 1),
            "appliance": None if r["appliance"] == "NONE" else r["appliance"],
            "duration_source": {"TEXT": "text", "MANUAL": "manual"}.get(r["time_source"], "estimate"),
        })
    return {"recipe_id": recipe["recipe_id"], "title": recipe["title"], "active": bool(recipe["is_active"]), "steps": steps}


def get_recipe(recipe_id: int) -> dict | None:
    if not _db_enabled():
        return _recipes().get(recipe_id)
    found = _query("SELECT recipe_id, title, is_active FROM recipe WHERE recipe_id = %s", (recipe_id,))
    if not found:
        return None
    rows = _query("SELECT s.step_no, s.description, s.active_sec, s.passive_sec, s.time_source, a.appliance "
                  "FROM recipe_step s JOIN cook_action a ON a.action_id = s.action_id "
                  "WHERE s.recipe_id = %s ORDER BY s.step_no", (recipe_id,))
    return build_db_recipe(found[0], rows)


# 타임라인 저장: REDIS_HOST가 있으면 Redis(키 timeline:<id>, 24시간 뒤 만료), 없으면 프로세스 메모리.
# 메모리는 재시작하면 사라지고 컨테이너 2개끼리 공유되지 않아서 시험용으로만 쓴다.
_timelines: dict[str, tuple[float, dict]] = {}
KEY_PREFIX = "timeline:"


def _redis_enabled() -> bool:
    return bool(get_settings().redis_host)


@lru_cache
def _redis():
    import redis  # 필요할 때만 import

    s = get_settings()
    return redis.Redis(host=s.redis_host, port=s.redis_port, password=s.redis_password or None, decode_responses=True,
                       socket_connect_timeout=2, socket_timeout=3)


def _redis_call(fn):
    import redis

    try:
        return fn(_redis())
    except redis.RedisError:
        raise ApiError(503, "STORE_UNAVAILABLE", "타임라인 저장소(Redis)에 연결할 수 없습니다") from None


def save_timeline(timeline: dict) -> None:
    if _redis_enabled():
        _redis_call(lambda r: r.set(KEY_PREFIX + timeline["timeline_id"], json.dumps(timeline, ensure_ascii=False), ex=TTL_SEC))
        return
    now = time.time()
    for key in [k for k, (exp, _) in _timelines.items() if exp <= now]:
        del _timelines[key]
    _timelines[timeline["timeline_id"]] = (now + TTL_SEC, timeline)


def get_timeline(timeline_id: str) -> dict | None:
    if _redis_enabled():
        raw = _redis_call(lambda r: r.get(KEY_PREFIX + timeline_id))
        return json.loads(raw) if raw else None
    exp, timeline = _timelines.get(timeline_id, (0, None))
    return timeline if exp > time.time() else None
