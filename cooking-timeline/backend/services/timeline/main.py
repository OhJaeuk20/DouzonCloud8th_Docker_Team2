import asyncio
import json
import time
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from common import auth as common_auth
from common.app import create_app, stub
from common.errors import ApiError

from . import repository
from .scheduler import replan, schedule

router = APIRouter()
# 7장 병렬 조리 타임라인
router.tags = ["타임라인"]


class TimelineRequest(BaseModel):
    recipe_ids: list[int] = Field(min_length=1)
    servings: int | None = Field(default=None, ge=1)
    burners: int | None = Field(default=None, ge=1, le=4,
                                description="생략하면 로그인 시 preferences의 burners, 비로그인이면 2")
    serve_at: datetime | None = None
    buffer_min: int = Field(default=0, ge=0, le=60)  # 손작업 단계 뒤에 더할 고정 여유시간


@router.post("/timelines", status_code=201, summary="병렬 조리 타임라인 생성")
def create_timeline(body: TimelineRequest, member: dict | None = Depends(common_auth.current_member_optional)):
    ids = list(dict.fromkeys(body.recipe_ids))  # 중복 제거, 순서 유지
    if len(ids) > 3:
        raise ApiError(422, "TOO_MANY_RECIPES", "레시피는 최대 3개입니다")
    recipes = []
    for rid in ids:
        recipe = repository.get_recipe(rid)
        if recipe is None:
            raise ApiError(404, "RECIPE_NOT_FOUND", "레시피를 찾을 수 없습니다", {"recipe_id": rid})
        if not recipe.get("active", True):
            raise ApiError(422, "RECIPE_UNAVAILABLE", "타임라인에 쓸 수 없는 레시피입니다", {"recipe_id": rid})
        if not recipe["steps"]:
            raise ApiError(422, "NO_STEPS", "조리 단계가 없는 레시피입니다", {"recipe_id": rid})
        recipes.append(recipe)

    # burners를 안 보내면 로그인 사용자는 preferences(member.burner_count)를 쓰고, 비로그인이면 2 (12-15 추가)
    burners = body.burners if body.burners is not None else (member["burner_count"] if member else 2)

    plan = schedule(recipes, burners, body.buffer_min)
    warnings = []
    estimated = sum(i["duration_source"] == "estimate" for i in plan["items"])
    if estimated:
        warnings.append(f"시간이 적히지 않은 단계 {estimated}개는 추정값입니다")
    if plan["total_min"] >= 360:
        warnings.append("6시간 이상 걸리는 단계(숙성·발효 등)가 있어 전체 시간이 깁니다")
    if body.serve_at:
        warnings.append("serve_at은 아직 반영되지 않습니다")
    for item in plan["items"]:
        item["status"] = "pending"
    timeline = {"timeline_id": str(uuid4()), "state": "planned", "burners": burners, "buffer_min": body.buffer_min,
                **plan, "warnings": warnings}
    repository.save_timeline(timeline)
    return {"data": timeline}


@router.get("/timelines/{timeline_id}", summary="타임라인 조회")
def read_timeline(timeline_id: str):
    timeline = repository.get_timeline(timeline_id)
    if timeline is None:
        raise ApiError(404, "TIMELINE_NOT_FOUND", "타임라인이 없거나 만료되었습니다")
    return {"data": timeline}


KST = timezone(timedelta(hours=9))
REPLAN_THRESHOLD_MIN = 3  # 계획 종료 시각과 실제 완료가 이보다 어긋나면 남은 항목을 다시 계산한다(명세 7장)


def _now() -> datetime:
    return datetime.now(KST)


def _aware(t: datetime) -> datetime:
    return t if t.tzinfo else t.replace(tzinfo=KST)  # 시각에 시간대가 없으면 한국 시각으로 본다


def _load(timeline_id: str) -> dict:
    timeline = repository.get_timeline(timeline_id)
    if timeline is None:
        raise ApiError(404, "TIMELINE_NOT_FOUND", "타임라인이 없거나 만료되었습니다")
    return timeline


def _at(timeline: dict, minutes: float) -> str:
    return (datetime.fromisoformat(timeline["started_at"]) + timedelta(minutes=minutes)).isoformat(timespec="seconds")


def _stamp(timeline: dict) -> None:
    """남은 항목의 상대 분(start_min/end_min)을 실제 시각(due_at/ends_at)으로 바꿔 적는다."""
    for item in timeline["items"]:
        item["due_at"] = _at(timeline, item["start_min"])
        item["ends_at"] = _at(timeline, item["end_min"])


def _elapsed_min(timeline: dict, now: datetime) -> float:
    return (now - datetime.fromisoformat(timeline["started_at"])).total_seconds() / 60


