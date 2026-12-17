"""레시피 조회 (MariaDB 읽기 전용). 목록은 is_active=1만 보여 주고, 상세는 is_active 값을 함께 내려 준다."""
import heapq
import math
import threading
import time
from typing import Literal

from common import db
from common.errors import ApiError

SORTS = {
    "popular": "r.views IS NULL, r.views DESC, r.recipe_id DESC",
    "new": "r.registered_at IS NULL, r.registered_at DESC, r.recipe_id DESC",
}
Difficulty = Literal["아무나", "초급", "중급", "고급", "신의경지"]


def _query(sql: str, args: tuple = ()) -> list[dict]:
    if not db.enabled():
        raise ApiError(503, "DB_UNAVAILABLE", "레시피 DB가 설정되지 않았습니다")
    return db.query(sql, args)


def _minutes(sec: int) -> int:
    return math.ceil(sec / 60) if sec > 0 else 0


def _iso(value) -> str | None:
    return value.isoformat(timespec="seconds") if value else None


def _summary(r: dict, categories: dict[int, list[str]]) -> dict:
    return {
        "recipe_id": r["recipe_id"], "title": r["title"], "image_url": r["image_url"], "servings": r["servings"],
        "cook_time_min": r["cook_time_min"], "difficulty": r["difficulty"], "views": r["views"],
        "registered_at": _iso(r["registered_at"]), "dish": r["dish_name"], "categories": categories.get(r["recipe_id"], []),
    }


def _categories(ids: list[int]) -> dict[int, list[str]]:
    if not ids:
        return {}
    rows = _query(f"SELECT recipe_id, category_name FROM recipe_category WHERE recipe_id IN ({','.join(['%s'] * len(ids))}) "
                  "ORDER BY category_name", tuple(ids))
    out: dict[int, list[str]] = {}
    for row in rows:
        out.setdefault(row["recipe_id"], []).append(row["category_name"])
    return out


def list_recipes(*, category: str | None, time_max: int | None, difficulty: str | None, include_ids: list[int],
                 exclude_ids: list[int], sort: str, page: int, size: int) -> tuple[list[dict], int]:
    where, args = ["r.is_active = 1"], []
    if category:
        where.append("EXISTS (SELECT 1 FROM recipe_category c WHERE c.recipe_id = r.recipe_id AND c.category_name = %s)")
        args.append(category)
    if time_max is not None:
        where.append("r.cook_time_min <= %s")  # 조리 시간 표기가 없는 글은 제외된다
        args.append(time_max)
    if difficulty:
        where.append("r.difficulty = %s")
        args.append(difficulty)
    for ids, exists in ((include_ids, "EXISTS"), (exclude_ids, "NOT EXISTS")):
        for ingredient_id in ids:
            where.append(f"{exists} (SELECT 1 FROM recipe_ingredient i WHERE i.recipe_id = r.recipe_id AND i.ingredient_id = %s)")
            args.append(ingredient_id)
    cond = " AND ".join(where)
    total = _query(f"SELECT COUNT(*) AS n FROM recipe r WHERE {cond}", tuple(args))[0]["n"]
    rows = _query("SELECT r.recipe_id, r.title, r.image_url, r.servings, r.cook_time_min, r.difficulty, r.views, r.registered_at, "
                  "d.name AS dish_name FROM recipe r LEFT JOIN dish d ON d.dish_id = r.dish_id WHERE "
                  f"{cond} ORDER BY {SORTS[sort]} LIMIT %s OFFSET %s", (*args, size, (page - 1) * size))
    cats = _categories([r["recipe_id"] for r in rows])
    return [_summary(r, cats) for r in rows], total


