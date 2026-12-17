import json
from datetime import datetime, timezone

from fastapi.testclient import TestClient

from services.recipe import videos
from services.recipe.main import app

client = TestClient(app)


class FakeRedis:
    def __init__(self):
        self.data = {}

    def set(self, key, value, ex=None):
        self.data[key] = value

    def get(self, key):
        return self.data.get(key)


def test_trending_endpoint(monkeypatch):
    fake = FakeRedis()
    vids = [{"video_id": str(i), "views_per_day": 100} for i in range(5)]
    fake.set(videos.KEY_DATA, json.dumps({"fetched_at": datetime.now(timezone.utc).isoformat(), "videos": vids}))
    monkeypatch.setattr(videos, "_redis_enabled", lambda: True)
    monkeypatch.setattr(videos, "_redis", lambda: fake)
    assert len(client.get("/api/v1/videos/trending?limit=3").json()["data"]["videos"]) == 3

    fake.data.pop(videos.KEY_DATA)  # 키 없음 -> 빈 목록
    assert client.get("/api/v1/videos/trending").json()["data"] == {"fetched_at": None, "videos": []}
    assert client.get("/api/v1/videos/trending?limit=0").status_code in (400, 422)


def test_trending_empty_when_redis_not_configured(monkeypatch):
    monkeypatch.setattr(videos, "_redis_enabled", lambda: False)
    assert client.get("/api/v1/videos/trending").json()["data"] == {"fetched_at": None, "videos": []}


def test_trending_shows_rank_change_from_history(monkeypatch):
    """어제 대비 순위·일일 조회수 변화를 배지로 내려준다(12-15, 히스토리 추이를 전용 API 없이 가볍게)."""
    fake = FakeRedis()
    vids = [{"video_id": "a", "views_per_day": 150}, {"video_id": "b", "views_per_day": 80},
            {"video_id": "new1", "views_per_day": 50}]
    fake.set(videos.KEY_DATA, json.dumps({"fetched_at": datetime.now(timezone.utc).isoformat(), "videos": vids}))

    rows = [
        {"date": "2026-12-15", "video_id": "a", "rank": 1, "views_per_day": 150},  # 오늘자(=trending 데이터와 같은 날)
        {"date": "2026-12-14", "video_id": "a", "rank": 3, "views_per_day": 100},  # a: 3위→1위, 조회수 +50
        {"date": "2026-12-14", "video_id": "b", "rank": 2, "views_per_day": 90},   # b: 2위→2위(동률), 조회수 -10
        {"date": "2026-12-13", "video_id": "a", "rank": 5, "views_per_day": 10},   # 더 옛날 날짜는 안 쓰임
    ]
    fake.set(videos.KEY_HISTORY, "\n".join(json.dumps(r) for r in rows) + "\n")

    monkeypatch.setattr(videos, "_redis_enabled", lambda: True)
    monkeypatch.setattr(videos, "_redis", lambda: fake)
    data = client.get("/api/v1/videos/trending").json()["data"]["videos"]

    a, b, new1 = data
    assert a["rank"] == 1 and a["rank_change"] == 2 and a["views_per_day_change"] == 50 and a["trend"] == "up"
    assert b["rank"] == 2 and b["rank_change"] == 0 and b["views_per_day_change"] == -10 and b["trend"] == "same"
    assert new1["rank"] == 3 and new1["rank_change"] is None and new1["trend"] == "new"
