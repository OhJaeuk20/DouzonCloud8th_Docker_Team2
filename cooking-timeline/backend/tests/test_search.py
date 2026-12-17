from fastapi.testclient import TestClient

from common import auth as common_auth
from common import db, es
from services.recipe import catalog, search
from services.recipe.main import app

client = TestClient(app)
URL = "/api/v1/search/recipes"
SELECTIONS_URL = "/api/v1/search/selections"

NAMES = ["대파", "파", "돼지고기", "마늘", "두부"]


def hit(recipe_id, title, score=1.0, category="찌개", cook_time_min=20, difficulty="아무나", views=100, image_url=None):
    return {"_score": score, "_source": {"recipe_id": recipe_id, "title": title, "category": category,
                                         "cook_time_min": cook_time_min, "difficulty_text": difficulty, "views": views,
                                         "image_url": image_url}}


def fake_es(calls):
    def _search(index, body):
        calls.append((index, body))
        return {"hits": {"total": {"value": 2}, "hits": [hit(1, "김치찌개"), hit(2, "된장찌개")]}}
    return _search


def test_search_basic(monkeypatch):
    monkeypatch.setattr(catalog, "ingredient_names", lambda: NAMES)
    calls = []
    monkeypatch.setattr(es, "search", fake_es(calls))
    res = client.get(URL, params={"q": "야식으로 10분 안에 되는 대파 요리", "page": 1, "size": 5})
    body = res.json()
    assert res.status_code == 200
    assert body["page"] == {"page": 1, "size": 5, "total": 2}
    assert body["data"][0] == {"recipe_id": 1, "title": "김치찌개", "image_url": None, "category": "찌개", "cook_time_min": 20,
                               "difficulty": "아무나", "views": 100, "score": 1.0}
    assert body["parsed"] == {"situation": "night_snack", "flavors": [], "time_max": 10, "ingredients": ["대파"],
                              "avoid_ingredients": [], "exact_match": True}
    assert "search_id" in body and len(body["search_id"]) == 36
    assert len(calls) == 1  # 1차(strict) 질의에서 결과가 있었으니 느슨한 질의를 다시 하지 않는다

    index, sent = calls[0]
    assert index == "yorijori.recipes"
    assert sent["from"] == 0 and sent["size"] == 5 and sent["track_total_hits"] is True
    assert sent["query"]["bool"]["filter"] == [{"range": {"cook_time_min": {"lte": 10}}}]
    assert sent["query"]["bool"]["should"] == [{"match": {"ingredients.name": {"query": "대파", "analyzer": "yorijori_nori", "boost": 2}}}]
    mm = sent["query"]["bool"]["must"][0]["multi_match"]
    assert mm["query"] == "야식으로 10분 안에 되는 대파 요리" and mm["operator"] == "and" and mm["type"] == "cross_fields"


def test_search_falls_back_to_loose_when_strict_finds_nothing(monkeypatch):
    monkeypatch.setattr(catalog, "ingredient_names", lambda: [])
    calls = []

    def _search(index, body):
        calls.append((index, body))
        if len(calls) == 1:
            return {"hits": {"total": {"value": 0}, "hits": []}}
        return {"hits": {"total": {"value": 3}, "hits": [hit(9, "매콤 찌개")]}}

    monkeypatch.setattr(es, "search", _search)
    res = client.get(URL, params={"q": "야식으로 10분 안에 되는 매콤한 것"})
    body = res.json()
    assert len(calls) == 2  # strict가 0건이라 loose로 한 번 더 찾았다
    assert calls[0][1]["query"]["bool"]["must"][0]["multi_match"]["operator"] == "and"
    assert "operator" not in calls[1][1]["query"]["bool"]["must"][0]["multi_match"]
    assert body["page"]["total"] == 3 and body["data"][0]["title"] == "매콤 찌개"
    assert body["parsed"]["exact_match"] is False


