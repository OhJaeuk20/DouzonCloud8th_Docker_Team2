import json
import threading

import pytest

from recipe_crawler.config import Config
from recipe_crawler.crawler import backfill, check_once, process_recipe, watch
from recipe_crawler.fetcher import FetchError, Page
from recipe_crawler.parser import is_usable, parse_list_page, parse_recipe
from recipe_crawler.storage import JsonlSink, SinkError, StateDB

LEGACY = """<html><head><title>김치찌개</title></head><body>
<div class="view2_summary"><h3>김치찌개 끓이는 법</h3><div class="view2_summary_in">묵은지로 끓이는 찌개</div>
<div class="view2_summary_info"><span class="view2_summary_info1">2인분</span>
<span class="view2_summary_info2">1시간 30분 이내</span><span class="view2_summary_info3">초급</span></div></div>
<div class="ready_ingre3"><b>[주재료]</b><ul>
<li><a class="ingre_list_name">김치 구매</a><span class="ingre_list_ea">1컵</span></li>
<li><a class="ingre_list_name">돼지고기</a><span class="ingre_list_ea">200g</span></li></ul></div>
<div class="view_step_cont media" id="stepdescr1">돼지고기를 5분 볶아요<img src="a.jpg"></div>
<div class="view_step_cont media" id="stepdescr2">김치와 물을 넣고 20분 끓여요</div>
<div class="view_tag"><a>#찌개</a><a>#김치</a></div></body></html>"""

JSONLD = """<html><head><script type="application/ld+json">
{"@context":"https://schema.org","@type":"Recipe","name":"계란말이","description":"부드러운 계란말이",
 "totalTime":"PT15M","recipeYield":"2인분","datePublished":"2026-12-05",
 "recipeIngredient":["계란 3개","대파 약간"],
 "recipeInstructions":[{"@type":"HowToStep","text":"계란을 풀어요"},{"@type":"HowToStep","text":"약불에서 3분 말아요"}],
 "author":{"name":"요리사"}}</script></head><body></body></html>"""

EMPTY = "<html><body><h3>점검 중</h3></body></html>"


def list_html(ids):
    return "<html>" + "".join(f'<a href="/recipe/{i}">r</a><a href="/recipe/{i}">dup</a>' for i in ids) + "</html>"


class FakeFetcher:
    """네트워크 없이 미리 정한 페이지를 돌려주는 대역."""

    def __init__(self, cfg, pages):
        self.cfg, self.pages, self.calls = cfg, pages, []

    def get(self, url):
        self.calls.append(url)
        v = self.pages.get(url)
        if isinstance(v, Exception):
            raise v
        if v is None:
            return Page(url, 404, "")
        return Page(url, 200, v)


@pytest.fixture
def cfg(tmp_path):
    return Config(data_dir=str(tmp_path), watch_interval=0.01, watch_jitter=0.0, backfill_workers=2)


def test_parse_list_dedup_and_order():
    assert parse_list_page(list_html([30, 20, 10])) == [30, 20, 10]


def test_parse_legacy():
    r = parse_recipe(1, "u", LEGACY)
    assert r["title"] == "김치찌개 끓이는 법"
    assert r["servings"] == 2 and r["cook_time_min"] == 90
    assert r["ingredients"][0] == {"group": "주재료", "name": "김치", "amount": "1컵", "note": "",
                                   "material_id": None, "is_seasoning": False}
    assert [s["minutes"] for s in r["steps"]] == [[5], [20]]
    assert r["steps"][0]["image"] == "a.jpg" and r["tags"] == ["찌개", "김치"]
    assert is_usable(r)


def test_parse_jsonld():
    r = parse_recipe(2, "u", JSONLD)
    assert r["title"] == "계란말이" and r["cook_time_min"] == 15 and r["servings"] == 2
    assert len(r["ingredients"]) == 2 and r["steps"][1]["minutes"] == [3]
    assert r["parse_flags"]["steps"] == "jsonld" and is_usable(r)
    assert r["image_url"] is None and r["parse_flags"]["image_url"] == "missing"  # JSONLD에 image가 없음


