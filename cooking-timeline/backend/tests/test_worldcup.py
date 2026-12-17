import pytest
from fastapi.testclient import TestClient

from common import auth as common_auth
from services.recipe import worldcup
from services.recipe.main import app

client = TestClient(app)
URL = "/api/v1/worldcup/games"


class FakeDb:
    def __init__(self, available=100):
        self.runs: list = []
        self.available = available

    def query(self, sql, args=()):
        if "FROM dish d JOIN recipe r" in sql:
            n = min(args[-1], self.available)
            return [{"dish_id": i, "name": f"요리{i}", "image_url": f"https://img.example/{i}.jpg"} for i in range(1, n + 1)]
        return []

    def run(self, statements):
        self.runs.append(statements)
        results = []
        for sql, _ in statements:
            results.append((101, 1) if "INSERT INTO worldcup_game" in sql else (0, 1))
        return results


@pytest.fixture
def fake(monkeypatch):
    f = FakeDb()
    monkeypatch.setattr(worldcup, "_query", f.query)
    monkeypatch.setattr(worldcup, "_run", f.run)
    monkeypatch.setattr(worldcup.random, "shuffle", lambda x: None)  # 대진 순서를 그대로 둬서 결과를 예측 가능하게
    return f


@pytest.fixture
def logged_in():
    app.dependency_overrides[common_auth.current_member_optional] = lambda: {"member_id": 5}
    yield
    app.dependency_overrides.clear()


def start(round_size=4):
    return client.post(URL, json={"round_size": round_size})


def test_invalid_round_size(fake):
    res = start(5)
    assert (res.status_code, res.json()["error"]["code"]) == (422, "INVALID_ROUND_SIZE")
    assert not fake.runs


def test_not_enough_dishes(monkeypatch):
    f = FakeDb(available=2)
    monkeypatch.setattr(worldcup, "_query", f.query)
    monkeypatch.setattr(worldcup, "_run", f.run)
    res = start(4)
    assert (res.status_code, res.json()["error"]["code"]) == (422, "NOT_ENOUGH_DISHES")
    assert res.json()["error"]["details"] == {"available": 2, "round_size": 4}


def test_default_round_size_is_16(fake):
    res = client.post(URL, json={})
    assert res.status_code == 201 and res.json()["data"]["round_size"] == 16
    res2 = client.post(URL)  # 본문 자체를 안 보내도 기본값
    assert res2.status_code == 201 and res2.json()["data"]["round_size"] == 16


def test_guest_game_records_null_member(fake):
    start()
    [(sql, args)] = fake.runs[0]
    assert "INSERT INTO worldcup_game" in sql and args == (None, 4)


def test_logged_in_game_records_member_id(fake, logged_in):
    start()
    [(_, args)] = fake.runs[0]
    assert args == (5, 4)


def test_full_bracket_flow(fake):
    res = start(4).json()["data"]
    game_id = res["game_id"]
    assert res == {
        "game_id": 101, "round_size": 4, "done": False, "progress": {"done": 0, "total": 3},
        "match": {"round_no": 4, "match_no": 1,
                  "left": {"dish_id": 1, "name": "요리1", "image_url": "https://img.example/1.jpg"},
                  "right": {"dish_id": 2, "name": "요리2", "image_url": "https://img.example/2.jpg"}},
    }

    r1 = client.post(f"{URL}/{game_id}/pick", json={"round_no": 4, "match_no": 1, "winner_dish_id": 1}).json()["data"]
    assert r1["done"] is False and r1["progress"] == {"done": 1, "total": 3}
    assert r1["match"] == {"round_no": 4, "match_no": 2,
                           "left": {"dish_id": 3, "name": "요리3", "image_url": "https://img.example/3.jpg"},
                           "right": {"dish_id": 4, "name": "요리4", "image_url": "https://img.example/4.jpg"}}
    [(sql, args)] = fake.runs[-1]
    assert "INSERT INTO worldcup_match" in sql and args == (game_id, 4, 1, 1, 2)

    r2 = client.post(f"{URL}/{game_id}/pick", json={"round_no": 4, "match_no": 2, "winner_dish_id": 3}).json()["data"]
    assert r2["done"] is False and r2["progress"] == {"done": 2, "total": 3}
    # 준결승(4강)을 이긴 두 요리끼리 결승(round_no=2)
    assert r2["match"] == {"round_no": 2, "match_no": 1,
                           "left": {"dish_id": 1, "name": "요리1", "image_url": "https://img.example/1.jpg"},
                           "right": {"dish_id": 3, "name": "요리3", "image_url": "https://img.example/3.jpg"}}

    r3 = client.post(f"{URL}/{game_id}/pick", json={"round_no": 2, "match_no": 1, "winner_dish_id": 3}).json()["data"]
    assert r3 == {"game_id": game_id, "round_size": 4, "done": True,
                  "champion": {"dish_id": 3, "name": "요리3", "image_url": "https://img.example/3.jpg"},
                  "progress": {"done": 3, "total": 3}}
    final_statements = fake.runs[-1]
    assert len(final_statements) == 2
    assert "INSERT INTO worldcup_match" in final_statements[0][0] and final_statements[0][1] == (game_id, 2, 1, 3, 1)
    assert "UPDATE worldcup_game SET finished_at" in final_statements[1][0] and final_statements[1][1] == (game_id,)

    status = client.get(f"{URL}/{game_id}").json()["data"]
    assert status["done"] is True and status["champion"]["dish_id"] == 3


