from itertools import combinations

from fastapi.testclient import TestClient

from common import auth as common_auth
from services.timeline.classify import classify, parse_minutes
from services.timeline.main import app

client = TestClient(app)
URL = "/api/v1/timelines"


def overlaps(items):
    return any(a["start_min"] < b["end_min"] and b["start_min"] < a["end_min"] for a, b in combinations(items, 2))


def test_parse_minutes():
    assert parse_minutes("10분 담그세요") == 10
    assert parse_minutes("5~7분 끓여요") == 7
    assert parse_minutes("1시간 30분 재워요") == 90
    assert parse_minutes("30초 데치세요") == 1
    assert parse_minutes("2인분 기준 2분의 1만 넣어요") is None


def test_classify():
    assert classify("물을 붓고 20분 끓이세요") == {
        "kind": "wait", "heat": "stove", "duration_min": 20, "duration_source": "text"}
    assert classify("끓는 물에 30초 데치세요")["kind"] == "hands"
    assert classify("무를 써세요")["duration_source"] == "estimate"
    assert classify("오븐에 20분 구워요")["heat"] is None


def test_create_keeps_constraints():
    for burners in (1, 2, 4):
        res = client.post(URL, json={"recipe_ids": [1, 2, 3], "burners": burners})
        assert res.status_code == 201
        data = res.json()["data"]
        items = data["items"]
        assert len(items) == 14
        assert not overlaps([i for i in items if i["kind"] == "hands"])
        for n in range(1, burners + 1):
            assert not overlaps([i for i in items if i["burner"] == n])
        assert all(i["burner"] is None or i["burner"] <= burners for i in items)
        for rid in (1, 2, 3):
            steps = sorted((i for i in items if i["recipe_id"] == rid), key=lambda i: i["step_no"])
            assert all(a["end_min"] <= b["start_min"] for a, b in zip(steps, steps[1:]))
        assert data["total_min"] == max(i["end_min"] for i in items)
        assert data["saved_min"] == data["sequential_min"] - data["total_min"] > 0


def test_burners_defaults_to_2_when_logged_out():
    data = client.post(URL, json={"recipe_ids": [1, 2]}).json()["data"]
    assert data["burners"] == 2


def test_burners_defaults_to_member_preference_when_logged_in():
    """burners를 안 보내면 로그인 사용자는 member.burner_count를 쓴다(12-15 추가, 전에는 로그인해도 무조건 2였음)."""
    app.dependency_overrides[common_auth.current_member_optional] = lambda: {"member_id": 1, "burner_count": 3}
    try:
        data = client.post(URL, json={"recipe_ids": [1, 2]}).json()["data"]
    finally:
        app.dependency_overrides.clear()
    assert data["burners"] == 3


def test_explicit_burners_overrides_member_preference():
    app.dependency_overrides[common_auth.current_member_optional] = lambda: {"member_id": 1, "burner_count": 3}
    try:
        data = client.post(URL, json={"recipe_ids": [1, 2], "burners": 1}).json()["data"]
    finally:
        app.dependency_overrides.clear()
    assert data["burners"] == 1


def test_get_and_errors():
    tid = client.post(URL, json={"recipe_ids": [1, 2]}).json()["data"]["timeline_id"]
    assert client.get(f"{URL}/{tid}").json()["data"]["timeline_id"] == tid
    for body, status, code in [
        ({"recipe_ids": [999]}, 404, "RECIPE_NOT_FOUND"),
        ({"recipe_ids": [1, 2, 3, 4]}, 422, "TOO_MANY_RECIPES"),
        ({"recipe_ids": []}, 422, "VALIDATION_FAILED"),
        ({"recipe_ids": [1], "burners": 9}, 422, "VALIDATION_FAILED"),
    ]:
        res = client.post(URL, json=body)
        assert (res.status_code, res.json()["error"]["code"]) == (status, code)
    assert client.get(f"{URL}/none").json()["error"]["code"] == "TIMELINE_NOT_FOUND"


# ---- MariaDB 연동 (DB 없이 가짜 조회로 검증) ----
from common.errors import ApiError  # noqa: E402
from services.timeline import repository  # noqa: E402
from services.timeline.scheduler import schedule  # noqa: E402


