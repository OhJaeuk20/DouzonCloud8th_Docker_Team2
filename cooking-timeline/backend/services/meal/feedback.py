"""단계별 실제 소요 시간 제출(step_feedback, 명세 8장). 모든 단계를 다 받지 않고 보낸 것만 저장한다
(전부 입력하게 하면 아무도 안 쓰기 때문 — 명세).
같은 단계(recipe_id+step_no)의 값이 쌓여 일정 개수 이상 모이면 중앙값으로 추정치를 갱신하는 집계(안)는
아직 하지 않고 기록만 남긴다."""
from common import db
from common.errors import ApiError

MAX_ACTUAL_MIN = 600


def submit(timeline: dict, items: list, member_id: int) -> None:
    by_key = {i["key"]: i for i in timeline.get("items", [])}
    statements = []
    for it in items:
        if not 0 < it.actual_min <= MAX_ACTUAL_MIN:
            raise ApiError(422, "INVALID_ACTUAL_MIN", f"actual_min은 0보다 크고 {MAX_ACTUAL_MIN} 이하여야 합니다",
                           {"item_key": it.item_key})
        step = by_key.get(it.item_key)
        if step is None:
            raise ApiError(422, "UNKNOWN_STEP_KEY", "타임라인에 없는 단계입니다", {"item_key": it.item_key})
        statements.append(("INSERT INTO step_feedback (recipe_id, step_no, actual_sec, member_id) VALUES (%s, %s, %s, %s)",
                           (step["recipe_id"], step["step_no"], it.actual_min * 60, member_id)))
    db.run(statements)
