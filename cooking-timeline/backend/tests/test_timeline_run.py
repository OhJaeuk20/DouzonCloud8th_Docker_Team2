"""조리 진행: start / status / complete (+ 재계산). 저장소는 프로세스 메모리를 쓴다."""
import json
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from services.timeline import main
from services.timeline.main import app

client = TestClient(app)
URL = "/api/v1/timelines"
T0 = datetime(2026, 12, 10, 18, 0, tzinfo=timezone(timedelta(hours=9)))


def at(minutes):
    return (T0 + timedelta(minutes=minutes)).isoformat()


def make(ids=(1, 2, 3), burners=2):
    return client.post(URL, json={"recipe_ids": list(ids), "burners": burners}).json()["data"]


def start(tid):
    return client.post(f"{URL}/{tid}/start", json={"started_at": at(0)})


def status(tid, now_min, monkeypatch):
    monkeypatch.setattr(main, "_now", lambda: T0 + timedelta(minutes=now_min))
    return client.get(f"{URL}/{tid}/status").json()["data"]


def complete(tid, key, minute):
    return client.post(f"{URL}/{tid}/items/{key}/complete", json={"completed_at": at(minute)})


def test_start_stamps_due_at_and_rejects_second_start():
    tl = make()
    res = start(tl["timeline_id"])
    data = res.json()["data"]
    assert res.status_code == 200 and data["state"] == "running" and data["started_at"] == at(0)
    first = data["items"][0]
    assert first["due_at"] == at(first["start_min"]) and first["ends_at"] == at(first["end_min"])
    again = start(tl["timeline_id"])
    assert (again.status_code, again.json()["error"]["code"]) == (409, "ALREADY_STARTED")
    assert client.post(f"{URL}/없음/start").json()["error"]["code"] == "TIMELINE_NOT_FOUND"


def test_start_without_body_uses_now():
    tid = make()["timeline_id"]
    assert client.post(f"{URL}/{tid}/start").json()["data"]["started_at"]


def test_status_before_start_and_at_start(monkeypatch):
    tl = make()
    tid = tl["timeline_id"]
    before = client.get(f"{URL}/{tid}/status").json()["data"]
    assert before["state"] == "planned" and before["now"] is None and before["next"]["key"] == tl["items"][0]["key"]
    start(tid)
    s = status(tid, 0, monkeypatch)
    assert s["state"] == "running" and s["late_min"] == 0
    assert s["now"] is None or s["now"]["hands_min"] > 0  # '지금 할 일'은 손이 가는 단계
    assert {s["now"]["key"] if s["now"] else None, *[r["key"] for r in s["running"]]} - {None} <= {i["key"] for i in tl["items"] if i["start_min"] == 0}
    assert s["total_count"] == len(tl["items"]) and s["done_count"] == 0


def test_complete_on_time_does_not_replan(monkeypatch):
    tl = make()
    tid = tl["timeline_id"]
    start(tid)
    first = tl["items"][0]
    res = complete(tid, first["key"], first["end_min"] + 2)  # 3분 이내
    data = res.json()["data"]
    assert res.status_code == 200 and data["replanned"] is False and data["done_count"] == 1
    saved = client.get(f"{URL}/{tid}").json()["data"]
    assert [i["start_min"] for i in saved["items"]] == [i["start_min"] for i in tl["items"]]
    done = next(i for i in saved["items"] if i["key"] == first["key"])
    assert done["status"] == "done" and done["completed_at"] == at(first["end_min"] + 2)
    again = complete(tid, first["key"], first["end_min"] + 3)
    assert (again.status_code, again.json()["error"]["code"]) == (409, "ITEM_NOT_ACTIVE")


