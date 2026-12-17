from datetime import datetime

from fastapi.testclient import TestClient

from services.recipe import catalog
from services.recipe.main import app

client = TestClient(app)
ROW = {"recipe_id": 10, "title": "김치찌개", "image_url": "https://img.example/10.jpg", "servings": 2, "cook_time_min": 30,
       "difficulty": "아무나", "views": 5, "registered_at": datetime(2026, 1, 2, 3, 4, 5), "dish_name": "김치찌개"}


def fake(calls):
    def _q(sql, args=()):
        calls.append((sql, args))
        if "COUNT(*)" in sql:
            return [{"n": 41}]
        if "FROM recipe_category WHERE" in sql:
            return [{"recipe_id": 10, "category_name": "찌개"}]
        if "FROM recipe r LEFT JOIN dish d ON d.dish_id = r.dish_id WHERE r.recipe_id" in sql:
            return [{**ROW, "intro": "소개", "is_active": 0}] if args == (10,) else []
        if "FROM recipe_ingredient ri" in sql:
            return [{"seq": 1, "ingredient_id": 7, "name": "김치", "raw_name": "묵은지", "group_name": "재료", "amount_text": "1/2포기",
                     "amount_value": __import__("decimal").Decimal("0.5"), "unit": "포기", "note": None}]
        if "FROM recipe_step s" in sql:
            return [{"step_no": 1, "description": "썰기", "image_url": None, "active_sec": 90, "passive_sec": 0, "time_source": "RULE",
                     "action": "썰기", "appliance": "NONE"},
                    {"step_no": 2, "description": "끓이기", "image_url": None, "active_sec": 60, "passive_sec": 1200, "time_source": "TEXT",
                     "action": "끓이기", "appliance": "BURNER"}]
        return [ROW]
    return _q


def test_list_filters_and_page(monkeypatch):
    calls = []
    monkeypatch.setattr(catalog, "_query", fake(calls))
    res = client.get("/api/v1/recipes", params={"category": "찌개", "time_max": 30, "difficulty": "아무나", "sort": "new", "page": 2, "size": 5,
                                                "include_ingredient_ids": [1, 2], "exclude_ingredient_ids": [3]})
    body = res.json()
    assert res.status_code == 200 and body["page"] == {"page": 2, "size": 5, "total": 41}
    assert body["data"][0] == {"recipe_id": 10, "title": "김치찌개", "image_url": "https://img.example/10.jpg", "servings": 2,
                               "cook_time_min": 30, "difficulty": "아무나", "views": 5,
                               "registered_at": "2026-01-02T03:04:05", "dish": "김치찌개", "categories": ["찌개"]}
    sql, args = calls[1]
    assert "r.is_active = 1" in sql and sql.count("NOT EXISTS") == 1 and "ORDER BY r.registered_at IS NULL" in sql
    assert args == ("찌개", 30, "아무나", 1, 2, 3, 5, 5)  # 값은 모두 바인딩, LIMIT 5 OFFSET 5


def test_list_validation():
    for q in ("difficulty=왕", "size=51", "page=0", "sort=x", "time_max=0", "include_ingredient_ids=a"):
        assert client.get(f"/api/v1/recipes?{q}").status_code == 422


def test_detail(monkeypatch):
    monkeypatch.setattr(catalog, "_query", fake([]))
    data = client.get("/api/v1/recipes/10").json()["data"]
    assert data["is_active"] is False and data["source_url"].endswith("/recipe/10") and data["categories"] == ["찌개"]
    assert data["image_url"] == "https://img.example/10.jpg"
    assert data["ingredients"][0]["name"] == "김치" and data["ingredients"][0]["amount_value"] == 0.5
    a, b = data["steps"]
    assert (a["kind"], a["hands_min"], a["duration_min"], a["appliance"], a["duration_source"]) == ("hands", 2, 2, None, "estimate")
    assert (b["kind"], b["hands_min"], b["duration_min"], b["appliance"], b["duration_source"]) == ("wait", 1, 21, "BURNER", "text")
    res = client.get("/api/v1/recipes/99")
    assert (res.status_code, res.json()["error"]["code"]) == (404, "RECIPE_NOT_FOUND")


def test_db_not_configured_is_503():
    res = client.get("/api/v1/recipes")
    assert (res.status_code, res.json()["error"]["code"]) == (503, "DB_UNAVAILABLE")