def get_detail(recipe_id: int) -> dict | None:
    found = _query("SELECT r.*, d.name AS dish_name FROM recipe r LEFT JOIN dish d ON d.dish_id = r.dish_id WHERE r.recipe_id = %s", (recipe_id,))
    if not found:
        return None
    r = found[0]
    ingredients = _query("SELECT ri.seq, ri.ingredient_id, i.name, ri.raw_name, ri.group_name, ri.amount_text, ri.amount_value, ri.unit, "
                         "ri.note FROM recipe_ingredient ri JOIN ingredient i ON i.ingredient_id = ri.ingredient_id "
                         "WHERE ri.recipe_id = %s ORDER BY ri.seq", (recipe_id,))
    steps = _query("SELECT s.step_no, s.description, s.image_url, s.active_sec, s.passive_sec, s.time_source, a.name AS action, a.appliance "
                   "FROM recipe_step s JOIN cook_action a ON a.action_id = s.action_id WHERE s.recipe_id = %s ORDER BY s.step_no", (recipe_id,))
    return {
        **_summary(r, _categories([recipe_id])), "intro": r["intro"], "is_active": bool(r["is_active"]),
        "source_url": f"https://www.10000recipe.com/recipe/{recipe_id}",
        "ingredients": [{
            "seq": i["seq"], "ingredient_id": i["ingredient_id"], "name": i["name"], "raw_name": i["raw_name"], "group": i["group_name"],
            "amount_text": i["amount_text"], "amount_value": float(i["amount_value"]) if i["amount_value"] is not None else None,
            "unit": i["unit"], "note": i["note"],
        } for i in ingredients],
        "steps": [{
            "no": s["step_no"], "text": s["description"], "image_url": s["image_url"], "action": s["action"],
            "kind": "wait" if s["passive_sec"] > 0 else "hands", "hands_min": _minutes(s["active_sec"]),
            "duration_min": max(_minutes(s["active_sec"]) + _minutes(s["passive_sec"]), 1),
            "appliance": None if s["appliance"] == "NONE" else s["appliance"],
            "duration_source": {"TEXT": "text", "MANUAL": "manual"}.get(s["time_source"], "estimate"),
        } for s in steps],
    }


def _like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def search_ingredients(q: str, size: int) -> list[dict]:
    """재료 자동완성. 순위: 이름 일치 < 이름 앞부분 일치 < 별칭 앞부분 일치 < 이름에 포함 < 별칭에 포함.
    같은 순위 안에서는 많은 레시피에 쓰이는 재료가 먼저. 같은 재료가 이름과 별칭으로 모두 걸리면 높은 순위 하나만 남긴다."""
    like = _like(q)
    rows = _query(
        "SELECT t.ingredient_id, t.name, t.matched_alias, t.rnk FROM ("
        " SELECT i.ingredient_id, i.name, NULL AS matched_alias, "
        "  CASE WHEN i.name = %s THEN 0 WHEN i.name LIKE %s THEN 1 ELSE 3 END AS rnk "
        " FROM ingredient i WHERE i.name LIKE %s "
        " UNION ALL "
        " SELECT i.ingredient_id, i.name, a.alias, CASE WHEN a.alias LIKE %s THEN 2 ELSE 4 END "
        " FROM ingredient_alias a JOIN ingredient i ON i.ingredient_id = a.ingredient_id WHERE a.alias LIKE %s"
        ") t",
        (q, like + "%", "%" + like + "%", like + "%", "%" + like + "%"))
    best: dict[int, dict] = {}
    for r in rows:
        cur = best.get(r["ingredient_id"])
        if cur is None or (r["rnk"], r["matched_alias"] or "") < (cur["rnk"], cur["matched_alias"] or ""):
            best[r["ingredient_id"]] = r
    # 사용 횟수(COUNT)는 비싸서(한 글자 입력이면 후보가 수천 개) 순위와 이름 길이로 먼저 추린 뒤 그 후보에만 센다
    pool = sorted(best.values(), key=lambda r: (r["rnk"], len(r["name"]), r["name"]))[:max(size * 6, 60)]
    if pool:
        uses = {r["ingredient_id"]: r["n"] for r in _query(
            f"SELECT ingredient_id, COUNT(*) AS n FROM recipe_ingredient WHERE ingredient_id IN ({','.join(['%s'] * len(pool))}) "
            "GROUP BY ingredient_id", tuple(r["ingredient_id"] for r in pool))}
        for r in pool:
            r["uses"] = uses.get(r["ingredient_id"], 0)
    ranked = sorted(pool, key=lambda r: (r["rnk"], -r["uses"], r["name"]))[:size]
    return [{"ingredient_id": r["ingredient_id"], "name": r["name"], "matched_alias": r["matched_alias"]} for r in ranked]


