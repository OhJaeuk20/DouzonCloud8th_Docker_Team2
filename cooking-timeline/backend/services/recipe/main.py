from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from common import auth as common_auth
from common import es
from common.app import create_app
from common.errors import ApiError

from . import catalog, recommend as sentence_recommend, search, selections, worldcup
from .videos import trending_videos

router = APIRouter()
# 5장 레시피·검색, 6장 재료·부족 재료
router.tags = ["레시피·검색·재료"]


class SelectionRequest(BaseModel):
    search_id: str = Field(min_length=1, max_length=36)
    recipe_id: int


@router.post("/search/selections", status_code=204, summary="검색 결과에서 고른 레시피 기록 (로그인은 선택)")
def record_selection(body: SelectionRequest, member: dict | None = Depends(common_auth.current_member_optional)):
    selections.record(body.search_id, body.recipe_id, member["member_id"] if member else None)


@router.get("/situations", summary="상황 키워드 목록")
def list_situations():
    return {"data": search.situations()}


@router.get("/search/recipes", summary="문장으로 레시피 검색")
def search_recipes(
    q: str = Query(..., min_length=2, max_length=100, description="검색 문장. 예: 야식으로 10분 안에 되는 매콤한 것"),
    time_max: int | None = Query(None, ge=1, description="문장에서 읽은 시간보다 이 값이 우선"),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=50),
):
    parsed = search.parse(q)
    effective_time_max = time_max or parsed["time_max"]
    clean_q = search.clean_query(q, parsed["avoid_ingredients"])
    exact = True
    body = search.build_query(clean_q, effective_time_max, parsed["ingredients"], page, size, strict=True,
                              avoid_ingredients=parsed["avoid_ingredients"])
    result = es.search(search.INDEX, body)
    if result["hits"]["total"]["value"] == 0:
        # 완전한 문장은 조사·형식 단어 때문에 전부 일치(and)하는 문서가 없는 경우가 잦다. 느슨하게(or) 한 번 더 찾는다
        exact = False
        body = search.build_query(clean_q, effective_time_max, parsed["ingredients"], page, size, strict=False,
                                  avoid_ingredients=parsed["avoid_ingredients"])
        result = es.search(search.INDEX, body)
    hits = search.filter_relevant(result["hits"]["hits"])
    items = [search.summarize(h) for h in hits]
    return {
        "data": items, "page": {"page": page, "size": size, "total": result["hits"]["total"]["value"]},
        "search_id": str(uuid4()), "parsed": {**parsed, "time_max": effective_time_max, "exact_match": exact},
    }


@router.get("/recipes", summary="조건으로 레시피 목록 조회")
def list_recipes(
    category: str | None = Query(None, description="사이트 분류 이름. 예: 찌개, 밑반찬"),
    time_max: int | None = Query(None, ge=1, description="조리 시간 상한(분). 사이트 표기 시간이 이 값 이하인 글"),
    difficulty: catalog.Difficulty | None = None,
    include_ingredient_ids: list[int] = Query(default_factory=list, max_length=10, description="모두 들어간 레시피 (반복 지정)"),
    exclude_ingredient_ids: list[int] = Query(default_factory=list, max_length=10, description="하나도 들어가지 않은 레시피 (반복 지정)"),
    sort: Literal["popular", "new"] = "popular",
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=50),
):
    items, total = catalog.list_recipes(category=category, time_max=time_max, difficulty=difficulty, include_ids=include_ingredient_ids,
                                        exclude_ids=exclude_ingredient_ids, sort=sort, page=page, size=size)
    return {"data": items, "page": {"page": page, "size": size, "total": total}}


@router.get("/recipes/{recipe_id}", summary="레시피 상세(재료·단계)")
def recipe_detail(recipe_id: int):
    detail = catalog.get_detail(recipe_id)
    if detail is None:
        raise ApiError(404, "RECIPE_NOT_FOUND", "레시피를 찾을 수 없습니다", {"recipe_id": recipe_id})
    return {"data": detail}


@router.get("/ingredients", summary="재료 자동완성 (표준명과 별칭)")
def ingredients(q: str = Query(min_length=1, max_length=50, description="입력 중인 재료 이름"), size: int = Query(10, ge=1, le=50)):
    q = q.strip()
    if not q:
        raise ApiError(422, "VALIDATION_FAILED", "q는 공백이 아닌 글자가 1자 이상 필요합니다")
    return {"data": catalog.search_ingredients(q, size)}