def test_image_url_from_jsonld_string():
    html = JSONLD.replace('"datePublished":"2026-12-05",', '"datePublished":"2026-12-05","image":"https://img/a.jpg",')
    r = parse_recipe(2, "u", html)
    assert r["image_url"] == "https://img/a.jpg" and r["parse_flags"]["image_url"] == "jsonld"


def test_image_url_from_jsonld_image_object_list():
    html = JSONLD.replace('"datePublished":"2026-12-05",',
                          '"datePublished":"2026-12-05","image":[{"@type":"ImageObject","url":"https://img/b.jpg"}],')
    r = parse_recipe(2, "u", html)
    assert r["image_url"] == "https://img/b.jpg"


def test_image_url_falls_back_to_og_image():
    html = LEGACY.replace("</head>", '<meta property="og:image" content="https://img/c.jpg"></head>')
    r = parse_recipe(1, "u", html)
    assert r["image_url"] == "https://img/c.jpg" and r["parse_flags"]["image_url"] == "html"


def test_empty_page_is_not_usable():
    assert not is_usable(parse_recipe(3, "u", EMPTY))


def test_process_saves_and_marks(cfg, tmp_path):
    db, sink = StateDB(str(tmp_path / "s.db")), JsonlSink(cfg.data_dir)
    db.add_discovered([2])
    f = FakeFetcher(cfg, {cfg.recipe_url(2): JSONLD})
    assert process_recipe(2, cfg, f, db, sink)
    assert db.counts() == {"done": 1}
    lines = [json.loads(l) for p in (tmp_path / "out").glob("*.jsonl") for l in p.read_text(encoding="utf-8").splitlines()]
    assert lines[0]["recipe_id"] == 2


def test_unparsable_is_failed_not_saved(cfg, tmp_path):
    db, sink = StateDB(str(tmp_path / "s.db")), JsonlSink(cfg.data_dir)
    db.add_discovered([5])
    f = FakeFetcher(cfg, {cfg.recipe_url(5): EMPTY})
    assert not process_recipe(5, cfg, f, db, sink)
    assert not list((tmp_path / "out").glob("*.jsonl"))
    assert db.counts() == {"pending": 1}


def test_gone_and_fetch_error(cfg, tmp_path):
    db, sink = StateDB(str(tmp_path / "s.db")), JsonlSink(cfg.data_dir)
    db.add_discovered([7, 8])
    f = FakeFetcher(cfg, {cfg.recipe_url(8): FetchError("boom")})
    process_recipe(7, cfg, f, db, sink)   # 404
    process_recipe(8, cfg, f, db, sink)   # 오류
    assert db.counts() == {"gone": 1, "pending": 1}


def test_sink_error_fails_recipe_without_crashing(cfg, tmp_path):
    """sink(예: Kafka)가 재시도를 다 쓰고 SinkError를 내도, 그 레시피만 실패 처리하고 수집은 안 죽는다."""

    class FailingSink:
        def write(self, rec, raw_html=None):
            raise SinkError("브로커 연결 안 됨")

    db = StateDB(str(tmp_path / "s.db"))
    db.add_discovered([9])
    f = FakeFetcher(cfg, {cfg.recipe_url(9): JSONLD})
    assert not process_recipe(9, cfg, f, db, FailingSink())
    assert db.counts() == {"pending": 1}


def test_backfill_all_pages_and_resume(cfg, tmp_path):
    db, sink = StateDB(str(tmp_path / "s.db")), JsonlSink(cfg.data_dir)
    pages = {cfg.list_url(1): list_html([30, 20]), cfg.list_url(2): list_html([10, 5]), cfg.list_url(3): list_html([])}
    for i in (30, 20, 10, 5):
        pages[cfg.recipe_url(i)] = JSONLD
    f = FakeFetcher(cfg, pages)
    assert backfill(cfg, f, db, sink, threading.Event())
    assert db.counts() == {"done": 4} and db.get_kv("backfill_done") == "1"
    calls = len(f.calls)
    assert backfill(cfg, f, db, sink, threading.Event())   # 이미 끝났으면 요청 없음
    assert len(f.calls) == calls


