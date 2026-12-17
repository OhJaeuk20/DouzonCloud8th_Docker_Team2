"""Elasticsearch 검색 (httpx, 요청마다 연결). ES_CA_CERT를 주면 자체 서명 인증서를 그 파일로 검증한다.
연결 실패·인증 실패·4xx/5xx는 모두 503 SEARCH_UNAVAILABLE로 감싼다 (명세 10장: 의존 서비스 장애는 그 서비스만 503)."""
import httpx

from .config import get_settings
from .errors import ApiError


def enabled() -> bool:
    return bool(get_settings().es_url)


def search(index: str, body: dict) -> dict:
    s = get_settings()
    if not s.es_url:
        raise ApiError(503, "SEARCH_UNAVAILABLE", "검색 서비스가 설정되지 않았습니다")
    auth = (s.es_user, s.es_password) if s.es_user else None
    try:
        r = httpx.post(f"{s.es_url.rstrip('/')}/{index}/_search", json=body, auth=auth,
                       verify=s.es_ca_cert or True, timeout=5)
        r.raise_for_status()
        return r.json()
    except httpx.HTTPError:
        raise ApiError(503, "SEARCH_UNAVAILABLE", "검색 서비스에 연결할 수 없습니다") from None
