"""요리 월드컵(dish 이미지 비교 게임, 확장 API). 진행 상태는 REDIS_HOST가 있으면 Redis(키 worldcup:<id>, 2시간 만료),
없으면 프로세스 메모리. 대결 결과는 매 선택마다 worldcup_match에 남기고, 결승이 끝나면 worldcup_game.finished_at도 채운다.
image_url은 대표 레시피(rep_recipe_id)의 recipe.image_url을 그대로 쓴다(12-15, 백필 이후 추가)."""
import json
import random
import time
from functools import lru_cache

from common import db
from common.config import get_settings
from common.errors import ApiError

ROUND_SIZES = (4, 8, 16, 32)
TTL_SEC = 2 * 3600
KEY_PREFIX = "worldcup:"

_games: dict[str, tuple[float, dict]] = {}


def _query(sql: str, args: tuple = ()) -> list[dict]:
    if not db.enabled():
        raise ApiError(503, "DB_UNAVAILABLE", "월드컵 DB가 설정되지 않았습니다")
    return db.query(sql, args)


def _run(statements: list[tuple[str, tuple]]) -> list[tuple[int, int]]:
    if not db.enabled():
        raise ApiError(503, "DB_UNAVAILABLE", "월드컵 DB가 설정되지 않았습니다")
    return db.run(statements)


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
        raise ApiError(503, "STORE_UNAVAILABLE", "월드컵 저장소(Redis)에 연결할 수 없습니다") from None


def _save(game_id: int, state: dict) -> None:
    if _redis_enabled():
        _redis_call(lambda r: r.set(KEY_PREFIX + str(game_id), json.dumps(state, ensure_ascii=False), ex=TTL_SEC))
        return
    now = time.time()
    for key in [k for k, (exp, _) in _games.items() if exp <= now]:
        del _games[key]
    _games[str(game_id)] = (now + TTL_SEC, state)


def _load(game_id: int) -> dict:
    if _redis_enabled():
        raw = _redis_call(lambda r: r.get(KEY_PREFIX + str(game_id)))
        state = json.loads(raw) if raw else None
    else:
        exp, state = _games.get(str(game_id), (0, None))
        state = state if exp > time.time() else None
    if state is None:
        raise ApiError(404, "GAME_NOT_FOUND", "게임을 찾을 수 없거나 만료되었습니다")
    return state


MIN_RECIPES_PER_DISH = 3  # 레시피가 적은 dish는 제목에서 요리 이름이 잘못 잘린 경우가 많아 후보에서 뺀다(12-15, 재욱 요청)


def _pick_dishes(round_size: int) -> list[dict]:
    rows = _query(
        "SELECT d.dish_id, d.name, r.image_url FROM dish d JOIN recipe r ON r.recipe_id = d.rep_recipe_id "
        "JOIN (SELECT dish_id, COUNT(*) AS cnt FROM recipe WHERE is_active = 1 GROUP BY dish_id "
        "HAVING COUNT(*) >= %s) c ON c.dish_id = d.dish_id "
        "WHERE r.is_active = 1 ORDER BY RAND() LIMIT %s", (MIN_RECIPES_PER_DISH, round_size))
    if len(rows) < round_size:
        raise ApiError(422, "NOT_ENOUGH_DISHES", "대결을 만들 요리가 부족합니다", {"available": len(rows), "round_size": round_size})
    return [{"dish_id": r["dish_id"], "name": r["name"], "image_url": r["image_url"]} for r in rows]


