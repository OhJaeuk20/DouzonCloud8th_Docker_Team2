import json
import time

from fastapi.testclient import TestClient

from common.events import EventPublisher, build_publisher, request_event
from services.recipe import catalog
from services.recipe.main import app

client = TestClient(app)


def wait(cond, sec=3.0):
    end = time.time() + sec
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def test_no_bootstrap_means_no_publisher():
    assert build_publisher("recipe", None, "t") is None
    assert build_publisher("recipe", "", "t") is None
    assert client.app.state.event_publisher is None  # 설정이 없으면 요청 경로에 아무 일도 안 한다


def test_publisher_sends_json_keyed_by_service():
    got = []
    p = EventPublisher("recipe", "api.requests", lambda: lambda t, k, v: got.append((t, k, json.loads(v))))
    p.publish(request_event("recipe", "rid1", "GET", "/api/v1/x", "/api/v1/x", 200, 1.5))
    assert wait(lambda: len(got) == 1)
    topic, key, ev = got[0]
    assert (topic, key) == ("api.requests", "recipe")
    assert ev["request_id"] == "rid1" and ev["status"] == 200 and ev["route"] == "/api/v1/x"
    p.close()


def test_broker_down_drops_without_raising_and_recovers(monkeypatch):
    import common.events as events
    monkeypatch.setattr(events, "RETRY_SECONDS", 0.05)
    attempts, got = [], []

    def connect():
        attempts.append(1)
        if len(attempts) < 3:
            raise ConnectionError("broker down")
        return lambda t, k, v: got.append(v)

    p = EventPublisher("recipe", "t", connect)
    for i in range(6):
        p.publish({"i": i})  # 예외가 나면 안 된다
    assert wait(lambda: len(got) >= 1)  # 브로커가 돌아오면 다시 보낸다
    p.close()


def test_full_queue_drops_event_not_request():
    p = EventPublisher("recipe", "t", lambda: (lambda t, k, v: time.sleep(5)), queue_size=2)
    start = time.perf_counter()
    for i in range(50):
        p.publish({"i": i})  # 큐가 차도 기다리지 않고 버린다
    assert time.perf_counter() - start < 0.5


def test_requests_become_events_but_health_does_not(monkeypatch):
    monkeypatch.setattr(catalog, "get_detail", lambda recipe_id: None)
    got = []
    fake = EventPublisher("recipe", "t", lambda: lambda t, k, v: got.append(json.loads(v)))
    original = app.state.event_publisher
    app.state.event_publisher = fake
    client.get("/api/v1/recipes/9", headers={"X-Request-Id": "abc"})  # 404
    client.get("/api/v1/health")
    assert wait(lambda: len(got) >= 1)
    time.sleep(0.2)
    app.state.event_publisher = original  # monkeypatch는 State 속성을 지워 버려서 직접 되돌린다
    assert [(e["request_id"], e["status"], e["route"]) for e in got] == [("abc", 404, "/api/v1/recipes/{recipe_id}")]
    fake.close()
