from fastapi.testclient import TestClient

from common import auth as common_auth
from common import db, session
from common.config import get_settings
from services.auth import accounts
from services.auth.main import app

client = TestClient(app, base_url="https://testserver")  # Secure 쿠키는 https 요청에만 실려 간다
URL = "/api/v1"


class FakeDb:
    """member 테이블만 흉내 낸다 (UNIQUE: login_id, nickname)."""

    def __init__(self):
        self.members, self.next = {}, 1
        self.logins = []
        self.ingredients = {1: "소고기", 2: "돼지고기", 3: "새우"}
        self.excluded: dict[int, set[int]] = {}

    def run(self, statements):
        out = []
        for sql, args in statements:
            if sql.startswith("INSERT INTO member "):
                login, hashed, nick = args
                if any(m["login_id"] == login for m in self.members.values()):
                    raise db.DuplicateKey("uk_member_login")
                if any(m["nickname"] == nick for m in self.members.values()):
                    raise db.DuplicateKey("uk_member_nickname")
                self.members[self.next] = {"member_id": self.next, "login_id": login, "password_hash": hashed, "nickname": nick,
                                           "burner_count": 2, "is_admin": 0, "status": "ACTIVE",
                                           "taste_spicy": None, "taste_soup_vs_dry": None, "household_size": None}
                out.append((self.next, 1))
                self.next += 1
            elif sql.startswith("UPDATE member SET last_login_at"):
                self.logins.append(args[0])
                out.append((0, 1))
            elif sql.startswith("UPDATE member SET"):
                cols = [c.split("=")[0].strip() for c in sql.split("SET", 1)[1].split("WHERE")[0].split(",")]
                *values, member_id = args
                self.members[member_id].update(zip(cols, values))
                out.append((0, 1))
            elif sql.startswith("DELETE FROM member_excluded_ingredient"):
                self.excluded[args[0]] = set()
                out.append((0, 1))
            elif sql.startswith("INSERT INTO member_excluded_ingredient"):
                member_id = args[0]
                ids = args[1::2]
                self.excluded.setdefault(member_id, set()).update(ids)
                out.append((0, len(ids)))
        return out

    def query(self, sql, args=()):
        if "FROM ingredient WHERE ingredient_id IN" in sql:
            return [{"ingredient_id": i} for i in args if i in self.ingredients]
        if "FROM member_excluded_ingredient" in sql:
            return [{"ingredient_id": i, "name": self.ingredients[i]} for i in sorted(self.excluded.get(args[0], set()))]
        if "WHERE login_id" in sql:
            return [m for m in self.members.values() if m["login_id"] == args[0] and m["status"] == "ACTIVE"]
        if "WHERE member_id" in sql:
            return [m for m in self.members.values() if m["member_id"] == args[0] and m["status"] == "ACTIVE"]
        return []


def use_fake(monkeypatch):
    fake = FakeDb()
    monkeypatch.setattr(db, "run", fake.run)
    monkeypatch.setattr(db, "query", fake.query)
    monkeypatch.setattr(accounts, "hash_password", lambda p: "h:" + p)  # bcrypt는 느려서 테스트에서는 흉내
    monkeypatch.setattr(accounts, "verify_password", lambda p, h: h == "h:" + p)
    client.cookies.clear()
    return fake


SIGNUP = {"email": "Cook@Example.com", "password": "pass1234", "nickname": "요리왕"}


def test_signup_and_duplicates(monkeypatch):
    fake = use_fake(monkeypatch)
    res = client.post(f"{URL}/auth/signup", json=SIGNUP)
    assert res.status_code == 201 and res.json()["data"] == {"user_id": 1, "nickname": "요리왕"}
    assert fake.members[1]["login_id"] == "cook@example.com"  # 소문자로 저장
    assert "password" not in res.text and "hash" not in res.text
    again = client.post(f"{URL}/auth/signup", json={**SIGNUP, "email": "COOK@example.com", "nickname": "다른이름"})
    assert (again.status_code, again.json()["error"]["code"]) == (409, "EMAIL_EXISTS")
    nick = client.post(f"{URL}/auth/signup", json={**SIGNUP, "email": "b@example.com"})
    assert (nick.status_code, nick.json()["error"]["code"]) == (409, "NICKNAME_EXISTS")


def test_signup_validation():
    for patch in ({"email": "abc"}, {"email": "a@b"}, {"email": "x" * 50 + "@a.com"}, {"password": "short"},
                  {"password": "가" * 25}, {"nickname": "a"}, {"nickname": "가" * 21}, {"nickname": "  a "}):
        assert client.post(f"{URL}/auth/signup", json={**SIGNUP, **patch}).status_code == 422, patch


def test_login_me_logout_flow(monkeypatch):
    fake = use_fake(monkeypatch)
    client.post(f"{URL}/auth/signup", json=SIGNUP)
    assert client.get(f"{URL}/users/me").json()["error"]["code"] == "LOGIN_REQUIRED"
    login = client.post(f"{URL}/auth/login", json={"email": " COOK@example.com ", "password": "pass1234"})
    assert login.status_code == 200 and login.json()["data"] == {"user_id": 1, "nickname": "요리왕"}
    cookie = login.headers["set-cookie"].lower()
    assert "sid=" in cookie and "httponly" in cookie and "secure" in cookie and "samesite=lax" in cookie
    assert f"max-age={get_settings().session_ttl_sec}" in cookie
    assert fake.logins == [1]
    me = client.get(f"{URL}/users/me").json()["data"]
    assert me == {"user_id": 1, "email": "cook@example.com", "nickname": "요리왕",
                  "preferences": {"taste": {"spicy": None, "soup_vs_dry": None}, "excluded_ingredients": [],
                                   "household_size": None, "burners": 2}}
    out = client.post(f"{URL}/auth/logout")
    assert out.status_code == 204 and out.content == b""
    assert client.get(f"{URL}/users/me").status_code == 401  # 세션이 지워졌다
    assert client.post(f"{URL}/auth/logout").status_code == 401


