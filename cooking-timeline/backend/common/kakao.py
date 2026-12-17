"""카카오 로컬(장소 검색) REST API 호출. 명세 9장: 이 응답은 카카오 약관상 저장하지 않는다.
여기서도 캐시를 두지 않고 그대로 전달만 한다. 실패(타임아웃·5xx·호출 한도 초과)는 모두 502 KAKAO_UNAVAILABLE."""
import httpx

from .config import get_settings
from .errors import ApiError

BASE = "https://dapi.kakao.com/v2/local/search"


def enabled() -> bool:
    return bool(get_settings().kakao_rest_api_key)


def _get(path: str, params: dict) -> dict:
    s = get_settings()
    if not s.kakao_rest_api_key:
        raise ApiError(503, "STORE_UNAVAILABLE", "카카오 API 키가 설정되지 않았습니다")
    try:
        r = httpx.get(f"{BASE}/{path}", params=params, headers={"Authorization": f"KakaoAK {s.kakao_rest_api_key}"}, timeout=5)
    except httpx.HTTPError:
        raise ApiError(502, "KAKAO_UNAVAILABLE", "카카오 API에 연결할 수 없습니다") from None
    if r.status_code != 200:
        raise ApiError(502, "KAKAO_UNAVAILABLE", f"카카오 API 오류 (status {r.status_code})") from None
    return r.json()


def search_category(category_group_code: str, x: float, y: float, radius: int, page: int, size: int) -> dict:
    """x=경도, y=위도 (카카오 규칙)."""
    return _get("category.json", {"category_group_code": category_group_code, "x": x, "y": y, "radius": radius,
                                   "sort": "distance", "page": page, "size": size})


def search_keyword(query: str, x: float, y: float, radius: int, page: int, size: int) -> dict:
    return _get("keyword.json", {"query": query, "x": x, "y": y, "radius": radius,
                                 "sort": "distance", "page": page, "size": size})