def missing_ingredients(recipe_ids: list[int], have: set[int]) -> dict:
    """선택한 레시피들의 필요 재료 - 가진 재료. 같은 재료는 한 줄로 합치고(양은 합산하지 않고 문자열 그대로 나열).
    기본 양념을 가진 것으로 가정하던 is_seasoning 로직은 제거됨(12-15, 사용자 결정): 모든 재료를 동등하게 본다."""
    marks = ",".join(["%s"] * len(recipe_ids))
    recipes = {r["recipe_id"]: r for r in _query(
        f"SELECT recipe_id, title, is_active FROM recipe WHERE recipe_id IN ({marks})", tuple(recipe_ids))}
    unknown = [rid for rid in recipe_ids if rid not in recipes]
    if unknown:
        raise ApiError(404, "RECIPE_NOT_FOUND", "레시피를 찾을 수 없습니다", {"recipe_ids": unknown})
    rows = _query("SELECT ri.recipe_id, ri.ingredient_id, i.name, ri.raw_name, ri.amount_text "
                  "FROM recipe_ingredient ri JOIN ingredient i ON i.ingredient_id = ri.ingredient_id "
                  f"WHERE ri.recipe_id IN ({marks}) ORDER BY ri.recipe_id, ri.seq", tuple(recipe_ids))

    need: dict[int, dict] = {}  # 재료 하나당 한 줄 (레시피 순서, 레시피 안 재료 순서 유지)
    for r in rows:
        item = need.setdefault(r["ingredient_id"], {"ingredient_id": r["ingredient_id"], "name": r["name"], "recipes": [], "amounts": []})
        if r["recipe_id"] not in item["recipes"]:
            item["recipes"].append(r["recipe_id"])
        item["amounts"].append({"recipe_id": r["recipe_id"], "raw_name": r["raw_name"], "amount_text": r["amount_text"]})

    missing, owned = [], 0
    for item in need.values():
        if item["ingredient_id"] in have:
            owned += 1
        else:
            missing.append(item)

    per_recipe = []
    for rid in recipe_ids:
        mine = {i["ingredient_id"] for i in need.values() if rid in i["recipes"]}
        gone = {m["ingredient_id"] for m in missing}
        per_recipe.append({"recipe_id": rid, "title": recipes[rid]["title"], "is_active": bool(recipes[rid]["is_active"]),
                           "required_count": len(mine), "missing_count": len(mine & gone)})
    return {
        "recipes": per_recipe, "missing": missing,
        "summary": {"required_count": len(need), "have_count": owned, "missing_count": len(missing)},
    }


_ING_NAMES_TTL_SEC = 1800
_ing_names_cache: dict = {"at": 0.0, "data": []}
_ing_names_lock = threading.Lock()


def ingredient_names() -> list[str]:
    """검색 문장에서 재료를 찾는 데 쓰는 재료 이름 사전. 긴 이름이 먼저 걸리게 길이 내림차순으로 둔다."""
    with _ing_names_lock:
        if time.time() - _ing_names_cache["at"] > _ING_NAMES_TTL_SEC or not _ing_names_cache["data"]:
            rows = _query("SELECT DISTINCT name FROM ingredient WHERE CHAR_LENGTH(name) >= 2", ())
            _ing_names_cache.update(at=time.time(), data=sorted((r["name"] for r in rows), key=len, reverse=True))
        return _ing_names_cache["data"]


_META_TTL_SEC = 1800
_meta_cache: dict = {"at": 0.0, "data": {}}
_meta_lock = threading.Lock()


