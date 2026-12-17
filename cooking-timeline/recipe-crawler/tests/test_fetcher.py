import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from recipe_crawler import fetcher as fmod
from recipe_crawler.config import Config
from recipe_crawler.fetcher import FetchError, Fetcher, RobotsDisallowed

HITS = {}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        HITS[self.path] = HITS.get(self.path, 0) + 1
        if self.path == "/robots.txt":
            body, code = "User-agent: *\nDisallow: /private\nCrawl-delay: 0\n", 200
        elif self.path == "/ok":
            body, code = "안녕", 200
        elif self.path == "/flaky":
            code, body = (503, "") if HITS[self.path] < 3 else (200, "회복")
        elif self.path == "/gone":
            body, code = "", 404
        elif self.path == "/forbidden":
            body, code = "", 403
        elif self.path == "/flaky403":
            code, body = (403, "") if HITS[self.path] < 3 else (200, "회복")
        else:
            body, code = "x", 200
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(body.encode())


@pytest.fixture(scope="module")
def server():
    s = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_port}"
    s.shutdown()


@pytest.fixture
def f(server, monkeypatch):
    monkeypatch.setattr(fmod.time, "sleep", lambda s: None)
    HITS.clear()
    return Fetcher(Config(base_url=server, max_retries=4, backfill_interval=0.0, timeout=3), interval=0.0), server


def test_ok_and_utf8(f):
    fe, base = f
    assert fe.get(base + "/ok").text == "안녕"


def test_retry_then_success(f):
    fe, base = f
    assert fe.get(base + "/flaky").text == "회복" and HITS["/flaky"] == 3


def test_404_is_returned_not_raised(f):
    fe, base = f
    assert fe.get(base + "/gone").status == 404


def test_403_retries_and_slows_down_then_succeeds(f):
    fe, base = f
    before = fe.limiter.interval
    assert fe.get(base + "/flaky403").text == "회복" and HITS["/flaky403"] == 3
    assert fe.limiter.interval > before  # 403을 맞아서 전역 간격이 늘어났어야 함


def test_403_raises_after_exhausting_retries():
    import recipe_crawler.fetcher as fmod2

    fmod2.time.sleep = lambda s: None
    server_fe = Fetcher(Config(base_url="http://127.0.0.1:1", max_retries=2, backfill_interval=0.0,
                                forbidden_cooldown_sec=0.0, respect_robots=False, timeout=3), interval=0.0)

    class Resp:
        status_code = 403
        headers = {}

    server_fe.session.get = lambda *a, **kw: Resp()
    with pytest.raises(FetchError):
        server_fe.get("http://127.0.0.1:1/forbidden")


def test_robots_disallow(f):
    fe, base = f
    with pytest.raises(RobotsDisallowed):
        fe.get(base + "/private/x")
    assert "/private/x" not in HITS