def fake_ingredients(captured):
    def _q(sql, args=()):
        captured.append((sql, args))
        if "FROM recipe_ingredient WHERE" in sql:
            return [{"ingredient_id": 1, "n": 5}, {"ingredient_id": 2, "n": 900}, {"ingredient_id": 3, "n": 10}]
        return [  # 후보: 마늘(이름 앞부분), 다진마늘(별칭 앞부분 + 이름 포함으로 두 번), 마늘쫑
            {"ingredient_id": 1, "name": "마늘쫑", "matched_alias": None, "rnk": 1},
            {"ingredient_id": 2, "name": "마늘", "matched_alias": None, "rnk": 1},
            {"ingredient_id": 3, "name": "다진마늘", "matched_alias": "마늘다짐", "rnk": 2},
            {"ingredient_id": 3, "name": "다진마늘", "matched_alias": None, "rnk": 3},
        ]
    return _q


def test_ingredient_autocomplete_ranking_and_dedupe(monkeypatch):
    seen = []
    monkeypatch.setattr(catalog, "_query", fake_ingredients(seen))
    res = client.get("/api/v1/ingredients", params={"q": " 마늘 ", "size": 3})
    data = res.json()["data"]
    assert [d["name"] for d in data] == ["마늘", "마늘쫑", "다진마늘"]  # 같은 순위에서는 많이 쓰이는 재료 먼저
    assert data[2] == {"ingredient_id": 3, "name": "다진마늘", "matched_alias": "마늘다짐"}  # 중복은 높은 순위만
    assert seen[0][1][0] == "마늘" and seen[0][1][1] == "마늘%"


def test_ingredient_like_wildcards_are_escaped(monkeypatch):
    seen = []
    monkeypatch.setattr(catalog, "_query", fake_ingredients(seen))
    client.get("/api/v1/ingredients", params={"q": "100%_a"})
    assert seen[0][1][1] == "100\\%\\_a%"


def test_ingredient_validation():
    for params in ({}, {"q": ""}, {"q": "   "}, {"q": "a", "size": 0}, {"q": "a", "size": 51}):
        assert client.get("/api/v1/ingredients", params=params).status_code == 422


def fake_missing(rows):
    def _q(sql, args=()):
        if "FROM recipe WHERE" in sql:
            return [{"recipe_id": r, "title": f"요리{r}", "is_active": 1} for r in args if r != 99]
        return rows
    return _q


ROWS = [  # (레시피, 재료) 양파는 두 요리에 공통
    {"recipe_id": 1, "ingredient_id": 10, "name": "양파", "raw_name": "양파", "amount_text": "1/4개"},
    {"recipe_id": 1, "ingredient_id": 11, "name": "소금", "raw_name": "소금", "amount_text": "약간"},
    {"recipe_id": 1, "ingredient_id": 12, "name": "두부", "raw_name": "두부", "amount_text": "1모"},
    {"recipe_id": 2, "ingredient_id": 10, "name": "양파", "raw_name": "다진 양파", "amount_text": "1개"},
    {"recipe_id": 2, "ingredient_id": 13, "name": "고추장", "raw_name": "고추장", "amount_text": "1T"},
    {"recipe_id": 2, "ingredient_id": 14, "name": "대파", "raw_name": "대파", "amount_text": "1대"},
]
URL_M = "/api/v1/recipes/missing-ingredients"


def test_missing_merges_ingredients(monkeypatch):
    """is_seasoning 로직은 제거됨(12-15, 사용자 결정): 소금·고추장도 다른 재료와 동등하게 부족 목록에 들어간다."""
    monkeypatch.setattr(catalog, "_query", fake_missing(ROWS))
    data = client.post(URL_M, json={"recipe_ids": [1, 2, 2], "have": [12]}).json()["data"]
    assert data["summary"] == {"required_count": 5, "have_count": 1, "missing_count": 4}
    names = [m["name"] for m in data["missing"]]
    assert set(names) == {"양파", "소금", "고추장", "대파"}  # 두부만 가졌음
    onion = next(m for m in data["missing"] if m["name"] == "양파")
    assert onion["recipes"] == [1, 2] and [a["amount_text"] for a in onion["amounts"]] == ["1/4개", "1개"]  # 합산하지 않고 그대로
    assert "assumed" not in data
    assert [(r["recipe_id"], r["required_count"], r["missing_count"]) for r in data["recipes"]] == [(1, 3, 2), (2, 3, 3)]


def test_missing_errors(monkeypatch):
    monkeypatch.setattr(catalog, "_query", fake_missing(ROWS))
    res = client.post(URL_M, json={"recipe_ids": [99], "have": []})
    assert (res.status_code, res.json()["error"]["code"]) == (404, "RECIPE_NOT_FOUND")
    assert client.post(URL_M, json={"recipe_ids": [1, 2, 3, 4], "have": []}).json()["error"]["code"] == "TOO_MANY_RECIPES"
    for body in ({"recipe_ids": [], "have": []}, {"recipe_ids": [1]}, {"recipe_ids": [1], "have": ["a"]}):
        assert client.post(URL_M, json=body).status_code == 422