def test_search_ingredient_overlap_picks_longer_first(monkeypatch):
    monkeypatch.setattr(catalog, "ingredient_names", lambda: NAMES)
    assert search.parse("대파랑 두부 넣은 찌개")["ingredients"] == ["대파", "두부"]  # "파"가 "대파" 자리에서 다시 걸리지 않는다


def test_search_negation_moves_ingredient_to_avoid(monkeypatch):
    monkeypatch.setattr(catalog, "ingredient_names", lambda: NAMES)
    p = search.parse("돼지고기 빼고 찌개")
    assert p["ingredients"] == [] and p["avoid_ingredients"] == ["돼지고기"]  # "넣고 싶은" 게 아니라 "빼고 싶은" 재료

    monkeypatch.setattr(catalog, "ingredient_names", lambda: NAMES + ["새우"])
    p2 = search.parse("새우 없이 만드는 법")
    assert p2["avoid_ingredients"] == ["새우"]

    p3 = search.parse("대파랑 두부 넣은 찌개")  # 부정 표현이 없으면 그대로 ingredients
    assert p3["ingredients"] == ["대파", "두부"] and p3["avoid_ingredients"] == []


def test_search_flavors(monkeypatch):
    monkeypatch.setattr(catalog, "ingredient_names", lambda: [])
    assert search.parse("얼큰한 찌개")["flavors"] == ["spicy"]
    assert search.parse("담백하고 시원한 국")["flavors"] == ["mild", "light"]
    assert search.parse("그냥 찌개")["flavors"] == []


def test_search_clean_query_strips_negation_phrase():
    """"빼고"라는 말 자체가 전혀 관련 없는 글(소금 "빼는" 법 등)을 끌어올리지 않도록 통째로 지운다."""
    assert search.clean_query("돼지고기 빼고 찌개", ["돼지고기"]) == "  찌개"
    assert search.clean_query("새우 없이 만드는 법", ["새우"]) == "  만드는 법"
    assert search.clean_query("대파랑 두부 넣은 찌개", []) == "대파랑 두부 넣은 찌개"  # 뺄 게 없으면 그대로


def test_build_query_loose_requires_most_terms():
    """느슨한(strict=False) 질의는 입력 단어 중 하나만 우연히 맞은 글이 끌려오지 않게 minimum_should_match를 둔다."""
    strict = search.build_query("갈비탕해물육수", None, [], page=1, size=5, strict=True)
    loose = search.build_query("갈비탕해물육수", None, [], page=1, size=5, strict=False)
    assert "minimum_should_match" not in strict["query"]["bool"]["must"][0]["multi_match"]
    assert loose["query"]["bool"]["must"][0]["multi_match"]["minimum_should_match"] == "60%"


def test_build_query_source_includes_image_url():
    """_source에서 image_url이 빠지면 ES 문서에 값이 있어도 응답엔 항상 null로 나간다(12-16에 실제로 겪은 버그)."""
    body = search.build_query("찌개", None, [], page=1, size=5, strict=True)
    assert "image_url" in body["_source"]


def test_filter_relevant_drops_low_score_hits():
    """1등 점수의 절반 미만인 결과는 자른다(12-15, 재욱 피드백: "갈비탕해물육수" 4건 중 진짜 그 재료가 든 건 1건뿐)."""
    hits = [{"_score": 53.0}, {"_score": 46.8}, {"_score": 36.1}, {"_score": 22.3}]
    kept = search.filter_relevant(hits)
    assert [h["_score"] for h in kept] == [53.0, 46.8, 36.1]  # 22.3은 53의 절반(26.5) 미만이라 빠진다


def test_filter_relevant_empty_or_zero_score():
    assert search.filter_relevant([]) == []
    assert search.filter_relevant([{"_score": 0}, {"_score": 0}]) == [{"_score": 0}, {"_score": 0}]


