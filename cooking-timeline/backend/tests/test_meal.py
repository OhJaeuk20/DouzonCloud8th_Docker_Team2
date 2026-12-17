from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from common import auth as common_auth
from common import db
from common.errors import ApiError
from services.meal import store
from services.meal.main import app

client = TestClient(app)
URL = "/api/v1/meals"
TID = "123e4567-e89b-12d3-a456-426614174000"


@pytest.fixture
def logged_in():
    app.dependency_overrides[common_auth.current_member] = lambda: {"member_id": 5}
    yield
    app.dependency_overrides.clear()


class FakeDb:
    def __init__(self):
        self.runs, self.meals = [], []

    def query(self, sql, args=()):
        if "SELECT recipe_id FROM recipe" in sql:
            return [{"recipe_id": r} for r in args if r < 900]
        if "COUNT(*)" in sql:
            self.count_sql, self.count_args = sql, args
            return [{"n": 41}]
        if "FROM meal m" in sql:
            return [{"meal_id": 9, "cooked_at": datetime(2026, 12, 10, 9, 0), "actual_sec": 3930}]
        if "FROM meal_recipe mr" in sql:
            return [{"meal_id": 9, "recipe_id": 1, "title": "김치찌개", "stars": 5, "memo": "맛있음"},
                    {"meal_id": 9, "recipe_id": 2, "title": "계란말이", "stars": None, "memo": None}]
        return []

    def run(self, statements):
        self.runs.append(statements)
        return [(77, 1), (0, 2)]


@pytest.fixture
def fake(monkeypatch):
    f = FakeDb()
    monkeypatch.setattr(db, "query", f.query)
    monkeypatch.setattr(db, "run", f.run)
    return f


def test_requires_login():
    assert client.post(URL, json={"recipe_ids": [1]}).status_code == 401
    assert client.get(URL).status_code == 401


def test_create_meal_with_ratings(logged_in, fake):
    res = client.post(URL, json={"recipe_ids": [1, 2, 2], "cooked_at": "2026-12-10T18:00:00+09:00",
                                 "ratings": [{"recipe_id": 1, "stars": 5, "memo": " 맛있음 "}]})
    assert res.status_code == 201 and res.json()["data"] == {"meal_id": 77}
    (meal_sql, meal_args), (rows_sql, rows_args) = fake.runs[0]
    assert meal_args == (5, None, None, datetime(2026, 12, 10, 9, 0))  # 한국 18:00 → UTC 09:00
    assert rows_sql.count("(%s, %s, %s, %s)") == 2  # 중복 제거 후 2개
    assert rows_args == (db.LAST_ID, 1, 5, "맛있음", db.LAST_ID, 2, None, None)


def test_rating_and_time_validation(logged_in, fake):
    base = {"recipe_ids": [1, 2]}
    cases = [
        ({"ratings": [{"recipe_id": 1, "stars": 0}]}, "INVALID_RATING"),
        ({"ratings": [{"recipe_id": 1, "stars": 6}]}, "INVALID_RATING"),
        ({"ratings": [{"recipe_id": 3, "stars": 3}]}, "INVALID_RATING"),  # 기록에 없는 레시피
        ({"ratings": [{"recipe_id": 1, "stars": 3, "memo": "가" * 201}]}, "INVALID_RATING"),
        ({"ratings": [{"recipe_id": 1, "stars": 3}, {"recipe_id": 1, "stars": 4}]}, "INVALID_RATING"),
        ({"cooked_at": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()}, "INVALID_COOKED_AT"),
        ({"recipe_ids": [1, 2, 3, 4, 5, 6]}, "TOO_MANY_RECIPES"),
    ]
    for patch, code in cases:
        res = client.post(URL, json={**base, **patch})
        assert (res.status_code, res.json()["error"]["code"]) == (422, code), patch
    for body in ({}, {"recipe_ids": []}, {"recipe_ids": [1], "timeline_id": "abc"}, {"recipe_ids": [1], "ratings": [{"recipe_id": 1}]}):
        assert client.post(URL, json=body).status_code == 422
    assert not fake.runs  # 검증에서 걸리면 아무것도 저장하지 않는다


def test_unknown_recipe_is_404(logged_in, fake):
    res = client.post(URL, json={"recipe_ids": [1, 999]})
    assert (res.status_code, res.json()["error"]["details"]) == (404, {"recipe_ids": [999]}) and not fake.runs


