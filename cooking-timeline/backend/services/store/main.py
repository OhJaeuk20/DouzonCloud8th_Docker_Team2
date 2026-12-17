"""9장 근처 가게 안내. 카카오 로컬 API를 그대로 중계만 하고 응답을 저장하지 않는다(카카오 약관).
ingredient_ids로 업종(마트/편의점/시장)을 추론하는 매핑표는 아직 없다(재료 사전에 신선·가공 분류 칸이 없음, 미정).
그래서 지금은 ingredient_ids를 받기만 하고 추론에는 쓰지 않으며, type이 없으면 기본값 '마트'로 찾는다."""
from typing import Literal

from fastapi import APIRouter, Query

from common import kakao
from common.app import create_app
from common.errors import ApiError

router = APIRouter()
# 9장 근처 가게 안내 (카카오 로컬, 응답 저장 안 함)
router.tags = ["근처 가게"]

CATEGORY_CODE = {"mart": "MT1", "convenience": "CS2"}  # 카카오 category_group_code
MARKET_QUERY = "전통시장"  # 카카오에는 '시장' 전용 category_group_code가 없어 키워드 검색으로 대신한다


def _summarize(doc: dict) -> dict:
    return {
        "name": doc.get("place_name"), "category": doc.get("category_name"),
        "address": doc.get("road_address_name") or doc.get("address_name"),
        "lat": float(doc["y"]), "lng": float(doc["x"]),
        "distance_m": int(doc["distance"]) if doc.get("distance") else None,
        "phone": doc.get("phone") or None, "place_url": doc.get("place_url"),
    }


@router.get("/stores/nearby", summary="재료를 살 만한 근처 가게")
def stores_nearby(
    lat: float = Query(..., description="사용자 좌표(위도). 브라우저 위치 권한에서 받는다"),
    lng: float = Query(..., description="사용자 좌표(경도)"),
    radius: int = Query(1000, ge=1, le=5000, description="기본 1000, 최대 5000"),
    ingredient_ids: list[int] = Query(default_factory=list, description="부족 재료(업종 추론 매핑표가 아직 없어 지금은 쓰지 않음)"),
    type: Literal["mart", "convenience", "market"] | None = Query(None, description="업종을 직접 지정. 없으면 '마트'로 찾는다"),
    page: int = Query(1, ge=1),
    size: int = Query(15, ge=1, le=15),
):
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        raise ApiError(422, "INVALID_COORDINATE", "좌표 값이 올바르지 않습니다", {"lat": lat, "lng": lng})
    kind = type or "mart"
    if kind == "market":
        result = kakao.search_keyword(MARKET_QUERY, lng, lat, radius, page, size)
    else:
        result = kakao.search_category(CATEGORY_CODE[kind], lng, lat, radius, page, size)
    docs = result.get("documents", [])
    meta = result.get("meta") or {}
    return {
        "data": [_summarize(d) for d in docs],
        "page": {"page": page, "size": size, "total": meta.get("pageable_count", len(docs))},
    }


app = create_app("store", deps=[], routers=[router])