def test_late_completion_replans_remaining_only():
    tl = make(ids=(1, 2), burners=1)
    tid = tl["timeline_id"]
    start(tid)
    first = tl["items"][0]
    late = first["end_min"] + 10
    data = complete(tid, first["key"], late).json()["data"]
    assert data["replanned"] is True and data["deviation_min"] == 10
    saved = client.get(f"{URL}/{tid}").json()["data"]
    assert saved["replan_count"] == 1
    done = [i for i in saved["items"] if i["status"] == "done"]
    assert len(done) == 1 and done[0]["end_min"] == first["end_min"]  # 끝난 항목은 계획값 그대로
    pending = [i for i in saved["items"] if i["status"] != "done"]
    assert pending and all(i["start_min"] >= late or i["kind"] == "wait" for i in pending)
    hands = sorted((i["start_min"], i["start_min"] + i["hands_min"]) for i in pending if i["hands_min"])
    assert all(a[1] <= b[0] for a, b in zip(hands, hands[1:]))  # 손작업은 여전히 겹치지 않는다
    for rid in (1, 2):  # 요리 안의 순서 유지
        steps = sorted((i for i in saved["items"] if i["recipe_id"] == rid), key=lambda i: i["step_no"])
        assert all(a["end_min"] <= b["start_min"] for a, b in zip(steps, steps[1:]))
    assert saved["total_min"] >= late


def test_complete_errors():
    tl = make(ids=(1, 2))
    tid = tl["timeline_id"]
    key = tl["items"][0]["key"]
    assert complete(tid, key, 1).json()["error"]["code"] == "ITEM_NOT_ACTIVE"  # 시작 전
    start(tid)
    assert complete(tid, "x-1", 1).json()["error"]["code"] == "ITEM_NOT_FOUND"
    assert complete(tid, key, -5).json()["error"]["code"] == "INVALID_COMPLETED_AT"
    later = next(i for i in tl["items"] if i["recipe_id"] == tl["items"][0]["recipe_id"] and i["step_no"] > 1)
    assert complete(tid, later["key"], 5).json()["error"]["code"] == "ITEM_NOT_ACTIVE"  # 앞 단계 미완료


def test_finish_all_items_in_order():
    tl = make(ids=(1, 2))
    tid = tl["timeline_id"]
    start(tid)
    items = sorted(tl["items"], key=lambda i: (i["end_min"], i["step_no"]))
    for it in items:
        cur = client.get(f"{URL}/{tid}").json()["data"]
        planned = next(i for i in cur["items"] if i["key"] == it["key"])
        res = complete(tid, it["key"], planned["end_min"])
        assert res.status_code == 200, res.text
    last = res.json()["data"]
    assert last["state"] == "finished" and last["done_count"] == last["total_count"] and last["now"] is None and last["next"] is None


def test_manual_replan(monkeypatch):
    tl = make(ids=(1, 2), burners=2)
    tid = tl["timeline_id"]
    assert client.post(f"{URL}/{tid}/replan", json={}).json()["error"]["code"] == "ITEM_NOT_ACTIVE"  # 시작 전
    start(tid)
    monkeypatch.setattr(main, "_now", lambda: T0 + timedelta(minutes=8))
    res = client.post(f"{URL}/{tid}/replan", json={"burners": 1})
    data = res.json()["data"]
    assert res.status_code == 200 and data["burners"] == 1 and data["replan_count"] == 1
    saved = client.get(f"{URL}/{tid}").json()["data"]
    assert saved["burners"] == 1
    pending = [i for i in saved["items"] if i["status"] != "done"]
    assert all(i["start_min"] >= 8 or i["kind"] == "wait" for i in pending)
    assert all(i["burner"] in (None, 1) for i in pending if i["start_min"] >= 8)
    again = client.post(f"{URL}/{tid}/replan")  # body 없이도 동작, 화구 수 유지
    assert again.status_code == 200 and again.json()["data"]["burners"] == 1 and again.json()["data"]["replan_count"] == 2
    assert client.post(f"{URL}/{tid}/replan", json={"burners": 9}).status_code == 422