def _ready(timeline: dict) -> list[dict]:
    """앞 단계가 모두 끝나 지금 할 수 있는 항목."""
    undone = {}
    for it in timeline["items"]:
        if it["status"] != "done":
            undone.setdefault(it["recipe_id"], []).append(it)
    return sorted((min(v, key=lambda x: x["step_no"]) for v in undone.values()), key=lambda x: x["start_min"])


def _brief(item: dict, **extra) -> dict:
    keys = ("key", "recipe_id", "step_no", "text", "kind", "hands_min", "burner", "appliance", "duration_source", "due_at", "ends_at")
    return {**{k: item.get(k) for k in keys}, **extra}


class StartRequest(BaseModel):
    started_at: datetime | None = None


class CompleteRequest(BaseModel):
    completed_at: datetime | None = None


def _status(timeline: dict, now: datetime) -> dict:
    elapsed = _elapsed_min(timeline, now) if timeline["state"] != "planned" else 0.0
    pending = [i for i in timeline["items"] if i["status"] != "done"]
    ready = _ready(timeline)
    current, running = None, []
    started = [i for i in ready if timeline["state"] == "running" and i["start_min"] <= elapsed]
    for it in started:
        hands_end = it["start_min"] + it["hands_min"]
        if it["kind"] == "hands" or elapsed < hands_end:
            if current is None:
                current = it
                continue
        if it["kind"] == "wait":
            remaining = max(0, round((it["end_min"] - elapsed) * 60))
            running.append(_brief(it, remaining_sec=remaining, overdue=elapsed > it["end_min"]))
    taken = {i["key"] for i in started}
    upcoming = next((i for i in sorted(pending, key=lambda x: x["start_min"]) if i["key"] not in taken), None)
    overdue = [elapsed - i["end_min"] for i in pending if i["end_min"] < elapsed]
    last_end = max((i["end_min"] for i in pending), default=0)
    return {
        "timeline_id": timeline["timeline_id"], "state": timeline["state"], "started_at": timeline.get("started_at"),
        "now": _brief(current) if current else None,
        "running": running,
        "next": _brief(upcoming) if upcoming else None,
        "elapsed_min": round(elapsed, 1),
        "remaining_min": max(0, round(last_end - elapsed, 1)) if pending else 0,
        "late_min": int(max(overdue, default=0)),
        "done_count": len(timeline["items"]) - len(pending), "total_count": len(timeline["items"]),
    }


@router.post("/timelines/{timeline_id}/start", summary="조리 시작, 타이머 설정")
def start_timeline(timeline_id: str, body: StartRequest | None = None):
    timeline = _load(timeline_id)
    if timeline["state"] != "planned":
        raise ApiError(409, "ALREADY_STARTED", "이미 시작한 타임라인입니다")
    started = _aware((body.started_at if body else None) or _now())
    timeline.update(state="running", started_at=started.isoformat(timespec="seconds"))
    _stamp(timeline)
    repository.save_timeline(timeline)
    return {"data": timeline}


@router.get("/timelines/{timeline_id}/status", summary="지금 할 일과 남은 시간")
def timeline_status(timeline_id: str):
    return {"data": _status(_load(timeline_id), _now())}


@router.post("/timelines/{timeline_id}/items/{item_key}/complete", summary="단계 완료 보고, 필요하면 재계산")
def complete_item(timeline_id: str, item_key: str, body: CompleteRequest | None = None):
    timeline = _load(timeline_id)
    item = next((i for i in timeline["items"] if i["key"] == item_key), None)
    if item is None:
        raise ApiError(404, "ITEM_NOT_FOUND", "타임라인에 없는 항목입니다", {"item_key": item_key})
    if timeline["state"] != "running" or item["status"] == "done":
        raise ApiError(409, "ITEM_NOT_ACTIVE", "아직 시작 전이거나 이미 끝난 항목입니다", {"state": timeline["state"], "item_status": item["status"]})
    if item["key"] not in {i["key"] for i in _ready(timeline)}:
        raise ApiError(409, "ITEM_NOT_ACTIVE", "앞 단계가 끝나지 않은 항목입니다", {"item_key": item_key})
    done_at = _aware((body.completed_at if body else None) or _now())
    done_min = _elapsed_min(timeline, done_at)
    if done_min < 0:
        raise ApiError(422, "INVALID_COMPLETED_AT", "완료 시각이 조리 시작 시각보다 앞섭니다")

    deviation = done_min - item["end_min"]
    item.update(status="done", completed_at=done_at.isoformat(timespec="seconds"), completed_min=round(done_min, 2))
    replanned = abs(deviation) > REPLAN_THRESHOLD_MIN
    if replanned:
        timeline["items"] = replan(timeline["items"], done_min, timeline["burners"], timeline.get("buffer_min", 0))
        timeline["replan_count"] = timeline.get("replan_count", 0) + 1
    if all(i["status"] == "done" for i in timeline["items"]):
        timeline["state"] = "finished"
    timeline["total_min"] = max(i["completed_min"] if i["status"] == "done" else i["end_min"] for i in timeline["items"])
    _stamp(timeline)
    repository.save_timeline(timeline)
    return {"data": {**_status(timeline, done_at if timeline["state"] == "finished" else _now()), "replanned": replanned,
                     "deviation_min": round(deviation, 1)}}


