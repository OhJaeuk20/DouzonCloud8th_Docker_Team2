import threading

from recipe_crawler.categories import collect, load_unique, parse_filters, parse_total
from recipe_crawler.config import Config
from recipe_crawler.fetcher import Page

FILTERS = """<html><body>총 <b>3</b>개
<div class="cf2_row"><div class="cf2_label">종류별</div><div class="cate_list">
<a href="javascript:goSearchRecipe('cat4','')" class="cf2_all active">전체</a>
<a href="javascript:goSearchRecipe('cat4','63')">밑반찬</a><a href="javascript:goSearchRecipe('cat4','60')">디저트</a></div></div>
<div class="cf2_row"><div class="cf2_label">상황별</div><div class="cate_list">
<a href="javascript:goSearchRecipe('cat2','12')">일상</a></div></div>
<div class="cf2_row"><div class="cf2_label">테마별</div><div class="cate_list"></div></div></body></html>"""


def ids_html(ids):
    return "<html>" + "".join(f'<a href="/recipe/{i}">r</a>' for i in ids) + "</html>"


class Fake:
    def __init__(self, cfg, pages):
        self.cfg, self.pages, self.calls = cfg, pages, []

    def get(self, url):
        self.calls.append(url)
        if "cat" not in url.split("?")[1].split("&")[0]:  # 필터를 읽는 첫 목록
            return Page(url, 200, FILTERS)
        return Page(url, 200, self.pages.get(url.split("?")[1], ids_html([])))


def cfg_for(tmp_path):
    return Config(data_dir=str(tmp_path))


def test_parse_filters_and_total():
    f = parse_filters(FILTERS)
    assert f["종류별"] == ("cat4", [("63", "밑반찬"), ("60", "디저트")])
    assert f["상황별"][0] == "cat2" and "테마별" not in f
    assert parse_total(FILTERS) == 3 and parse_total("없음") is None


def test_collect_and_resume(tmp_path):
    cfg = cfg_for(tmp_path)
    pages = {"cat4=63&order=date&page=1": ids_html([1, 2]), "cat4=63&order=date&page=2": ids_html([3]),
             "cat4=60&order=date&page=1": ids_html([4])}
    stop = threading.Event()
    f = Fake(cfg, pages)
    progress = collect(cfg, f, ["종류별"], stop)
    assert all(v["done"] for v in progress.values())
    rows = load_unique(tmp_path / "categories" / "recipe_categories.csv")
    assert rows == {(1, "종류별"): ("63", "밑반찬"), (2, "종류별"): ("63", "밑반찬"),
                    (3, "종류별"): ("63", "밑반찬"), (4, "종류별"): ("60", "디저트")}
    before = len(f.calls)
    collect(cfg, f, ["종류별"], stop)  # 다 끝났으면 목록 첫 쪽만 읽고 끝
    assert len(f.calls) == before + 1


def test_stop_midway_then_resume_without_loss(tmp_path):
    cfg = cfg_for(tmp_path)
    pages = {"cat4=63&order=date&page=1": ids_html([1, 2]), "cat4=63&order=date&page=2": ids_html([3, 4]),
             "cat4=63&order=date&page=3": ids_html([5]), "cat4=60&order=date&page=1": ids_html([6])}
    stop = threading.Event()

    class StopAfter(Fake):
        def get(self, url):
            if "page=2" in url and "cat4=63" in url:
                stop.set()
            return super().get(url)

    collect(cfg, StopAfter(cfg, pages), ["종류별"], stop)
    stop.clear()
    collect(cfg, Fake(cfg, pages), ["종류별"], stop)
    rows = load_unique(tmp_path / "categories" / "recipe_categories.csv")
    assert {r for r, _ in rows} == {1, 2, 3, 4, 5, 6}


def test_unknown_group(tmp_path):
    import pytest
    with pytest.raises(SystemExit):
        collect(cfg_for(tmp_path), Fake(cfg_for(tmp_path), {}), ["없는분류"], threading.Event())


def test_min_id_cuts_old_pages_and_rows(tmp_path):
    cfg = cfg_for(tmp_path)
    pages = {"cat4=63&order=date&page=1": ids_html([9, 8]), "cat4=63&order=date&page=2": ids_html([7, 3]),
             "cat4=63&order=date&page=3": ids_html([2, 1]), "cat4=60&order=date&page=1": ids_html([6])}
    f = Fake(cfg, pages)
    progress = collect(cfg, f, ["종류별"], threading.Event(), min_id=5)
    rows = load_unique(tmp_path / "categories" / "recipe_categories.csv")
    assert {r for r, _ in rows} == {9, 8, 7, 6}  # 3은 옛날 글이라 빠짐
    assert not any("page=4" in u for u in f.calls) and sum("cat4=63" in u for u in f.calls) == 3  # 3쪽에서 멈춤
    assert progress["종류별:63"]["min_id"] == 5