def db_row(no, text, active, passive, appliance="NONE", source="TEXT"):
    return {"step_no": no, "description": text, "active_sec": active, "passive_sec": passive, "time_source": source,
            "appliance": appliance}


def test_build_db_recipe_converts_seconds_and_maps_fields():
    rec = repository.build_db_recipe({"recipe_id": 7, "title": "t", "is_active": 1}, [
        db_row(1, "썰기", 61, 0), db_row(2, "끓이기", 60, 600, "BURNER", "RULE"), db_row(3, "재우기", 0, 1800, "NONE", "MANUAL")])
    s = rec["steps"]
    assert (s[0]["hands_min"], s[0]["duration_min"], s[0]["appliance"], s[0]["duration_source"]) == (2, 2, None, "text")  # 61초는 올림
    assert (s[1]["hands_min"], s[1]["duration_min"], s[1]["appliance"], s[1]["duration_source"]) == (1, 11, "BURNER", "estimate")
    assert (s[2]["hands_min"], s[2]["duration_min"], s[2]["duration_source"]) == (0, 30, "manual")
    assert rec["active"] is True


def step(no, hands, wait=0, appliance=None):
    return {"no": no, "text": f"s{no}", "hands_min": hands, "duration_min": hands + wait, "appliance": appliance,
            "duration_source": "text"}


def test_hands_free_during_passive_but_burner_stays_busy():
    a = {"recipe_id": 1, "steps": [step(1, 1, 20, "BURNER")]}   # 손 1분 + 방치 20분, 화구 21분
    b = {"recipe_id": 2, "steps": [step(1, 5)]}                  # 손작업 5분
    plan = schedule([a, b], 1)
    items = {i["recipe_id"]: i for i in plan["items"]}
    assert items[2]["start_min"] < items[1]["end_min"]  # 방치 중에 다른 요리의 손작업을 한다
    # 화구가 1개일 때 화구 단계 2개는 겹치지 않는다
    c = {"recipe_id": 3, "steps": [step(1, 1, 10, "BURNER")]}
    plan = schedule([a, c], 1)
    x, y = sorted(plan["items"], key=lambda i: i["start_min"])
    assert x["end_min"] <= y["start_min"]


def test_buffer_min_delays_only_after_hands_steps():
    # 손작업(hands_min>0) 뒤에만 여유시간이 붙는다
    a = {"recipe_id": 1, "steps": [step(1, 3), step(2, 3)]}
    items = {i["step_no"]: i for i in schedule([a], 1, buffer_min=5)["items"]}
    assert (items[1]["start_min"], items[1]["end_min"]) == (0, 3)
    assert items[2]["start_min"] == 8  # 3 + 5(여유) = 8

    # 방치만 있는 단계(hands_min == 0) 뒤에는 여유시간이 붙지 않는다
    b = {"recipe_id": 2, "steps": [step(1, 0, wait=10), step(2, 3)]}
    items = {i["step_no"]: i for i in schedule([b], 1, buffer_min=5)["items"]}
    assert items[2]["start_min"] == 10  # 여유 없이 바로 이어짐

    assert schedule([a], 1, buffer_min=0)["items"][1]["start_min"] == 3  # 기본값 0이면 원래와 동일


def test_buffer_min_frees_resource_for_other_recipe():
    # 여유시간은 레시피 자신의 다음 단계만 늦추고, 기구/화구는 그 사이 다른 레시피가 쓸 수 있다
    a = {"recipe_id": 1, "steps": [step(1, 3, appliance="OVEN"), step(2, 3, appliance="OVEN")]}
    b = {"recipe_id": 2, "steps": [step(1, 2, appliance="OVEN")]}
    plan = schedule([a, b], 1, buffer_min=5)
    a_items = sorted((i for i in plan["items"] if i["recipe_id"] == 1), key=lambda i: i["start_min"])
    b_item = next(i for i in plan["items"] if i["recipe_id"] == 2)
    assert a_items[1]["start_min"] - a_items[0]["end_min"] == 5  # a의 두 단계 사이 여유 5분
    assert not (b_item["start_min"] < a_items[0]["end_min"] or a_items[0]["start_min"] < b_item["start_min"] < a_items[0]["end_min"])
    assert plan["total_min"] == a_items[1]["end_min"]  # b가 여유 구간 안에서 끝나 전체 시간은 늘지 않는다