def test_login_cookie_samesite_follows_setting(monkeypatch):
    use_fake(monkeypatch)
    get_settings.cache_clear()
    monkeypatch.setenv("COOKIE_SAMESITE", "none")
    get_settings.cache_clear()
    client.post(f"{URL}/auth/signup", json=SIGNUP)
    login = client.post(f"{URL}/auth/login", json={"email": "cook@example.com", "password": "pass1234"})
    cookie = login.headers["set-cookie"].lower()
    assert "samesite=none" in cookie
    get_settings.cache_clear()


def test_preferences_partial_update_and_errors(monkeypatch):
    use_fake(monkeypatch)
    client.post(f"{URL}/auth/signup", json=SIGNUP)
    client.post(f"{URL}/auth/login", json={"email": "cook@example.com", "password": "pass1234"})

    res = client.put(f"{URL}/users/me/preferences", json={"taste": {"spicy": 2}, "excluded_ingredient_ids": [1, 2]})
    data = res.json()["data"]
    assert res.status_code == 200
    assert data == {"taste": {"spicy": 2, "soup_vs_dry": None},
                     "excluded_ingredients": [{"ingredient_id": 1, "name": "소고기"}, {"ingredient_id": 2, "name": "돼지고기"}],
                     "household_size": None, "burners": 2}

    # 보내지 않은 필드는 그대로 유지, burners는 member.burner_count로 반영
    res2 = client.put(f"{URL}/users/me/preferences", json={"household_size": 3, "burners": 4})
    data2 = res2.json()["data"]
    assert data2 == {"taste": {"spicy": 2, "soup_vs_dry": None},
                      "excluded_ingredients": [{"ingredient_id": 1, "name": "소고기"}, {"ingredient_id": 2, "name": "돼지고기"}],
                      "household_size": 3, "burners": 4}

    # 빈 배열을 보내면 비운다
    res3 = client.put(f"{URL}/users/me/preferences", json={"excluded_ingredient_ids": []})
    assert res3.json()["data"]["excluded_ingredients"] == []

    bad_ingredient = client.put(f"{URL}/users/me/preferences", json={"excluded_ingredient_ids": [999]})
    assert bad_ingredient.json()["error"]["code"] == "INGREDIENT_NOT_FOUND"

    for body in ({"taste": {"spicy": 5}}, {"taste": {"soup_vs_dry": "x"}}, {"household_size": 0}, {"burners": 9}):
        assert client.put(f"{URL}/users/me/preferences", json=body).status_code == 422

    client.post(f"{URL}/auth/logout")
    assert client.put(f"{URL}/users/me/preferences", json={}).json()["error"]["code"] == "LOGIN_REQUIRED"


def test_login_failures_look_the_same(monkeypatch):
    use_fake(monkeypatch)
    client.post(f"{URL}/auth/signup", json=SIGNUP)
    wrong = client.post(f"{URL}/auth/login", json={"email": "cook@example.com", "password": "nope"})
    none = client.post(f"{URL}/auth/login", json={"email": "who@example.com", "password": "pass1234"})
    assert wrong.status_code == none.status_code == 401
    assert wrong.json() == none.json() and wrong.json()["error"]["code"] == "INVALID_CREDENTIALS"
    assert "set-cookie" not in wrong.headers


def test_withdrawn_member_session_is_rejected(monkeypatch):
    fake = use_fake(monkeypatch)
    client.post(f"{URL}/auth/signup", json=SIGNUP)
    client.post(f"{URL}/auth/login", json={"email": "cook@example.com", "password": "pass1234"})
    fake.members[1]["status"] = "WITHDRAWN"
    assert client.get(f"{URL}/users/me").status_code == 401


def test_session_expiry_and_forged_cookie(monkeypatch):
    use_fake(monkeypatch)
    client.cookies.set("sid", "forged")
    assert client.get(f"{URL}/users/me").status_code == 401
    sid = session.create(1)
    session._memory[sid] = (0, 1)  # 만료
    assert session.get(sid) is None


def test_real_bcrypt_roundtrip():
    hashed = accounts.hash_password("pass1234")
    assert hashed.startswith("$2") and "pass1234" not in hashed
    assert accounts.verify_password("pass1234", hashed) and not accounts.verify_password("pass1235", hashed)
    assert not accounts.verify_password("pass1234", None)


def test_sessions_in_redis(monkeypatch):
    class FakeRedis:
        def __init__(self):
            self.data, self.ttl = {}, {}

        def set(self, k, v, ex=None):
            self.data[k], self.ttl[k] = v, ex

        def get(self, k):
            return self.data.get(k)

        def delete(self, k):
            self.data.pop(k, None)

    fake = FakeRedis()
    monkeypatch.setattr(session, "_enabled", lambda: True)
    monkeypatch.setattr(session, "_redis", lambda: fake)
    sid = session.create(7)
    assert fake.data == {f"session:{sid}": "7"} and fake.ttl[f"session:{sid}"] == 7 * 24 * 3600
    assert session.get(sid) == 7 and session.get("없는sid") is None
    session.delete(sid)
    assert session.get(sid) is None