def test_search_drops_low_score_results(monkeypatch):
    monkeypatch.setattr(catalog, "ingredient_names", lambda: [])
    calls = []

    def _search(index, body):
        calls.append((index, body))
        return {"hits": {"total": {"value": 4}, "hits": [
            hit(1, "A", score=53.0), hit(2, "B", score=46.8), hit(3, "C", score=36.1), hit(4, "D", score=22.3)]}}

    monkeypatch.setattr(es, "search", _search)
    res = client.get(URL, params={"q": "갈비탕해물육수"})
    body = res.json()
    assert [d["recipe_id"] for d in body["data"]] == [1, 2, 3]  # 4(22.3)만 빠짐, page.total은 ES 원래 값 그대로
    assert body["page"]["total"] == 4


def test_search_uses_es_image_url(monkeypatch):
    """image_url은 ES 문서의 _source에 그대로 들어있어 그대로 쓴다(12-16). 없는 문서는 null."""
    monkeypatch.setattr(catalog, "ingredient_names", lambda: [])

    def _search(index, body):
        return {"hits": {"total": {"value": 2}, "hits": [
            hit(1, "김치찌개", image_url="https://img.example/1.jpg"), hit(2, "된장찌개")]}}

    monkeypatch.setattr(es, "search", _search)
    res = client.get(URL, params={"q": "찌개"})
    body = res.json()
    assert body["data"][0]["image_url"] == "https://img.example/1.jpg"
    assert body["data"][1]["image_url"] is None


def test_build_query_avoid_ingredients_adds_must_not():
    body = search.build_query("찌개", None, [], page=1, size=5, strict=False, avoid_ingredients=["돼지고기", "새우"])
    assert body["query"]["bool"]["must_not"] == [
        {"multi_match": {"query": "돼지고기", "fields": ["ingredients.name", "title"], "analyzer": "yorijori_nori"}},
        {"multi_match": {"query": "새우", "fields": ["ingredients.name", "title"], "analyzer": "yorijori_nori"}},
    ]


def test_search_time_max_param_overrides_text(monkeypatch):
    monkeypatch.setattr(catalog, "ingredient_names", lambda: [])
    calls = []
    monkeypatch.setattr(es, "search", fake_es(calls))
    res = client.get(URL, params={"q": "20분 안에 되는 국", "time_max": 5})
    assert res.json()["parsed"]["time_max"] == 5  # 문장에서는 20을 읽었지만 파라미터가 우선
    assert len(calls) == 1  # fake_es는 결과가 있다고 응답하므로 느슨한 재질의는 없다
    assert calls[0][1]["query"]["bool"]["filter"] == [{"range": {"cook_time_min": {"lte": 5}}}]


def test_search_no_time_no_filter(monkeypatch):
    monkeypatch.setattr(catalog, "ingredient_names", lambda: [])
    calls = []
    monkeypatch.setattr(es, "search", fake_es(calls))
    client.get(URL, params={"q": "매콤한 찌개"})
    assert "filter" not in calls[0][1]["query"]["bool"]
    assert "should" not in calls[0][1]["query"]["bool"]


def test_search_hour_and_minute():
    assert search._parse_time("1시간 30분 안에") == 90
    assert search._parse_time("2시간 걸려도 돼") == 120
    assert search._parse_time("10분이면 충분") == 10
    assert search._parse_time("매콤한 찌개") is None


def test_search_validation():
    assert client.get(URL, params={"q": "a"}).status_code == 422  # 2자 미만
    assert client.get(URL, params={"q": "a" * 101}).status_code == 422
    assert client.get(URL).status_code == 422  # q 필수


def test_search_es_unavailable(monkeypatch):
    monkeypatch.setattr(catalog, "ingredient_names", lambda: [])
    from common.errors import ApiError

    def boom(index, body):
        raise ApiError(503, "SEARCH_UNAVAILABLE", "검색 서비스에 연결할 수 없습니다")

    monkeypatch.setattr(es, "search", boom)
    res = client.get(URL, params={"q": "매콤한 찌개"})
    assert res.status_code == 503 and res.json()["error"]["code"] == "SEARCH_UNAVAILABLE"


SID = "11111111-1111-1111-1111-111111111111"