def test_wider_min_id_redoes_finished_category(tmp_path):
    cfg = cfg_for(tmp_path)
    pages = {"cat4=63&order=date&page=1": ids_html([9, 3]), "cat4=60&order=date&page=1": ids_html([])}
    collect(cfg, Fake(cfg, pages), ["종류별"], threading.Event(), min_id=5)
    collect(cfg, Fake(cfg, pages), ["종류별"], threading.Event(), min_id=0)
    rows = load_unique(tmp_path / "categories" / "recipe_categories.csv")
    assert {r for r, _ in rows} == {9, 3}


def _ready_dir(tmp_path, done=17):
    (tmp_path / "categories").mkdir()
    (tmp_path / "categories" / "recipe_categories.csv").write_text("recipe_id,group,code,name\n1,종류별,63,밑반찬\n", encoding="utf-8")
    import json
    (tmp_path / "categories" / "progress.json").write_text(
        json.dumps({f"종류별:{i}": {"done": True} for i in range(done)}), encoding="utf-8")
    (tmp_path / "merged").mkdir()
    (tmp_path / "merged" / "recipes-with-category.jsonl").write_text("", encoding="utf-8")


def test_categorizer_waits_until_collection_and_merge_done(tmp_path):
    from recipe_crawler.categories import Categorizer
    cfg = cfg_for(tmp_path)
    assert not Categorizer(cfg, Fake(cfg, {})).ready()  # 아무 기록 없음
    _ready_dir(tmp_path, done=16)
    assert not Categorizer(cfg, Fake(cfg, {})).ready()  # 17개 미만
    _ready_dir_ok = tmp_path / "categories" / "progress.json"
    import json
    _ready_dir_ok.write_text(json.dumps({f"종류별:{i}": {"done": True} for i in range(17)}), encoding="utf-8")
    (tmp_path / "merged" / "recipes-with-category.jsonl").unlink()
    assert not Categorizer(cfg, Fake(cfg, {})).ready()  # 합친 파일이 없음
    (tmp_path / "merged" / "recipes-with-category.jsonl").write_text("", encoding="utf-8")
    assert Categorizer(cfg, Fake(cfg, {})).ready()


def test_categorizer_lookup_caches_and_appends_csv(tmp_path):
    from recipe_crawler.categories import Categorizer
    cfg = cfg_for(tmp_path)
    _ready_dir(tmp_path)
    pages = {"cat4=63&order=date&page=1": ids_html([5, 1]), "cat4=60&order=date&page=1": ids_html([6])}
    f = Fake(cfg, pages)
    t = [0.0]
    c = Categorizer(cfg, f, clock=lambda: t[0])
    assert c.lookup(5) == ("63", "밑반찬") and c.lookup(6) == ("60", "디저트")
    calls = len(f.calls)
    assert c.lookup(5) == ("63", "밑반찬") and len(f.calls) == calls          # 캐시
    assert c.lookup(99) is None and len(f.calls) == calls                      # TTL 안에는 다시 안 읽음
    t[0] = 100
    assert c.lookup(99) is None and len(f.calls) > calls                       # TTL 뒤에는 다시 읽음
    rows = load_unique(tmp_path / "categories" / "recipe_categories.csv")
    assert {r for r, _ in rows} == {1, 5, 6}                                   # 새 번호만 CSV에 덧붙음(1은 이미 있었음)


def test_categorizer_failure_is_not_fatal(tmp_path):
    from recipe_crawler.categories import Categorizer
    from recipe_crawler.fetcher import FetchError
    cfg = cfg_for(tmp_path)
    _ready_dir(tmp_path)

    class Boom(Fake):
        def get(self, url):
            if "cat4" in url:
                raise FetchError("시험")
            return super().get(url)

    assert Categorizer(cfg, Boom(cfg, {})).lookup(5) is None


def test_categorizer_ready_with_annotated_flag_without_merged_file(tmp_path):
    from recipe_crawler.categories import Categorizer
    cfg = cfg_for(tmp_path)
    _ready_dir(tmp_path)
    (tmp_path / "merged" / "recipes-with-category.jsonl").unlink()
    assert not Categorizer(cfg, Fake(cfg, {})).ready()
    (tmp_path / "categories" / "annotated").write_text("ok", encoding="utf-8")
    assert Categorizer(cfg, Fake(cfg, {})).ready()
