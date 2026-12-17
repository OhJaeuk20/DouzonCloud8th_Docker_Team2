from datetime import date, datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from common import auth as common_auth
from common.app import create_app
from common.errors import ApiError

from . import feedback, store

router = APIRouter()
# 8장 조리 기록·피드백 (/timelines/{id}/feedback 은 HAProxy에서 /timelines 보다 먼저 매칭)
router.tags = ["조리 기록·피드백"]
MAX_RECIPES = 5


class Rating(BaseModel):
    recipe_id: int
    stars: int  # 범위는 아래에서 직접 검사해 명세의 INVALID_RATING 코드로 돌려준다
    memo: str | None = None


class MealRequest(BaseModel):
    timeline_id: str | None = Field(None, pattern=r"^[0-9a-fA-F-]{36}$", description="타임라인 UUID. 있으면 실제 소요 시간을 같이 저장")
    recipe_ids: list[int] = Field(min_length=1)
    ratings: list[Rating] = []
    cooked_at: datetime | None = None


def _ratings(body: MealRequest, recipe_ids: list[int]) -> dict[int, dict]:
    out: dict[int, dict] = {}
    for r in body.ratings:
        bad = None
        if r.recipe_id not in recipe_ids:
            bad = "recipe_ids에 없는 레시피의 별점입니다"
        elif not 1 <= r.stars <= 5:
            bad = "별점은 1~5입니다"
        elif r.memo is not None and len(r.memo) > 200:
            bad = "메모는 200자 이하입니다"
        elif r.recipe_id in out:
            bad = "같은 레시피의 별점이 두 번 들어 있습니다"
        if bad:
            raise ApiError(422, "INVALID_RATING", bad, {"recipe_id": r.recipe_id})
        out[r.recipe_id] = {"stars": r.stars, "memo": (r.memo or "").strip() or None}
    return out


@router.post("/meals", status_code=201, summary="만들었어요 기록과 별점")
def create_meal(body: MealRequest, member: dict = Depends(common_auth.current_member)):
    recipe_ids = list(dict.fromkeys(body.recipe_ids))
    if len(recipe_ids) > MAX_RECIPES:
        raise ApiError(422, "TOO_MANY_RECIPES", f"한 번에 {MAX_RECIPES}개까지 기록할 수 있습니다")
    ratings = _ratings(body, recipe_ids)
    now = datetime.now(timezone.utc)
    cooked_at = body.cooked_at or now
    if store.to_utc(cooked_at) > now.replace(tzinfo=None) + timedelta(minutes=5):
        raise ApiError(422, "INVALID_COOKED_AT", "요리한 시각이 미래입니다")
    actual_sec = None
    if body.timeline_id:
        actual_sec = store.actual_seconds(store.load_timeline(body.timeline_id))
    meal_id = store.create_meal(member["member_id"], recipe_ids, ratings, cooked_at, body.timeline_id, actual_sec)
    return {"data": {"meal_id": meal_id}}


@router.get("/meals", summary="내 조리 기록 (최근순)")
def list_meals(
    member: Annotated[dict, Depends(common_auth.current_member)],
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=50),
    from_: date | None = Query(None, alias="from", description="이 날짜(한국 시각) 0시부터"),
    to: date | None = Query(None, description="이 날짜(한국 시각) 끝까지"),
):
    kst = store.KST
    start = datetime.combine(from_, datetime.min.time(), kst) if from_ else None
    end = datetime.combine(to + timedelta(days=1), datetime.min.time(), kst) if to else None
    items, total = store.list_meals(member["member_id"], start, end, page, size)
    return {"data": items, "page": {"page": page, "size": size, "total": total}}


class StepFeedbackItem(BaseModel):
    item_key: str
    actual_min: int


class FeedbackRequest(BaseModel):
    items: list[StepFeedbackItem] = Field(min_length=1, description="보낸 단계만 저장한다. 모든 단계를 보낼 필요 없음")


@router.post("/timelines/{timeline_id}/feedback", status_code=204, summary="단계별 실제 소요 시간 제출 (일부 단계만 보내도 됨)")
def submit_feedback(timeline_id: str, body: FeedbackRequest, member: dict = Depends(common_auth.current_member)):
    timeline = store.load_timeline(timeline_id)
    feedback.submit(timeline, body.items, member["member_id"])


app = create_app("meal", deps=["mariadb", "redis"], routers=[router])