def test_buffer_min_is_stored_and_kept_through_replan(monkeypatch):
    tl = client.post(URL, json={"recipe_ids": [1, 2], "burners": 1, "buffer_min": 5}).json()["data"]
    tid = tl["timeline_id"]
    assert tl["buffer_min"] == 5
    for bad in (-1, 61):
        res = client.post(URL, json={"recipe_ids": [1], "buffer_min": bad})
        assert res.json()["error"]["code"] == "VALIDATION_FAILED"
    start(tid)
    monkeypatch.setattr(main, "_now", lambda: T0 + timedelta(minutes=8))
    client.post(f"{URL}/{tid}/replan", json={"burners": 1})
    assert client.get(f"{URL}/{tid}").json()["data"]["buffer_min"] == 5  # 다시 계산해도 여유시간 값은 유지


def _events(tid):
    out, name = [], None
    with client.stream("GET", f"{URL}/{tid}/events") as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        for line in r.iter_lines():
            if line.startswith("event: "):
                name = line[7:]
            elif line.startswith("data: "):
                out.append((name, json.loads(line[6:])))
    return out


def test_events_unknown_timeline():
    assert client.get(f"{URL}/nope/events").json()["error"]["code"] == "TIMELINE_NOT_FOUND"


def test_events_snapshot_then_finished(monkeypatch):
    monkeypatch.setattr(main, "EVENT_POLL_SEC", 0)
    tl = make(ids=(1, 2), burners=2)
    tid = tl["timeline_id"]
    start(tid)
    ticks = iter(range(1, 100))

    def fake_now():  # 스트림이 확인할 때마다 시각이 조금씩 흐르고, 4번째에 모든 단계를 끝낸다
        return T0 + timedelta(minutes=next(ticks) * 10)

    monkeypatch.setattr(main, "_now", fake_now)
    saved = main.repository.get_timeline(tid)
    calls = {"n": 0}
    real_get = main.repository.get_timeline

    def get(timeline_id):
        calls["n"] += 1
        t = real_get(timeline_id)
        if calls["n"] == 3:  # 두 번째 확인 때 다시 계산된 것처럼 바꾸고, 그 다음엔 모두 끝낸다
            t["replan_count"] = 1
        if calls["n"] >= 4:
            for i in t["items"]:
                i.update(status="done", completed_min=i["end_min"])
            t["state"] = "finished"
        return t

    monkeypatch.setattr(main.repository, "get_timeline", get)
    names = [n for n, _ in _events(tid)]
    assert names[0] == "snapshot" and names[-1] == "finished"
    assert "replanned" in names and names.count("snapshot") == 1
    assert saved["timeline_id"] == tid


def test_events_expired(monkeypatch):
    monkeypatch.setattr(main, "EVENT_POLL_SEC", 0)
    tl = make(ids=(1, 2))
    real_get = main.repository.get_timeline
    calls = {"n": 0}

    def get(timeline_id):
        calls["n"] += 1
        return real_get(timeline_id) if calls["n"] == 1 else None

    monkeypatch.setattr(main.repository, "get_timeline", get)
    assert [n for n, _ in _events(tl["timeline_id"])] == ["snapshot", "expired"]


def test_changes_step_due_and_timer_done():
    tl = make(ids=(1, 2), burners=2)
    start(tl["timeline_id"])
    t = main.repository.get_timeline(tl["timeline_id"])
    seen = {"replan_count": 0, "now_key": None, "timers": set()}
    first = main._changes(t, seen, T0 + timedelta(minutes=0.1))
    assert [n for n, _ in first] == ["step_due"]
    assert main._changes(t, seen, T0 + timedelta(minutes=0.2)) == []  # 같은 상태면 다시 알리지 않는다
    wait = next(i for i in t["items"] if i["kind"] == "wait")
    later = main._changes(t, seen, T0 + timedelta(minutes=wait["end_min"] + 0.5))
    assert "timer_done" in [n for n, _ in later]
    assert [n for n, _ in main._changes(t, seen, T0 + timedelta(minutes=wait["end_min"] + 0.6)) if n == "timer_done"] == []
