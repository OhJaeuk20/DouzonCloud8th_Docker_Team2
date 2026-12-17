"""문장으로 메뉴(레시피) 추천. search.py의 문장 분석(situation·flavors·time_max·ingredients·avoid_ingredients)을
그대로 쓰고, 추천 결과에 '왜 추천했는지'(reasons)를 붙여서 돌려준다. '메뉴' 단위는 dish가 아니라 recipe 1건이다
(사용자 결정, 2026-12-14: dish 테이블 적재 상태를 아직 못 믿어서 레시피 기준이 더 단순하고 안전).
로그인했으면 안 먹는 재료(member_excluded_ingredient)를 뺀다. "빼고/없이/말고"처럼 문장 안에서 빼라고 한
재료도 같이 뺀다(12-14, 전에는 반대로 "넣고 싶은" 재료로 읽어서 1위로 추천되던 버그). 1인분 가격
(cost_per_serving)은 DB에 재료 가격이 없어 항상 null. image_url은 ES 문서의 _source에 그대로 들어있어
그대로 쓴다(12-16 확인, 예전엔 MariaDB를 따로 조회했었다)."""
from common import db, es

from . import search
from .search import FLAVORS, SITUATIONS


def _avoid_ingredients(member_id: int | None) -> list[str]:
    if not member_id:
        return []
    rows = db.query(
        "SELECT i.name FROM member_excluded_ingredient m JOIN ingredient i ON i.ingredient_id = m.ingredient_id "
        "WHERE m.member_id = %s", (member_id,))
    return [r["name"] for r in rows]


def _tags(q: str, parsed: dict) -> list[dict]:
    tags = []
    if parsed["situation"]:
        info = SITUATIONS[parsed["situation"]]
        keyword = next((k for k in info["keywords"] if k in q), info["label"])
        tags.append({"name": info["label"], "keyword": keyword})
    for code in parsed["flavors"]:
        info = FLAVORS[code]
        keyword = next((k for k in info["keywords"] if k in q), info["label"])
        tags.append({"name": info["label"], "keyword": keyword})
    tags += [{"name": name, "keyword": name} for name in parsed["ingredients"]]
    return tags


def _reasons(parsed: dict) -> list[str]:
    reasons = []
    if parsed["situation"]:
        reasons.append(f"{SITUATIONS[parsed['situation']]['label']}에 어울리는 메뉴")
    reasons += [f"{FLAVORS[code]['label']} 맛" for code in parsed["flavors"]]
    reasons += [f"'{name}' 들어감" for name in parsed["ingredients"]]
    return reasons[:3]


def _item(hit: dict, reasons: list[str]) -> dict:
    s = hit["_source"]
    return {"menu_id": s.get("recipe_id"), "name": s.get("title"), "image_url": s.get("image_url"),
            "dish_type": s.get("category"), "cook_min": s.get("cook_time_min"),
            "cost_per_serving": None, "reasons": reasons}


def recommend(q: str, member_id: int | None, limit: int, exclude_recipe_ids: list[int]) -> dict:
    parsed = search.parse(q)
    # 문장에서 빼라고 한 재료("돼지고기 빼고") + 회원이 평소에 안 먹는 재료를 합쳐서 뺀다
    avoid_names = list(dict.fromkeys(parsed["avoid_ingredients"] + _avoid_ingredients(member_id)))
    clean_q = search.clean_query(q, parsed["avoid_ingredients"])

    body = search.build_query(clean_q, parsed["time_max"], parsed["ingredients"], page=1, size=limit, strict=False,
                              avoid_ingredients=avoid_names)
    if exclude_recipe_ids:
        body["query"]["bool"].setdefault("must_not", []).append({"terms": {"recipe_id": exclude_recipe_ids}})

    result = es.search(search.INDEX, body)
    hits = search.filter_relevant(result["hits"]["hits"])
    reasons = _reasons(parsed)
    items = [_item(h, reasons) for h in hits]

    return {
        "title": f"'{q}'에 어울리는 메뉴",
        "personalized": bool(member_id),
        "analysis": {
            "tags": _tags(q, parsed),
            "want_menus": [],  # 메뉴 이름 인식은 아직 없음(사전 매칭 추가 과제)
            "want_ingredients": parsed["ingredients"],
            "avoid_ingredients": avoid_names,
            "avoid_tags": [],
            "recent_menus": [],  # 최근 먹은 메뉴 제외는 아직 없음(추가 과제)
        },
        "items": items,
    }