def test_oven_is_single_and_burners_are_counted():
    ovens = [{"recipe_id": i, "steps": [step(1, 1, 30, "OVEN")]} for i in (1, 2)]
    p = sorted(schedule(ovens, 4)["items"], key=lambda i: i["start_min"])
    assert p[0]["end_min"] <= p[1]["start_min"]
    burners = [{"recipe_id": i, "steps": [step(1, 1, 30, "BURNER")]} for i in (1, 2)]
    items = schedule(burners, 2)["items"]
    assert {i["burner"] for i in items} == {1, 2} and max(i["end_min"] for i in items) == 32  # 화구 2개면 동시에(손작업 1분은 차례로라 32분)


def test_api_uses_db_and_rejects_inactive(monkeypatch):
    def fake_query(sql, args):
        rid = args[0]
        if "FROM recipe WHERE" in sql:
            return {1: [{"recipe_id": 1, "title": "정상", "is_active": 1}], 2: [{"recipe_id": 2, "title": "도시락", "is_active": 0}]}.get(rid, [])
        return [db_row(1, "손질하기", 120, 0), db_row(2, "끓이기", 60, 600, "BURNER")]

    monkeypatch.setattr(repository, "_db_enabled", lambda: True)
    monkeypatch.setattr(repository, "_query", fake_query)
    ok = client.post(URL, json={"recipe_ids": [1]})
    assert ok.status_code == 201 and ok.json()["data"]["total_min"] == 13
    for rid, status, code in [(2, 422, "RECIPE_UNAVAILABLE"), (99, 404, "RECIPE_NOT_FOUND")]:
        res = client.post(URL, json={"recipe_ids": [rid]})
        assert (res.status_code, res.json()["error"]["code"]) == (status, code)


def test_db_down_is_503(monkeypatch):
    def down(sql, args):
        raise ApiError(503, "DB_UNAVAILABLE", "x")

    monkeypatch.setattr(repository, "_db_enabled", lambda: True)
    monkeypatch.setattr(repository, "_query", down)
    res = client.post(URL, json={"recipe_ids": [1]})
    assert (res.status_code, res.json()["error"]["code"]) == (503, "DB_UNAVAILABLE")


# ---- Redis 저장 (가짜 Redis로 검증) ----
class FakeRedis:
    def __init__(self):
        self.data, self.ttl = {}, {}

    def set(self, key, value, ex=None):
        self.data[key], self.ttl[key] = value, ex

    def get(self, key):
        return self.data.get(key)


def test_timeline_is_stored_in_redis_with_ttl(monkeypatch):
    fake = FakeRedis()
    monkeypatch.setattr(repository, "_redis_enabled", lambda: True)
    monkeypatch.setattr(repository, "_redis", lambda: fake)
    tid = client.post(URL, json={"recipe_ids": [1, 2]}).json()["data"]["timeline_id"]
    assert list(fake.data) == [f"timeline:{tid}"] and fake.ttl[f"timeline:{tid}"] == 24 * 3600
    assert client.get(f"{URL}/{tid}").json()["data"]["timeline_id"] == tid  # 같은 저장소에서 다시 읽는다
    assert client.get(f"{URL}/없는번호").json()["error"]["code"] == "TIMELINE_NOT_FOUND"
    assert not repository._timelines.get(tid)  # 메모리에는 남기지 않는다


def test_redis_down_is_503(monkeypatch):
    import redis

    class Down:
        def set(self, *a, **k):
            raise redis.ConnectionError("down")

        get = set

    monkeypatch.setattr(repository, "_redis_enabled", lambda: True)
    monkeypatch.setattr(repository, "_redis", lambda: Down())
    res = client.post(URL, json={"recipe_ids": [1]})
    assert (res.status_code, res.json()["error"]["code"]) == (503, "STORE_UNAVAILABLE")
    assert client.get(f"{URL}/x").json()["error"]["code"] == "STORE_UNAVAILABLE"