def test_timeline_gives_actual_time(logged_in, fake, monkeypatch):
    tl = {"started_at": "2026-12-10T18:00:00+09:00", "items": [
        {"key": "1-1", "completed_at": "2026-12-10T18:20:00+09:00"}, {"key": "1-2", "completed_at": "2026-12-10T19:05:30+09:00"},
        {"key": "1-3"}]}
    monkeypatch.setattr(store, "load_timeline", lambda tid: tl)
    client.post(URL, json={"recipe_ids": [1], "timeline_id": TID})
    assert fake.runs[0][0][1][1:3] == (TID, 3930)  # 18:00 → 19:05:30 = 65분 30초
    assert store.actual_seconds({"started_at": "2026-12-10T18:00:00+09:00", "items": [{"key": "a"}]}) is None
    assert store.actual_seconds({"items": []}) is None


def test_missing_timeline_is_404(logged_in, fake, monkeypatch):
    def gone(tid):
        raise ApiError(404, "TIMELINE_NOT_FOUND", "타임라인이 없거나 만료되었습니다")

    monkeypatch.setattr(store, "load_timeline", gone)
    res = client.post(URL, json={"recipe_ids": [1], "timeline_id": TID})
    assert (res.status_code, res.json()["error"]["code"]) == (404, "TIMELINE_NOT_FOUND") and not fake.runs


def test_list_meals(logged_in, fake):
    res = client.get(URL, params={"from": "2026-12-01", "to": "2026-12-10", "page": 2, "size": 5})
    body = res.json()
    assert body["page"] == {"page": 2, "size": 5, "total": 41}
    meal = body["data"][0]
    assert meal["cooked_at"] == "2026-12-10T18:00:00+09:00" and meal["actual_min"] == 65.5
    assert meal["recipes"][0] == {"recipe_id": 1, "title": "김치찌개", "stars": 5, "memo": "맛있음"}
    # 한국 12-01 0시 = UTC 11-30 15:00, 한국 12-10 끝(= 12-11 0시) = UTC 12-10 15:00
    assert fake.count_args == (5, datetime(2026, 11, 30, 15, 0), datetime(2026, 12, 10, 15, 0))
    assert client.get(URL, params={"from": "아님"}).status_code == 422


# ---- POST /timelines/{id}/feedback ----
FEEDBACK_URL = f"/api/v1/timelines/{TID}/feedback"


def test_feedback_requires_login():
    assert client.post(FEEDBACK_URL, json={"items": [{"item_key": "1-1", "actual_min": 5}]}).status_code == 401


def test_feedback_submits_only_sent_items(logged_in, fake, monkeypatch):
    tl = {"items": [{"key": "1-1", "recipe_id": 1, "step_no": 1}, {"key": "1-2", "recipe_id": 1, "step_no": 2}]}
    monkeypatch.setattr(store, "load_timeline", lambda tid: tl)
    res = client.post(FEEDBACK_URL, json={"items": [{"item_key": "1-1", "actual_min": 7}]})
    assert res.status_code == 204 and res.content == b""
    [(sql, args)] = fake.runs[0]
    assert "INSERT INTO step_feedback" in sql and args == (1, 1, 420, 5)  # 7분 -> 420초, member_id=5


def test_feedback_unknown_step_key(logged_in, fake, monkeypatch):
    monkeypatch.setattr(store, "load_timeline", lambda tid: {"items": [{"key": "1-1", "recipe_id": 1, "step_no": 1}]})
    res = client.post(FEEDBACK_URL, json={"items": [{"item_key": "9-9", "actual_min": 5}]})
    assert (res.status_code, res.json()["error"]["code"]) == (422, "UNKNOWN_STEP_KEY") and not fake.runs


def test_feedback_actual_min_range(logged_in, fake, monkeypatch):
    monkeypatch.setattr(store, "load_timeline", lambda tid: {"items": [{"key": "1-1", "recipe_id": 1, "step_no": 1}]})
    for bad in (0, -1, 601):
        res = client.post(FEEDBACK_URL, json={"items": [{"item_key": "1-1", "actual_min": bad}]})
        assert (res.status_code, res.json()["error"]["code"]) == (422, "INVALID_ACTUAL_MIN")
    assert not fake.runs


def test_feedback_missing_timeline_is_404(logged_in, fake, monkeypatch):
    def gone(tid):
        raise ApiError(404, "TIMELINE_NOT_FOUND", "타임라인이 없거나 만료되었습니다")

    monkeypatch.setattr(store, "load_timeline", gone)
    res = client.post(FEEDBACK_URL, json={"items": [{"item_key": "1-1", "actual_min": 5}]})
    assert (res.status_code, res.json()["error"]["code"]) == (404, "TIMELINE_NOT_FOUND") and not fake.runs


def test_feedback_requires_at_least_one_item(logged_in, fake):
    assert client.post(FEEDBACK_URL, json={"items": []}).status_code == 422
    assert client.post(FEEDBACK_URL, json={}).status_code == 422