def test_backfill_interrupted_then_resumed(cfg, tmp_path):
    db, sink = StateDB(str(tmp_path / "s.db")), JsonlSink(cfg.data_dir)
    pages = {cfg.list_url(1): list_html([30, 20]), cfg.list_url(2): list_html([10]), cfg.list_url(3): list_html([])}
    for i in (30, 20, 10):
        pages[cfg.recipe_url(i)] = JSONLD
    stop = threading.Event()
    f = FakeFetcher(cfg, pages)
    stop.set()                                   # 시작하자마자 중단
    assert backfill(cfg, f, db, sink, stop) is False
    assert backfill(cfg, FakeFetcher(cfg, pages), db, sink, threading.Event())
    assert db.counts() == {"done": 3}


def test_watch_detects_new_recipe(cfg, tmp_path):
    db, sink = StateDB(str(tmp_path / "s.db")), JsonlSink(cfg.data_dir)
    db.add_discovered([30, 20]); db.mark_done(30); db.mark_done(20)
    pages = {cfg.list_url(1): list_html([40, 30, 20]), cfg.recipe_url(40): JSONLD}
    stop = threading.Event()

    class StoppingFetcher(FakeFetcher):
        def get(self, url):
            p = super().get(url)
            if url == cfg.recipe_url(40):
                stop.set()                       # 신규를 가져오면 종료
            return p

    watch(cfg, StoppingFetcher(cfg, pages), db, sink, stop)
    assert db.counts() == {"done": 3} and db.known(40)


def test_check_once_runs_a_single_pass_without_looping(cfg, tmp_path):
    """watch()처럼 계속 돌지 않고, 한 번만 확인하고 바로 끝난다(매일 cron으로 띄우는 용도)."""
    db, sink = StateDB(str(tmp_path / "s.db")), JsonlSink(cfg.data_dir)
    db.add_discovered([30, 20]); db.mark_done(30); db.mark_done(20)
    pages = {cfg.list_url(1): list_html([40, 30, 20]), cfg.recipe_url(40): JSONLD}
    f = FakeFetcher(cfg, pages)

    found = check_once(cfg, f, db, sink)
    assert found == 1
    assert db.counts() == {"done": 3} and db.known(40)
    assert f.calls.count(cfg.list_url(1)) == 1  # 딱 한 번만 확인했다


def test_watch_survives_list_error(cfg, tmp_path):
    db, sink = StateDB(str(tmp_path / "s.db")), JsonlSink(cfg.data_dir)
    stop = threading.Event()
    seq = iter([FetchError("일시 오류"), list_html([9])])
    pages = {cfg.recipe_url(9): JSONLD}

    class Flaky(FakeFetcher):
        def get(self, url):
            if url == cfg.list_url(1):
                v = next(seq)
                if isinstance(v, Exception):
                    raise v
                return Page(url, 200, v)
            stop.set()
            return super().get(url)

    watch(cfg, Flaky(cfg, pages), db, sink, stop)
    assert db.counts() == {"done": 1}


def test_invisible_chars_removed():
    html = LEGACY.replace("묵은지로 끓이는 찌개", "묵은지로​ 끓이는 찌개﻿").replace("1컵", "1​컵")
    r = parse_recipe(9, "u", html)
    assert r["intro"] == "묵은지로 끓이는 찌개"
    assert r["ingredients"][0]["amount"] == "1컵"
    for field in (r["title"], r["intro"]):
        assert "​" not in field and "﻿" not in field


# ---------------------------------------------------------------- 실제 페이지 고정 자료 (파서 v2)
import gzip
import os

FIX = os.path.join(os.path.dirname(__file__), "fixtures")