def _pair(dishes: list[dict], round_no: int) -> list[dict]:
    return [{"round_no": round_no, "match_no": i // 2 + 1, "left": dishes[i], "right": dishes[i + 1]}
            for i in range(0, len(dishes), 2)]


def _public_match(m: dict) -> dict:
    return {"round_no": m["round_no"], "match_no": m["match_no"], "left": m["left"], "right": m["right"]}


def _result(state: dict) -> dict:
    base = {"game_id": state["game_id"], "round_size": state["round_size"],
            "progress": {"done": state["done"], "total": state["total"]}}
    if state["finished"]:
        return {**base, "done": True, "champion": state["champion"]}
    return {**base, "done": False, "match": _public_match(state["queue"][0])}


def start_game(member_id: int | None, round_size: int) -> dict:
    if round_size not in ROUND_SIZES:
        raise ApiError(422, "INVALID_ROUND_SIZE", "round_size는 4, 8, 16, 32 중 하나여야 합니다")
    dishes = _pick_dishes(round_size)
    random.shuffle(dishes)
    game_id = _run([("INSERT INTO worldcup_game (member_id, round_size) VALUES (%s, %s)", (member_id, round_size))])[0][0]
    state = {"game_id": game_id, "round_size": round_size, "round_no": round_size,
              "queue": _pair(dishes, round_size), "winners": [], "done": 0, "total": round_size - 1,
              "finished": False, "champion": None}
    _save(game_id, state)
    return _result(state)


def get_game(game_id: int) -> dict:
    return _result(_load(game_id))


def pick(game_id: int, round_no: int, match_no: int, winner_dish_id: int) -> dict:
    state = _load(game_id)
    if state["finished"]:
        raise ApiError(409, "GAME_ALREADY_FINISHED", "이미 끝난 게임입니다")
    current = state["queue"][0]
    if current["round_no"] != round_no or current["match_no"] != match_no:
        raise ApiError(409, "MATCH_NOT_CURRENT", "지금 진행할 대결이 아닙니다",
                       {"expected": {"round_no": current["round_no"], "match_no": current["match_no"]}})
    left, right = current["left"], current["right"]
    if winner_dish_id == left["dish_id"]:
        winner, loser = left, right
    elif winner_dish_id == right["dish_id"]:
        winner, loser = right, left
    else:
        raise ApiError(422, "INVALID_WINNER", "winner_dish_id가 이 대결의 요리가 아닙니다")

    state["queue"].pop(0)
    state["winners"].append(winner)
    state["done"] += 1

    statements = [("INSERT INTO worldcup_match (game_id, round_no, match_no, winner_dish_id, loser_dish_id) VALUES (%s, %s, %s, %s, %s)",
                  (game_id, round_no, match_no, winner["dish_id"], loser["dish_id"]))]
    if not state["queue"]:
        if round_no == 2:  # 결승 끝: 대결 기록과 종료 시각을 한 트랜잭션으로
            state["finished"] = True
            state["champion"] = winner
            statements.append(("UPDATE worldcup_game SET finished_at = UTC_TIMESTAMP() WHERE game_id = %s", (game_id,)))
        else:
            next_round_no = round_no // 2
            state["round_no"] = next_round_no
            state["queue"] = _pair(state["winners"], next_round_no)
            state["winners"] = []
    _run(statements)
    _save(game_id, state)
    return _result(state)


MIN_MATCHES_FOR_STATS = 5  # 대결 수가 너무 적으면 승률이 왜곡되므로(1판 이기면 100%) 이 미만인 요리는 통계에서 뺀다(12-15, 재욱 요청)


def dish_stats() -> list[dict]:
    """요리별 우승 횟수·승률(12-15 추가). 후보 제외 규칙(MIN_RECIPES_PER_DISH)과 같은 기준으로 레시피가
    적어 이름이 이상할 수 있는 dish는 통계에서도 뺀다(실제로 비트절임 dish_id=311이 대결 5판으로 바로 이 기준에
    걸릴 뻔한 것을 확인함). champion_dish_id는 DB 담당자가 만든 v_worldcup_game 뷰(결승 승자)를 그대로 쓴다."""
    rows = _query(
        "SELECT d.dish_id, d.name, m.wins, m.total, COALESCE(c.champion_count, 0) AS champion_count "
        "FROM dish d "
        "JOIN (SELECT dish_id, SUM(win) AS wins, COUNT(*) AS total FROM ("
        "  SELECT winner_dish_id AS dish_id, 1 AS win FROM worldcup_match "
        "  UNION ALL SELECT loser_dish_id AS dish_id, 0 AS win FROM worldcup_match"
        ") t GROUP BY dish_id) m ON m.dish_id = d.dish_id "
        "JOIN (SELECT dish_id, COUNT(*) AS cnt FROM recipe WHERE is_active = 1 GROUP BY dish_id "
        "  HAVING COUNT(*) >= %s) rc ON rc.dish_id = d.dish_id "
        "LEFT JOIN (SELECT champion_dish_id, COUNT(*) AS champion_count FROM v_worldcup_game "
        "  WHERE finished_at IS NOT NULL GROUP BY champion_dish_id) c ON c.champion_dish_id = d.dish_id "
        "WHERE m.total >= %s "
        "ORDER BY champion_count DESC, wins / total DESC",
        (MIN_RECIPES_PER_DISH, MIN_MATCHES_FOR_STATS))
    return [{"dish_id": r["dish_id"], "name": r["name"], "champion_count": r["champion_count"],
             "matches": r["total"], "wins": r["wins"], "win_rate": round(r["wins"] / r["total"], 3)} for r in rows]