class ReplanRequest(BaseModel):
    burners: int | None = Field(default=None, ge=1, le=4)


@router.post("/timelines/{timeline_id}/replan", summary="남은 단계 다시 계산")
def replan_timeline(timeline_id: str, body: ReplanRequest | None = None):
    """지금 시각부터 남은 항목만 다시 배치한다. burners를 주면 화구 수를 바꿔서 계산한다. 끝난 항목은 그대로 둔다."""
    timeline = _load(timeline_id)
    if timeline["state"] != "running":
        raise ApiError(409, "ITEM_NOT_ACTIVE", "진행 중인 타임라인만 다시 계산할 수 있습니다", {"state": timeline["state"]})
    now = _now()
    burners = (body.burners if body else None) or timeline["burners"]
    before = {i["key"]: (i["start_min"], i["burner"]) for i in timeline["items"]}
    timeline["items"] = replan(timeline["items"], max(0.0, _elapsed_min(timeline, now)), burners, timeline.get("buffer_min", 0))
    timeline.update(burners=burners, replan_count=timeline.get("replan_count", 0) + 1)
    timeline["total_min"] = max(i["completed_min"] if i["status"] == "done" else i["end_min"] for i in timeline["items"])
    _stamp(timeline)
    repository.save_timeline(timeline)
    moved = sum(1 for i in timeline["items"] if before[i["key"]] != (i["start_min"], i["burner"]))
    return {"data": {**_status(timeline, now), "burners": burners, "replan_count": timeline["replan_count"], "moved_count": moved}}


EVENT_POLL_SEC = 1.0  # 저장소를 확인하는 간격
EVENT_HEARTBEAT_SEC = 15.0  # 이벤트가 없을 때 연결 유지용 주석 줄을 보내는 간격
EVENT_MAX_SEC = 3600.0  # 한 연결의 최대 길이. 끊기면 EventSource가 알아서 다시 붙는다


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _changes(timeline: dict, seen: dict, now: datetime) -> list[tuple[str, dict]]:
    """직전 확인 이후 새로 생긴 사건만 골라 낸다. seen은 이미 알린 것을 기억한다."""
    status = _status(timeline, now)
    out: list[tuple[str, dict]] = []
    if timeline.get("replan_count", 0) != seen["replan_count"]:
        seen["replan_count"] = timeline.get("replan_count", 0)
        out.append(("replanned", status))
    current = status["now"]["key"] if status["now"] else None
    if current and current != seen["now_key"]:
        out.append(("step_due", status["now"]))
    seen["now_key"] = current
    for r in status["running"]:
        if r["remaining_sec"] == 0 and r["key"] not in seen["timers"]:
            seen["timers"].add(r["key"])
            out.append(("timer_done", r))
    if timeline["state"] == "finished":
        out.append(("finished", status))
    return out


@router.get("/timelines/{timeline_id}/events", summary="실시간 알림(SSE)")
async def timeline_events(timeline_id: str):
    """연결하면 현재 상태(snapshot)를 먼저 보내고, 이후 step_due(지금 할 단계가 바뀜)·timer_done(방치 시간이 끝남)·
    replanned(다시 계산됨)·finished(모두 끝남, 연결 종료)를 보낸다. 타임라인이 만료되면 expired를 보내고 끝낸다."""
    first = await asyncio.to_thread(_load, timeline_id)  # 없으면 스트림을 열기 전에 404

    async def stream():
        status = _status(first, _now())
        seen = {"replan_count": first.get("replan_count", 0), "now_key": status["now"]["key"] if status["now"] else None,
                "timers": {r["key"] for r in status["running"] if r["remaining_sec"] == 0}}
        yield "retry: 3000\n\n" + _sse("snapshot", status)
        if first["state"] == "finished":
            return
        started = last_sent = time.monotonic()
        while time.monotonic() - started < EVENT_MAX_SEC:
            await asyncio.sleep(EVENT_POLL_SEC)
            try:
                timeline = await asyncio.to_thread(repository.get_timeline, timeline_id)
            except ApiError:
                yield _sse("error", {"code": "STORE_UNAVAILABLE"})
                return
            if timeline is None:
                yield _sse("expired", {"timeline_id": timeline_id})
                return
            events = _changes(timeline, seen, _now())
            for name, data in events:
                yield _sse(name, data)
            if events:
                last_sent = time.monotonic()
            elif time.monotonic() - last_sent >= EVENT_HEARTBEAT_SEC:
                yield ": keep-alive\n\n"
                last_sent = time.monotonic()
            if timeline["state"] == "finished":
                return

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

app = create_app("timeline", deps=["mariadb", "redis"], routers=[router])