def _real(rid):
    with gzip.open(os.path.join(FIX, f"{rid}.html.gz"), "rt", encoding="utf-8") as fh:
        return parse_recipe(rid, f"https://www.10000recipe.com/recipe/{rid}", fh.read())


def test_real_note_is_separated_from_name_and_material_id_read():
    r = _real(7081081)
    spaghetti = next(i for i in r["ingredients"] if i["name"] == "스파게티면")
    assert spaghetti["note"] == "500원 동전크기"
    assert spaghetti["material_id"] == 743
    assert spaghetti["amount"] == "2묶음"
    assert not any("동전" in i["name"] for i in r["ingredients"])  # 메모가 이름에 섞이지 않음


def test_real_missing_material_id_is_none():
    r = _real(7081088)
    topping = next(i for i in r["ingredients"] if i["name"] == "토핑")
    assert topping["material_id"] is None
    assert next(i for i in r["ingredients"] if i["name"] == "소면")["material_id"] == 527


def test_real_views_ld_ingredients_no_author_version():
    r = _real(7081076)
    assert r["views"] == 715
    assert r["ingredients_ld"][0] == "어묵 90g"
    assert "author" not in r
    assert r["parser_version"] == 2
    assert "reviews" not in r and "reviews" not in r["parse_flags"]  # 후기는 수집하지 않는다


def test_seasoning_group_flag():
    html = ('<div class="ready_ingre3" id="divConfirmedMaterialArea"><ul><b class="ready_ingre3_tt">[양념 재료]</b>'
            '<li><div class="ingre_list_name"><a href="javascript:viewMaterial(\'5\');">간장</a></div>'
            '<span class="ingre_list_ea">2T</span></li></ul></div>')
    r = parse_recipe(1, "u", "<html><body>" + html + "</body></html>")
    assert r["ingredients"][0]["is_seasoning"] is True and r["ingredients"][0]["material_id"] == 5


def test_strip_reviews_keeps_other_parts():
    from recipe_crawler.parser import strip_reviews
    html = ('<html><body><div id="a">앞</div>'
            '<div class="view_reply"><div class="reply_tit">포토 리뷰 1</div><div class="reply_list"><div>x</div>사진</div></div>'
            '<div class="view_reply"><div class="reply_tit">요리 후기 2 유용한</div><div class="reply_list">맛있어요</div></div>'
            '<div class="view_reply"><div class="reply_tit">댓글 0</div></div><div id="b">뒤</div></body></html>')
    out = strip_reviews(html)
    assert "사진" not in out and "맛있어요" not in out and "reply_tit\">댓글" in out
    assert '<div id="a">앞</div>' in out and '<div id="b">뒤</div></body></html>' in out
    assert strip_reviews(out) == out  # 두 번 해도 같다


def test_process_recipe_attaches_category_when_enabled(tmp_path):
    cfg = Config(data_dir=str(tmp_path))
    db = StateDB(str(tmp_path / "state.db"))
    sink = JsonlSink(str(tmp_path))

    class Cat:
        def __init__(self, on): self.on = on
        def ready(self): return self.on
        def lookup(self, rid): return ("63", "밑반찬") if rid == 2 else None

    for rid, on in ((2, True), (3, True), (4, False)):
        f = FakeFetcher(cfg, {cfg.recipe_url(rid): JSONLD})
        assert process_recipe(rid, cfg, f, db, sink, Cat(on))
    sink.close()
    import glob
    rows = {r["recipe_id"]: r for fn in glob.glob(str(tmp_path / "out" / "*.jsonl"))
            for r in map(json.loads, open(fn, encoding="utf-8"))}
    assert (rows[2]["category"], rows[2]["category_code"]) == ("밑반찬", "63")
    assert rows[3]["category"] is None and rows[3]["category_code"] is None   # 켜졌는데 못 찾음
    assert "category" not in rows[4]                                            # 꺼져 있으면 칸 자체가 없음