def test_selection_records_without_login(monkeypatch):
    runs = []
    monkeypatch.setattr(db, "query", lambda sql, args=(): [{"recipe_id": args[0]}] if args[0] < 900 else [])
    monkeypatch.setattr(db, "run", lambda statements: runs.append(statements) or [(0, 1)])
    res = client.post(SELECTIONS_URL, json={"search_id": SID, "recipe_id": 1})
    assert res.status_code == 204 and res.content == b""
    [(sql, args)] = runs[0]
    assert "INSERT INTO search_selection" in sql and args == (SID, 1, None)  # 로그인 안 했으면 member_id는 null


def test_selection_records_member_id_when_logged_in(monkeypatch):
    runs = []
    monkeypatch.setattr(db, "query", lambda sql, args=(): [{"recipe_id": args[0]}])
    monkeypatch.setattr(db, "run", lambda statements: runs.append(statements) or [(0, 1)])
    app.dependency_overrides[common_auth.current_member_optional] = lambda: {"member_id": 5}
    try:
        client.post(SELECTIONS_URL, json={"search_id": SID, "recipe_id": 1})
    finally:
        app.dependency_overrides.clear()
    assert runs[0][0][1] == (SID, 1, 5)


def test_selection_unknown_recipe_is_404(monkeypatch):
    monkeypatch.setattr(db, "query", lambda sql, args=(): [])
    runs = []
    monkeypatch.setattr(db, "run", lambda statements: runs.append(statements))
    res = client.post(SELECTIONS_URL, json={"search_id": SID, "recipe_id": 999})
    assert (res.status_code, res.json()["error"]["code"]) == (404, "RECIPE_NOT_FOUND") and not runs


def test_selection_validation():
    assert client.post(SELECTIONS_URL, json={"search_id": SID}).status_code == 422  # recipe_id 필수
    assert client.post(SELECTIONS_URL, json={"recipe_id": 1}).status_code == 422  # search_id 필수
    assert client.post(SELECTIONS_URL, json={"search_id": "", "recipe_id": 1}).status_code == 422


def test_situations():
    res = client.get("/api/v1/situations")
    body = res.json()
    assert res.status_code == 200
    assert body["data"][0] == {"code": "night_snack", "label": "야식", "description": "늦은 밤에 간단히 먹을 만한 메뉴"}
    assert [s["code"] for s in body["data"]] == [
        "night_snack", "hangover", "guest", "lunchbox", "quick",
        "snack", "diet", "anju", "nutrition", "holiday",
    ]
    assert all(set(s.keys()) == {"code", "label", "description"} for s in body["data"])


RECOMMEND_URL = "/api/v1/recommendations/by-sentence"


def test_recommend_by_sentence_basic(monkeypatch):
    monkeypatch.setattr(catalog, "ingredient_names", lambda: NAMES)
    calls = []
    monkeypatch.setattr(es, "search", fake_es(calls))
    res = client.get(RECOMMEND_URL, params={"q": "야식으로 10분 안에 되는 대파 요리"})
    body = res.json()["data"]
    assert res.status_code == 200
    assert body["personalized"] is False
    assert body["analysis"]["tags"] == [{"name": "야식", "keyword": "야식"}, {"name": "대파", "keyword": "대파"}]
    assert body["analysis"]["want_ingredients"] == ["대파"]
    assert body["analysis"]["avoid_ingredients"] == []
    assert body["items"][0] == {"menu_id": 1, "name": "김치찌개", "image_url": None, "dish_type": "찌개",
                                 "cook_min": 20, "cost_per_serving": None,
                                 "reasons": ["야식에 어울리는 메뉴", "'대파' 들어감"]}
    sent = calls[0][1]
    assert sent["size"] == 6  # limit 기본값
    assert "must_not" not in sent["query"]["bool"]  # 로그인 안 했고 exclude도 없음