def _recipe_meta() -> dict[int, tuple[int, int, int]]:
    """활성 레시피별 (필요 재료 수, 조회수(없으면 -1), 조리 시간(없으면 0)). 추천 계산을 DB에서 하면
    흔한 재료 하나만으로도 후보가 수만 개라 느려서 메모리에 두고 30분마다 새로 읽는다(수집은 하루 70건 안팎이라 충분)."""
    with _meta_lock:
        if time.time() - _meta_cache["at"] > _META_TTL_SEC or not _meta_cache["data"]:
            rows = _query(
                "SELECT r.recipe_id, COALESCE(r.views, -1) AS views, COALESCE(r.cook_time_min, 0) AS cook, COALESCE(x.n, 0) AS required "
                "FROM recipe r LEFT JOIN (SELECT ri.recipe_id, COUNT(DISTINCT ri.ingredient_id) AS n FROM recipe_ingredient ri "
                "GROUP BY ri.recipe_id) x "
                "ON x.recipe_id = r.recipe_id WHERE r.is_active = 1", ())
            _meta_cache.update(at=time.time(), data={r["recipe_id"]: (r["required"], r["views"], r["cook"]) for r in rows})
        return _meta_cache["data"]


def recommend_by_ingredients(have: list[int], max_missing: int, min_missing: int, time_max: int | None, size: int) -> list[dict]:
    """가진 재료로 만들 수 있는(부족 재료가 min_missing개 이상 max_missing개 이하) 레시피. 가진 재료가 하나도 안 쓰이는
    레시피는 뺀다. 기본 양념을 가진 것으로 가정하던 is_seasoning 로직은 제거됨(12-15, 사용자 결정): 모든 재료를 동등하게 센다.
    min_missing(12-15 추가, 재욱 피드백): 재료 몇 개만 있으면 부족 0개인 레시피가 너무 많아 상위를 다 차지하던 문제라,
    "거의 다 있는" 것만 보고 싶을 때 0개 완전 일치를 빼고 볼 수 있게 했다.
    정렬: 부족 적은 순 → 가진 재료를 많이 쓰는 순 → 조회수."""
    meta = _recipe_meta()
    marks = ",".join(["%s"] * len(have))
    got_rows = _query(  # 가진 재료가 쓰인 레시피별로, 그중 몇 개가 일치하는지
        "SELECT ri.recipe_id, COUNT(DISTINCT ri.ingredient_id) AS got FROM recipe_ingredient ri "
        f"WHERE ri.ingredient_id IN ({marks}) "
        "GROUP BY ri.recipe_id", tuple(have))
    ranked = []
    for r in got_rows:
        info = meta.get(r["recipe_id"])
        if info is None:  # 비활성이거나 캐시 이후에 들어온 레시피
            continue
        required, views, cook = max(info[0], r["got"]), info[1], info[2]
        missing = required - r["got"]
        if not min_missing <= missing <= max_missing or (time_max is not None and not 0 < cook <= time_max):
            continue
        ranked.append((missing, -r["got"], -views, -r["recipe_id"], r["recipe_id"], required, r["got"]))
    top = heapq.nsmallest(size, ranked)
    if not top:
        return []
    ids = [t[4] for t in top]
    id_marks = ",".join(["%s"] * len(ids))
    by_id = {r["recipe_id"]: r for r in _query(
        "SELECT r.recipe_id, r.title, r.image_url, r.servings, r.cook_time_min, r.difficulty, r.views, r.registered_at, "
        f"d.name AS dish_name FROM recipe r LEFT JOIN dish d ON d.dish_id = r.dish_id WHERE r.recipe_id IN ({id_marks})", tuple(ids))}
    cats = _categories(ids)
    absent = _query(
        "SELECT ri.recipe_id, ri.ingredient_id, i.name FROM recipe_ingredient ri "
        "JOIN ingredient i ON i.ingredient_id = ri.ingredient_id "
        f"WHERE ri.recipe_id IN ({id_marks}) AND ri.ingredient_id NOT IN ({marks}) ORDER BY ri.recipe_id, ri.seq", (*ids, *have))
    lost: dict[int, dict[int, str]] = {}
    for a in absent:
        lost.setdefault(a["recipe_id"], {})[a["ingredient_id"]] = a["name"]
    out = []
    for missing, _, _, _, rid, required, got in top:
        out.append({**_summary(by_id[rid], cats), "required_count": required, "matched_count": got, "missing_count": missing,
                    "match_ratio": round(got / required, 3),
                    "missing_ingredients": [{"ingredient_id": k, "name": v} for k, v in lost.get(rid, {}).items()]})
    return out