class MissingRequest(BaseModel):
    recipe_ids: list[int] = Field(min_length=1)
    have: list[int] = Field(max_length=500, description="가진 재료의 ingredient_id. 빈 배열도 허용")


@router.post("/recipes/missing-ingredients", summary="부족 재료와 장보기 목록")
def missing_ingredients(body: MissingRequest):
    ids = list(dict.fromkeys(body.recipe_ids))  # 중복 제거, 순서 유지
    if len(ids) > 3:
        raise ApiError(422, "TOO_MANY_RECIPES", "레시피는 최대 3개입니다")
    return {"data": catalog.missing_ingredients(ids, set(body.have))}


class RecommendRequest(BaseModel):
    have: list[int] = Field(min_length=1, max_length=200, description="가진 재료의 ingredient_id")
    max_missing: int = Field(3, ge=0, le=10)
    min_missing: int = Field(0, ge=0, le=10, description="부족 재료가 이 개수 이상인 것만 (12-15 추가: 0이면 전부 꽉 찬 것까지 포함)")
    time_max: int | None = Field(None, ge=1, description="조리 시간 상한(분)")
    size: int = Field(20, ge=1, le=50)


@router.post("/recommendations/by-ingredients", summary="가진 재료로 만들 수 있는 레시피")
def recommend(body: RecommendRequest):
    if body.min_missing > body.max_missing:
        raise ApiError(422, "VALIDATION_FAILED", "min_missing은 max_missing보다 클 수 없습니다")
    have = list(dict.fromkeys(body.have))
    return {"data": catalog.recommend_by_ingredients(have, body.max_missing, body.min_missing, body.time_max, body.size)}


@router.get("/recommendations/by-sentence", summary="문장으로 메뉴(레시피) 추천 (로그인은 선택)")
def recommend_by_sentence(
    q: str = Query(..., min_length=2, max_length=100, description="예: 비 오는 날 얼큰한 거"),
    limit: int = Query(6, ge=1, le=20),
    exclude_recipe_ids: list[int] = Query(default_factory=list, max_length=50, description="이미 본 메뉴(다른 메뉴 보기)"),
    member: dict | None = Depends(common_auth.current_member_optional),
):
    exclude_ids = list(dict.fromkeys(exclude_recipe_ids))
    member_id = member["member_id"] if member else None
    return {"data": sentence_recommend.recommend(q, member_id, limit, exclude_ids)}


@router.get("/videos/trending", summary="요즘 인기 레시피 유튜브 영상 (최근 7일, 조회수 순)")
def trending(limit: int = Query(20, ge=1, le=100)):
    return {"data": trending_videos(limit)}


class WorldcupStartRequest(BaseModel):
    round_size: int = Field(16, description="시작 강수: 4, 8, 16, 32 중 하나")


class WorldcupPickRequest(BaseModel):
    round_no: int = Field(ge=2, description="지금 대결의 강수(16, 8, 4, 2=결승)")
    match_no: int = Field(ge=1, description="그 강 안에서 몇 번째 대결인지(1부터)")
    winner_dish_id: int


@router.post("/worldcup/games", status_code=201, summary="요리 월드컵 시작 (로그인은 선택)")
def start_worldcup(body: WorldcupStartRequest | None = None, member: dict | None = Depends(common_auth.current_member_optional)):
    member_id = member["member_id"] if member else None
    return {"data": worldcup.start_game(member_id, (body or WorldcupStartRequest()).round_size)}


@router.get("/worldcup/games/{game_id}", summary="요리 월드컵 진행 상태")
def worldcup_status(game_id: int):
    return {"data": worldcup.get_game(game_id)}


@router.post("/worldcup/games/{game_id}/pick", summary="요리 월드컵 한 대결 선택")
def worldcup_pick(game_id: int, body: WorldcupPickRequest):
    return {"data": worldcup.pick(game_id, body.round_no, body.match_no, body.winner_dish_id)}


@router.get("/worldcup/stats/dishes", summary="요리별 우승 횟수·승률 (대결 5판 미만인 요리는 제외)")
def worldcup_dish_stats():
    return {"data": worldcup.dish_stats()}


app = create_app("recipe", deps=["mariadb", "redis", "elasticsearch"], routers=[router])