def test_recommend_by_sentence_uses_es_image_url(monkeypatch):
    """image_url도 검색과 같이 ES 문서의 _source 값을 그대로 쓴다(12-16)."""
    monkeypatch.setattr(catalog, "ingredient_names", lambda: [])

    def _search(index, body):
        return {"hits": {"total": {"value": 2}, "hits": [
            hit(1, "김치찌개", image_url="https://img.example/1.jpg"), hit(2, "된장찌개")]}}

    monkeypatch.setattr(es, "search", _search)
    res = client.get(RECOMMEND_URL, params={"q": "찌개"})
    body = res.json()["data"]
    assert body["items"][0]["image_url"] == "https://img.example/1.jpg"
    assert body["items"][1]["image_url"] is None


def test_recommend_by_sentence_excludes_avoided_ingredients_and_shown_items(monkeypatch):
    monkeypatch.setattr(catalog, "ingredient_names", lambda: [])
    calls = []
    monkeypatch.setattr(es, "search", fake_es(calls))
    monkeypatch.setattr(db, "query", lambda sql, args=(): [{"name": "새우"}, {"name": "땅콩"}])
    app.dependency_overrides[common_auth.current_member_optional] = lambda: {"member_id": 5}
    try:
        res = client.get(RECOMMEND_URL, params={"q": "매콤한 찌개", "limit": 3, "exclude_recipe_ids": [9, 9, 10]})
    finally:
        app.dependency_overrides.clear()
    body = res.json()["data"]
    assert body["personalized"] is True
    assert body["analysis"]["avoid_ingredients"] == ["새우", "땅콩"]
    sent = calls[0][1]
    assert sent["size"] == 3
    must_not = sent["query"]["bool"]["must_not"]
    assert {"multi_match": {"query": "새우", "fields": ["ingredients.name", "title"], "analyzer": "yorijori_nori"}} in must_not
    assert {"multi_match": {"query": "땅콩", "fields": ["ingredients.name", "title"], "analyzer": "yorijori_nori"}} in must_not
    assert {"terms": {"recipe_id": [9, 10]}} in must_not  # 중복 제거됨


def test_recommend_by_sentence_negation_excludes_instead_of_boosting(monkeypatch):
    """"돼지고기 빼고 찌개"가 돼지고기를 넣고 싶은 재료로 읽혀 1위로 추천되던 버그 재발 방지(12-14)."""
    monkeypatch.setattr(catalog, "ingredient_names", lambda: NAMES)
    calls = []
    monkeypatch.setattr(es, "search", fake_es(calls))
    res = client.get(RECOMMEND_URL, params={"q": "돼지고기 빼고 찌개"})
    body = res.json()["data"]
    assert body["analysis"]["want_ingredients"] == []  # 넣고 싶은 재료로는 안 잡힘
    assert body["analysis"]["avoid_ingredients"] == ["돼지고기"]
    sent = calls[0][1]
    assert "should" not in sent["query"]["bool"]  # 더 이상 돼지고기를 가중치로 끌어올리지 않는다
    assert {"multi_match": {"query": "돼지고기", "fields": ["ingredients.name", "title"], "analyzer": "yorijori_nori"}} in sent["query"]["bool"]["must_not"]


def test_recommend_by_sentence_flavor_tags(monkeypatch):
    monkeypatch.setattr(catalog, "ingredient_names", lambda: [])
    calls = []
    monkeypatch.setattr(es, "search", fake_es(calls))
    res = client.get(RECOMMEND_URL, params={"q": "얼큰한 거"})
    body = res.json()["data"]
    assert body["analysis"]["tags"] == [{"name": "매콤한", "keyword": "얼큰"}]
    assert body["items"][0]["reasons"] == ["매콤한 맛"]


def test_recommend_by_sentence_validation():
    assert client.get(RECOMMEND_URL, params={"q": "a"}).status_code == 422  # 2자 미만
    assert client.get(RECOMMEND_URL).status_code == 422  # q 필수
    assert client.get(RECOMMEND_URL, params={"q": "찌개", "limit": 21}).status_code == 422  # limit 상한 20