def test_pick_wrong_current_match_is_conflict(fake):
    game_id = start(4).json()["data"]["game_id"]
    res = client.post(f"{URL}/{game_id}/pick", json={"round_no": 4, "match_no": 2, "winner_dish_id": 3})
    assert (res.status_code, res.json()["error"]["code"]) == (409, "MATCH_NOT_CURRENT")
    assert res.json()["error"]["details"] == {"expected": {"round_no": 4, "match_no": 1}}


def test_pick_invalid_winner(fake):
    game_id = start(4).json()["data"]["game_id"]
    res = client.post(f"{URL}/{game_id}/pick", json={"round_no": 4, "match_no": 1, "winner_dish_id": 999})
    assert (res.status_code, res.json()["error"]["code"]) == (422, "INVALID_WINNER")


def test_pick_after_finished_is_conflict(fake):
    game_id = start(4).json()["data"]["game_id"]
    client.post(f"{URL}/{game_id}/pick", json={"round_no": 4, "match_no": 1, "winner_dish_id": 1})
    client.post(f"{URL}/{game_id}/pick", json={"round_no": 4, "match_no": 2, "winner_dish_id": 3})
    client.post(f"{URL}/{game_id}/pick", json={"round_no": 2, "match_no": 1, "winner_dish_id": 3})
    res = client.post(f"{URL}/{game_id}/pick", json={"round_no": 2, "match_no": 1, "winner_dish_id": 3})
    assert (res.status_code, res.json()["error"]["code"]) == (409, "GAME_ALREADY_FINISHED")


def test_unknown_game_is_404(fake):
    assert client.get(f"{URL}/999999").json()["error"]["code"] == "GAME_NOT_FOUND"
    res = client.post(f"{URL}/999999/pick", json={"round_no": 4, "match_no": 1, "winner_dish_id": 1})
    assert (res.status_code, res.json()["error"]["code"]) == (404, "GAME_NOT_FOUND")


def test_dish_stats_passes_min_matches_and_min_recipes(monkeypatch):
    captured = {}

    def fake_query(sql, args=()):
        captured["args"] = args
        return [
            {"dish_id": 1, "name": "김치찌개", "wins": 7, "total": 10, "champion_count": 2},
            {"dish_id": 2, "name": "된장찌개", "wins": 3, "total": 5, "champion_count": 0},
        ]

    monkeypatch.setattr(worldcup, "_query", fake_query)
    res = client.get("/api/v1/worldcup/stats/dishes")
    assert res.status_code == 200
    data = res.json()["data"]
    assert data == [
        {"dish_id": 1, "name": "김치찌개", "champion_count": 2, "matches": 10, "wins": 7, "win_rate": 0.7},
        {"dish_id": 2, "name": "된장찌개", "champion_count": 0, "matches": 5, "wins": 3, "win_rate": 0.6},
    ]
    # SQL 자체에 "대결 5판 미만·레시피 3개 미만 제외" 조건이 들어가는지(실제 필터링은 DB가 하므로 인자로 확인)
    assert captured["args"] == (worldcup.MIN_RECIPES_PER_DISH, worldcup.MIN_MATCHES_FOR_STATS)
