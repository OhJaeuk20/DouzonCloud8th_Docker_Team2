"""조리 기록 저장. 타임라인은 timeline 서비스가 Redis에 둔 값(키 timeline:<id>)을 읽기만 한다 — 키 이름과 JSON 모양이 두 서비스의 약속이다."""
import json
from datetime import datetime, timedelta, timezone
from functools import lru_cache

from common import db
from common.config import get_settings
from common.errors import ApiError

KST = timezone(timedelta(hours=9))


def to_utc(t: datetime) -> datetime:
    """시간대 없는 시각은 한국 시각으로 보고, DB(UTC, 시간대 없는 DATETIME)에 넣을 값으로 바꾼다."""
    return (t if t.tzinfo else t.replace(tzinfo=KST)).astimezone(timezone.utc).replace(tzinfo=None)


def from_utc(t: datetime) -> str:
    return t.replace(tzinfo=timezone.utc).astimezone(KST).isoformat(timespec="seconds")


@lru_cache
def _redis():
    import redis

    s = get_settings()
    return redis.Redis(host=s.redis_host, port=s.redis_port, password=s.redis_password or None, decode_responses=True,
                       socket_connect_timeout=2, socket_timeout=3)


def load_timeline(timeline_id: str) -> dict:
    import redis

    if not get_settings().redis_host:
        raise ApiError(503, "STORE_UNAVAILABLE", "타임라인 저장소(Redis)가 설정되지 않았습니다")
    try:
        raw = _redis().get("timeline:" + timeline_id)
    except redis.RedisError:
        raise ApiError(503, "STORE_UNAVAILABLE", "타임라인 저장소(Redis)에 연결할 수 없습니다") from None
    if not raw:
        raise ApiError(404, "TIMELINE_NOT_FOUND", "타임라인이 없거나 만료되었습니다")
    return json.loads(raw)


def actual_seconds(timeline: dict) -> int | None:
    """시작부터 마지막으로 완료 보고한 단계까지의 시간(초). 시작 전이거나 완료한 단계가 없으면 None."""
    done = [i["completed_at"] for i in timeline.get("items", []) if i.get("completed_at")]
    if not timeline.get("started_at") or not done:
        return None
    start = datetime.fromisoformat(timeline["started_at"])
    end = max(datetime.fromisoformat(t) for t in done)
    return max(0, round((end - start).total_seconds()))


def create_meal(member_id: int, recipe_ids: list[int], ratings: dict[int, dict], cooked_at: datetime,
                timeline_id: str | None, actual_sec: int | None) -> int:
    known = {r["recipe_id"] for r in db.query(
        f"SELECT recipe_id FROM recipe WHERE recipe_id IN ({','.join(['%s'] * len(recipe_ids))})", tuple(recipe_ids))}
    unknown = [r for r in recipe_ids if r not in known]
    if unknown:
        raise ApiError(404, "RECIPE_NOT_FOUND", "레시피를 찾을 수 없습니다", {"recipe_ids": unknown})
    values = ",".join(["(%s, %s, %s, %s)"] * len(recipe_ids))
    args = tuple(x for rid in recipe_ids for x in (db.LAST_ID, rid, ratings.get(rid, {}).get("stars"), ratings.get(rid, {}).get("memo")))
    results = db.run([
        ("INSERT INTO meal (member_id, timeline_uuid, actual_sec, cooked_at) VALUES (%s, %s, %s, %s)",
         (member_id, timeline_id, actual_sec, to_utc(cooked_at))),
        (f"INSERT INTO meal_recipe (meal_id, recipe_id, stars, memo) VALUES {values}", args),
    ])
    return results[0][0]


def list_meals(member_id: int, start: datetime | None, end: datetime | None, page: int, size: int) -> tuple[list[dict], int]:
    where, args = ["m.member_id = %s"], [member_id]
    if start:
        where.append("m.cooked_at >= %s")
        args.append(to_utc(start))
    if end:
        where.append("m.cooked_at < %s")
        args.append(to_utc(end))
    cond = " AND ".join(where)
    total = db.query(f"SELECT COUNT(*) AS n FROM meal m WHERE {cond}", tuple(args))[0]["n"]
    meals = db.query(f"SELECT m.meal_id, m.cooked_at, m.actual_sec FROM meal m WHERE {cond} "
                     "ORDER BY m.cooked_at DESC, m.meal_id DESC LIMIT %s OFFSET %s", (*args, size, (page - 1) * size))
    if not meals:
        return [], total
    ids = [m["meal_id"] for m in meals]
    rows = db.query("SELECT mr.meal_id, mr.recipe_id, r.title, mr.stars, mr.memo FROM meal_recipe mr JOIN recipe r ON r.recipe_id = mr.recipe_id "
                    f"WHERE mr.meal_id IN ({','.join(['%s'] * len(ids))}) ORDER BY mr.meal_id, mr.recipe_id", tuple(ids))
    by_meal: dict[int, list] = {}
    for r in rows:
        by_meal.setdefault(r["meal_id"], []).append({"recipe_id": r["recipe_id"], "title": r["title"], "stars": r["stars"], "memo": r["memo"]})
    return [{"meal_id": m["meal_id"], "cooked_at": from_utc(m["cooked_at"]),
             "actual_min": None if m["actual_sec"] is None else round(m["actual_sec"] / 60, 1),
             "recipes": by_meal.get(m["meal_id"], [])} for m in meals], total
