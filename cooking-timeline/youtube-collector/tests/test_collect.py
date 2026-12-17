import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
import collect  # noqa: E402

NOW = datetime(2026, 12, 8, tzinfo=timezone.utc)


def fake(resource, params, key):
    if resource == "search":
        return {"items": [{"id": {"videoId": "a"}}]}
    return {"items": [{"id": "a", "snippet": {"title": "영상"}, "statistics": {"viewCount": "7"}}]}


def test_limit_refresh_and_expiry(tmp_path):
    path = tmp_path / "videos.jsonl"
    old = (NOW - timedelta(days=31)).isoformat()
    collect.save(path, {"옛것": {"menu": "옛것", "fetched_at": old, "videos": []}})
    assert collect.run(["가", "나"], path, "k", 1, 7, NOW, fake) == 0
    assert list(collect.load(path)) == ["가"]  # 만료 삭제, 한도 1
    collect.run(["가", "나"], path, "k", 5, 7, NOW, fake)
    assert collect.load(path)["나"]["videos"][0]["view_count"] == 7


def test_stops_on_api_error(tmp_path):
    def boom(*_):
        raise collect.ApiFailed("quotaExceeded")

    path = tmp_path / "videos.jsonl"
    assert collect.run(["가"], path, "k", 5, 7, NOW, boom) == 1
    assert collect.load(path) == {}


def fake_trend(resource, params, key):
    if resource == "search":
        return {"items": [{"id": {"videoId": "k1"}}, {"id": {"videoId": "e1"}}]}
    mk = lambda i, t, n, d: {"id": i, "snippet": {"title": t, "channelTitle": "c"}, "statistics": {"viewCount": n},
                             "contentDetails": {"duration": d}}
    return {"items": [mk("k1", "김치전 레시피", "5", "PT1M5S"), mk("e1", "Easy recipe", "99", "PT10M")]}


def test_duration_sec():
    assert collect.duration_sec("PT1H2M3S") == 3723
    assert collect.duration_sec("PT37S") == 37
    assert collect.duration_sec(None) is None


def test_trending_hangul_only_dedupe_and_sorted(tmp_path):
    import json
    path = tmp_path / "trending.json"
    assert collect.run_trending(["a", "b"], path, "k", NOW, fake_trend) == 0
    data = json.loads(path.read_text(encoding="utf-8"))
    assert [v["video_id"] for v in data["videos"]] == ["k1"]  # 영어 제목 제외, 검색어 2개여도 중복 없음
    assert data["videos"][0]["duration_sec"] == 65
    assert "views_per_day" in data["videos"][0]


def test_trending_failure_keeps_old_file(tmp_path):
    path = tmp_path / "trending.json"
    path.write_text("old", encoding="utf-8")

    def boom(*_):
        raise collect.ApiFailed("quotaExceeded")

    assert collect.run_trending(["a"], path, "k", NOW, boom) == 1
    assert path.read_text(encoding="utf-8") == "old"


def test_exclude_drama_and_ssul_but_keep_cooking_words():
    for bad in ["반찬가게 노인의 숨은 진심 숏드라마", "시어머니 썰 푼다", "군대썰", "실화 썰"]:
        assert collect.EXCLUDE.search(bad), bad
    for ok in ["오징어 사오면 썰기 전에 쪄보세요", "양파를 송송 썰어서 볶기", "무를 채 썰고 끓이세요", "김치전 레시피"]:
        assert not collect.EXCLUDE.search(ok), ok


def test_trending_second_page_and_stop_without_token():
    calls = []

    def paged(resource, params, key):
        calls.append((resource, params.get("pageToken")))
        if resource == "search":
            n = "2" if params.get("pageToken") else "1"
            return {"items": [{"id": {"videoId": "v" + n}}], **({} if n == "2" else {"nextPageToken": "T"})}
        i = params["id"]
        return {"items": [{"id": i, "snippet": {"title": "김치전 " + i, "channelTitle": "c"}, "statistics": {"viewCount": "1"},
                           "contentDetails": {"duration": "PT1M"}}]}

    got = collect.search_trending("q", "k", NOW, paged, pages=3)
    assert [v["video_id"] for v in got] == ["v1", "v2"]
    assert [c for c in calls if c[0] == "search"] == [("search", None), ("search", "T")]  # 토큰이 없으면 3쪽은 안 받는다


def test_views_per_day_ranks_new_video_above_old_and_caps_young_age():
    new = {"published_at": "2026-12-07T00:00:00Z", "view_count": 400}   # 1일 전
    old = {"published_at": "2026-12-01T00:00:00Z", "view_count": 700}   # 7일 전
    assert collect.views_per_day(new, NOW) > collect.views_per_day(old, NOW)
    fresh = {"published_at": NOW.isoformat().replace("+00:00", "Z"), "view_count": 100}  # 방금 올라옴
    assert collect.views_per_day(fresh, NOW) == 200  # 12시간으로 계산


def test_trending_keeps_only_top_n(tmp_path, monkeypatch):
    import json
    monkeypatch.setattr(collect, "TREND_TOP", 1)

    def two(resource, params, key):
        if resource == "search":
            return {"items": [{"id": {"videoId": "a"}}, {"id": {"videoId": "b"}}]}
        mk = lambda i, n: {"id": i, "snippet": {"title": "김치전", "channelTitle": "c", "publishedAt": "2026-12-07T00:00:00Z"},
                           "statistics": {"viewCount": n}, "contentDetails": {"duration": "PT1M"}}
        return {"items": [mk("a", "10"), mk("b", "90")]}

    path = tmp_path / "t.json"
    collect.run_trending(["q"], path, "k", NOW, two)
    assert [v["video_id"] for v in json.loads(path.read_text(encoding="utf-8"))["videos"]] == ["b"]


