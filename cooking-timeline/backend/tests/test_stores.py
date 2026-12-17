from fastapi.testclient import TestClient

from common import kakao
from common.errors import ApiError
from services.store.main import app

client = TestClient(app)
URL = "/api/v1/stores/nearby"

DOC = {"place_name": "이마트 역삼점", "category_name": "마트", "road_address_name": "서울 강남구 역삼로 1",
       "address_name": "서울 강남구 역삼동 1", "x": "127.123", "y": "37.456", "distance": "320",
       "phone": "02-1234-5678", "place_url": "http://place.map.kakao.com/1"}


def fake(calls, category=None, keyword=None):
    def _cat(code, x, y, radius, page, size):
        calls.append(("category", code, x, y, radius, page, size))
        return category if category is not None else {"documents": [DOC], "meta": {"pageable_count": 1}}

    def _kw(query, x, y, radius, page, size):
        calls.append(("keyword", query, x, y, radius, page, size))
        return keyword if keyword is not None else {"documents": [DOC], "meta": {"pageable_count": 1}}
    return _cat, _kw


def test_nearby_default_type_is_mart(monkeypatch):
    calls = []
    cat, kw = fake(calls)
    monkeypatch.setattr(kakao, "search_category", cat)
    monkeypatch.setattr(kakao, "search_keyword", kw)
    res = client.get(URL, params={"lat": 37.5, "lng": 127.0})
    body = res.json()
    assert res.status_code == 200
    assert body["data"][0] == {"name": "이마트 역삼점", "category": "마트", "address": "서울 강남구 역삼로 1",
                               "lat": 37.456, "lng": 127.123, "distance_m": 320, "phone": "02-1234-5678",
                               "place_url": "http://place.map.kakao.com/1"}
    assert body["page"] == {"page": 1, "size": 15, "total": 1}
    assert calls == [("category", "MT1", 127.0, 37.5, 1000, 1, 15)]  # x=lng, y=lat


def test_nearby_type_convenience_and_market(monkeypatch):
    calls = []
    cat, kw = fake(calls)
    monkeypatch.setattr(kakao, "search_category", cat)
    monkeypatch.setattr(kakao, "search_keyword", kw)
    client.get(URL, params={"lat": 37.5, "lng": 127.0, "type": "convenience", "radius": 500})
    client.get(URL, params={"lat": 37.5, "lng": 127.0, "type": "market", "size": 5})
    assert calls[0] == ("category", "CS2", 127.0, 37.5, 500, 1, 15)
    assert calls[1] == ("keyword", "전통시장", 127.0, 37.5, 1000, 1, 5)


def test_nearby_no_results_without_address_fallback(monkeypatch):
    calls = []
    doc_no_road = {**DOC, "road_address_name": ""}
    cat, kw = fake(calls, category={"documents": [doc_no_road], "meta": {"pageable_count": 1}})
    monkeypatch.setattr(kakao, "search_category", cat)
    res = client.get(URL, params={"lat": 37.5, "lng": 127.0})
    assert res.json()["data"][0]["address"] == "서울 강남구 역삼동 1"  # 도로명 없으면 지번으로


def test_nearby_invalid_coordinate():
    for params in ({"lat": 91, "lng": 127}, {"lat": 37, "lng": -181}):
        res = client.get(URL, params=params)
        assert res.status_code == 422 and res.json()["error"]["code"] == "INVALID_COORDINATE"


def test_nearby_validation():
    assert client.get(URL, params={"lat": 37.5}).status_code == 422  # lng 필수
    assert client.get(URL, params={"lat": 37.5, "lng": 127, "radius": 5001}).status_code == 422
    assert client.get(URL, params={"lat": 37.5, "lng": 127, "type": "x"}).status_code == 422


def test_nearby_kakao_key_missing(monkeypatch):
    from common.config import get_settings
    get_settings.cache_clear()
    monkeypatch.delenv("KAKAO_REST_API_KEY", raising=False)
    get_settings.cache_clear()
    res = client.get(URL, params={"lat": 37.5, "lng": 127.0})
    assert res.status_code == 503 and res.json()["error"]["code"] == "STORE_UNAVAILABLE"
    get_settings.cache_clear()


def test_nearby_kakao_unavailable(monkeypatch):
    def boom(*a, **kw):
        raise ApiError(502, "KAKAO_UNAVAILABLE", "카카오 API에 연결할 수 없습니다")
    monkeypatch.setattr(kakao, "search_category", boom)
    res = client.get(URL, params={"lat": 37.5, "lng": 127.0})
    assert res.status_code == 502 and res.json()["error"]["code"] == "KAKAO_UNAVAILABLE"
