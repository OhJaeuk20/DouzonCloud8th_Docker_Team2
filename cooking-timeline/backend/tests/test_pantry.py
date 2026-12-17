from fastapi.testclient import TestClient

from common import db
from services.auth import accounts
from services.auth.main import app

client = TestClient(app, base_url="https://testserver")
URL = "/api/v1/users/me/pantry"
NAMES = {1: "양파", 2: "계란", 3: "대파"}


class FakeDb:
    def __init__(self):
        self.pantry: dict[int, set[int]] = {}
        self.statements = []

    def query(self, sql, args=()):
        if "FROM member_ingredient m" in sql:
            ids = sorted(self.pantry.get(args[0], set()), key=lambda i: NAMES[i])
            return [{"ingredient_id": i, "name": NAMES[i]} for i in ids]
        if "FROM ingredient WHERE ingredient_id IN" in sql:
            return [{"ingredient_id": i} for i in args if i in NAMES]
        if "WHERE login_id" in sql:
            return [{"member_id": 5, "password_hash": "h", "nickname": "닉"}]
        if "WHERE member_id" in sql:
            return [{"member_id": 5, "login_id": "a@b.com", "nickname": "닉", "burner_count": 2, "is_admin": 0}]
        return []

    def run(self, statements):
        self.statements.append(statements)
        for sql, args in statements:
            if sql.startswith("DELETE FROM member_ingredient"):
                self.pantry[args[0]] = set()
            elif sql.startswith("INSERT INTO member_ingredient"):
                for member_id, ingredient_id in zip(args[::2], args[1::2]):
                    self.pantry.setdefault(member_id, set()).add(ingredient_id)
        return [(0, 1)] * len(statements)


def login(monkeypatch):
    fake = FakeDb()
    monkeypatch.setattr(db, "query", fake.query)
    monkeypatch.setattr(db, "run", fake.run)
    monkeypatch.setattr(accounts, "verify_password", lambda p, h: True)
    client.cookies.clear()
    assert client.post("/api/v1/auth/login", json={"email": "a@b.com", "password": "x"}).status_code == 200
    return fake


def test_requires_login():
    client.cookies.clear()
    assert client.get(URL).json()["error"]["code"] == "LOGIN_REQUIRED"
    assert client.put(URL, json={"ingredient_ids": []}).status_code == 401


def test_put_replaces_whole_list(monkeypatch):
    fake = login(monkeypatch)
    assert client.get(URL).json()["data"] == {"items": []}
    res = client.put(URL, json={"ingredient_ids": [1, 2, 2, 3]})  # 중복은 한 번만
    assert res.status_code == 200
    assert [i["name"] for i in res.json()["data"]["items"]] == ["계란", "대파", "양파"]
    again = client.put(URL, json={"ingredient_ids": [3]}).json()["data"]["items"]
    assert again == [{"ingredient_id": 3, "name": "대파"}]  # 이전 목록은 사라지고 보낸 것만 남는다
    assert client.get(URL).json()["data"]["items"] == again
    assert client.put(URL, json={"ingredient_ids": []}).json()["data"] == {"items": []}  # 비우기
    saves = [st for st in fake.statements if "member_ingredient" in st[0][0]]
    assert len(saves) == 3 and all(st[0][0].startswith("DELETE") for st in saves)  # 지우고 넣기는 한 묶음(트랜잭션)


def test_put_rejects_unknown_ingredient_without_changing(monkeypatch):
    fake = login(monkeypatch)
    client.put(URL, json={"ingredient_ids": [1]})
    res = client.put(URL, json={"ingredient_ids": [2, 999, 998]})
    assert (res.status_code, res.json()["error"]["code"], res.json()["error"]["details"]) == (422, "INGREDIENT_NOT_FOUND", {"ingredient_ids": [999, 998]})
    assert fake.pantry[5] == {1}  # 실패하면 기존 냉장고 그대로


def test_put_validation(monkeypatch):
    login(monkeypatch)
    for body in ({}, {"ingredient_ids": ["a"]}, {"ingredient_ids": list(range(501))}):
        assert client.put(URL, json=body).status_code == 422