URL_R = "/api/v1/recommendations/by-ingredients"


def fake_recommend(captured=None):
    meta_rows = [  # (필요 수, 조회수, 시간): 1=2개 필요, 2=3개, 3=5개, 4=3개(시간 초과), 5=2개
        {"recipe_id": 1, "views": 10, "cook": 10, "required": 2}, {"recipe_id": 2, "views": 5, "cook": 10, "required": 3},
        {"recipe_id": 3, "views": 99, "cook": 20, "required": 5}, {"recipe_id": 4, "views": 1, "cook": 60, "required": 3},
        {"recipe_id": 5, "views": 7, "cook": 0, "required": 2}]

    def _q(sql, args=()):
        if captured is not None:
            captured.append(sql)
        if "WHERE r.is_active = 1" in sql and "COUNT(DISTINCT ri.ingredient_id) AS n" in sql:
            return meta_rows
        if "GROUP BY ri.recipe_id" in sql and "WHERE ri.ingredient_id IN" in sql:
            return [{"recipe_id": 1, "got": 2}, {"recipe_id": 2, "got": 2}, {"recipe_id": 3, "got": 2}, {"recipe_id": 4, "got": 3},
                    {"recipe_id": 5, "got": 1}, {"recipe_id": 77, "got": 1}]  # 77은 비활성(캐시에 없음)
        if "FROM recipe r LEFT JOIN dish d" in sql:
            return [{**ROW, "recipe_id": rid, "title": f"요리{rid}"} for rid in args]
        if "FROM recipe_category" in sql:
            return []
        if "NOT IN" in sql:
            return [{"recipe_id": 2, "ingredient_id": 9, "name": "당근"}, {"recipe_id": 5, "ingredient_id": 8, "name": "버섯"}]
        return []
    return _q


def reset_meta():
    catalog._meta_cache.update(at=0.0, data={})


def test_recommend_filters_and_ranks(monkeypatch):
    reset_meta()
    monkeypatch.setattr(catalog, "_query", fake_recommend())
    data = client.post(URL_R, json={"have": [1, 2, 3], "max_missing": 1}).json()["data"]
    # 1: 부족 0 / 4: 부족 0(시간 제한 없음) / 2: 부족 1 / 5: 부족 1 / 3: 부족 3(제외)
    assert [(d["recipe_id"], d["missing_count"]) for d in data] == [(4, 0), (1, 0), (2, 1), (5, 1)]  # 같은 부족이면 많이 쓰는 순, 그다음 조회수
    two = next(d for d in data if d["recipe_id"] == 2)
    assert two["match_ratio"] == 0.667 and two["required_count"] == 3 and two["matched_count"] == 2
    assert two["missing_ingredients"] == [{"ingredient_id": 9, "name": "당근"}]
    assert 77 not in [d["recipe_id"] for d in data]
    assert all(d["image_url"] == "https://img.example/10.jpg" for d in data)


def test_recommend_min_missing(monkeypatch):
    reset_meta()
    monkeypatch.setattr(catalog, "_query", fake_recommend())
    data = client.post(URL_R, json={"have": [1, 2, 3], "max_missing": 3, "min_missing": 1}).json()["data"]
    # 부족 0인 4·1은 빠지고, 1 이상인 2·5·3만 남는다
    assert [d["recipe_id"] for d in data] == [2, 5, 3]


def test_recommend_min_missing_over_max(monkeypatch):
    assert client.post(URL_R, json={"have": [1], "max_missing": 1, "min_missing": 2}).status_code == 422


def test_recommend_time_max_and_size(monkeypatch):
    reset_meta()
    monkeypatch.setattr(catalog, "_query", fake_recommend())
    data = client.post(URL_R, json={"have": [1], "max_missing": 3, "time_max": 15, "size": 2}).json()["data"]
    assert [d["recipe_id"] for d in data] == [1, 2]  # 4(60분)·5(시간 표기 없음)·3(20분)은 시간 조건에서 빠지고 size=2로 자름


def test_recommend_caches_meta(monkeypatch):
    reset_meta()
    seen = []
    monkeypatch.setattr(catalog, "_query", fake_recommend(seen))
    client.post(URL_R, json={"have": [1]})
    client.post(URL_R, json={"have": [1]})
    assert sum("AS n" in q for q in seen) == 1  # 필요 재료 수는 한 번만 읽는다


def test_recommend_validation():
    for body in ({}, {"have": []}, {"have": [1], "max_missing": 11}, {"have": [1], "size": 51}, {"have": [1], "time_max": 0}, {"have": ["a"]}):
        assert client.post(URL_R, json=body).status_code == 422