def test_history_appends_replaces_same_day_and_purges_old(tmp_path):
    import json
    path = tmp_path / "h.jsonl"
    v = lambda i, n: {"video_id": i, "title": "t", "channel": "c", "published_at": None, "view_count": n,
                      "views_per_day": n, "duration_sec": 10}
    old = NOW - timedelta(days=31)
    collect.append_history(path, [v("old", 1)], old)
    collect.append_history(path, [v("a", 5), v("b", 4)], NOW - timedelta(days=1))
    collect.append_history(path, [v("a", 9)], NOW)
    collect.append_history(path, [v("a", 9), v("c", 8)], NOW)  # 같은 날 다시 → 그날 줄 교체
    rows = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines()]
    assert "old" not in {r["video_id"] for r in rows}  # 30일 지난 줄 삭제
    assert [(r["date"], r["rank"], r["video_id"]) for r in rows] == [
        ("2026-12-07", 1, "a"), ("2026-12-07", 2, "b"), ("2026-12-08", 1, "a"), ("2026-12-08", 2, "c")]


class FakeProducer:
    def __init__(self):
        self.sent, self.closed = [], False

    def send(self, topic, key, value):
        self.sent.append((topic, key, value))

    def flush(self, timeout=None):
        pass

    def close(self):
        self.closed = True


def test_publish_kafka_keys_by_video_id():
    import json
    fp = FakeProducer()
    rows = collect.history_rows([{"video_id": "a", "title": "t", "channel": "c", "published_at": None, "view_count": 1,
                                  "views_per_day": 2, "duration_sec": 3}], NOW)
    assert collect.publish_kafka(rows, "x:9092", "trend", lambda: fp) is True
    topic, key, value = fp.sent[0]
    assert (topic, key) == ("trend", b"a") and json.loads(value)["rank"] == 1 and fp.closed


def test_publish_kafka_failure_does_not_raise():
    def broken():
        raise ConnectionError("no broker")

    assert collect.publish_kafka([{"video_id": "a"}], "x:9092", "t", broken) is False


def test_run_trending_still_saves_file_when_kafka_fails(tmp_path, monkeypatch):
    monkeypatch.setenv("KAFKA_BOOTSTRAP", "nowhere:9092")
    monkeypatch.setattr(collect, "publish_kafka", lambda *a, **k: False)
    path = tmp_path / "trending.json"
    assert collect.run_trending(["a"], path, "k", NOW, fake_trend) == 0
    assert path.exists() and (tmp_path / "trending-history.jsonl").exists()


class FakeCompletedProcess:
    def __init__(self, returncode=0, stderr=""):
        self.returncode = returncode
        self.stderr = stderr
        self.stdout = ""


def test_publish_redis_runs_docker_with_both_keys():
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append((cmd, kwargs["input"]))
        return FakeCompletedProcess()

    assert collect.publish_redis("{}", "line1\n", "db_net", "redis", "pw", run=fake_run) is True
    assert len(calls) == 2
    (cmd1, input1), (cmd2, input2) = calls
    assert cmd1[:6] == ["docker", "run", "--rm", "-i", "--network", "db_net"]
    assert cmd1[-1] == collect.REDIS_KEY_DATA and input1 == "{}"
    assert cmd2[-1] == collect.REDIS_KEY_HISTORY and input2 == "line1\n"


def test_publish_redis_does_not_put_password_in_argv():
    def fake_run(cmd, **kwargs):
        assert "pw" not in cmd  # 비밀번호는 argv가 아니라 환경변수(REDISCLI_AUTH)로만 전달
        assert kwargs["env"]["REDISCLI_AUTH"] == "pw"
        return FakeCompletedProcess()

    assert collect.publish_redis("{}", "l\n", "db_net", "redis", "pw", run=fake_run) is True


def test_publish_redis_failure_does_not_raise():
    def fake_run(cmd, **kwargs):
        return FakeCompletedProcess(returncode=1, stderr="연결 실패")

    assert collect.publish_redis("{}", "l\n", "db_net", "redis", "pw", run=fake_run) is False


def test_run_trending_still_saves_file_when_redis_fails(tmp_path, monkeypatch):
    monkeypatch.setenv("REDIS_HOST", "nowhere")
    monkeypatch.setattr(collect, "publish_redis", lambda *a, **k: False)
    path = tmp_path / "trending.json"
    assert collect.run_trending(["a"], path, "k", NOW, fake_trend) == 0
    assert path.exists() and (tmp_path / "trending-history.jsonl").exists()


def test_run_trending_calls_publish_redis_with_file_contents(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setenv("REDIS_HOST", "redis")
    monkeypatch.setattr(collect, "publish_redis",
                        lambda data, hist, network, host, pw, **k: calls.append((data, hist, network, host)) or True)
    path = tmp_path / "trending.json"
    collect.run_trending(["a"], path, "k", NOW, fake_trend)
    data, hist, network, host = calls[0]
    assert network == "db_net" and host == "redis"
    assert data == path.read_text(encoding="utf-8")
    assert hist == (tmp_path / "trending-history.jsonl").read_text(encoding="utf-8")
