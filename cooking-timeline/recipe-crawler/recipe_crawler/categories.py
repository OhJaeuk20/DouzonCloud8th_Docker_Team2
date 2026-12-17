"""분류별 목록 페이지를 훑어 (recipe_id, 분류)를 CSV로 저장한다.

레시피 상세 페이지에는 분류가 없어서, 사이트의 분류 필터(종류별·상황별·재료별·방법별)로 목록을 따로 받아야 한다.
결과는 DATA_DIR/categories/recipe_categories.csv (recipe_id, group, code, name).
- 중단 후 다시 실행하면 이어서 진행한다 (진행 상황: categories/progress.json).
- 새 글이 앞쪽에 끼어들어 쪽이 밀리면 같은 번호가 두 번 나올 수 있으므로, 쓸 때는 (recipe_id, group) 기준으로 중복을 지운다.
- 본 수집기와 동시에 돌리면 요청이 겹치므로 기본적으로 거부한다.
"""
from __future__ import annotations

import csv
import json
import logging
import os
import re
import threading
import time
from pathlib import Path

from bs4 import BeautifulSoup

from .config import Config
from .fetcher import FetchError, Fetcher
from .parser import parse_list_page

log = logging.getLogger(__name__)

RESUME_OVERLAP_PAGES = 2
# 등록일 2021-01-01 이후 글의 가장 작은 번호(2021년 구간은 번호 6949737부터). 2020년 글이 조금 섞이는 구간이라 번호로 자르면 2020년 말 글이 일부 포함된다.
DEFAULT_MIN_ID = 6949737
GOTO_RE = re.compile(r"goSearchRecipe\('(cat\d)','(\d*)'\)")
TOTAL_RE = re.compile(r"총\s*(?:<b>)?\s*([\d,]+)")


def parse_filters(html: str) -> dict[str, tuple[str, list[tuple[str, str]]]]:
    """목록 페이지의 분류 필터 → {묶음 이름: (cat 파라미터, [(코드, 이름), ...])}. '전체'는 뺀다."""
    out: dict[str, tuple[str, list[tuple[str, str]]]] = {}
    soup = BeautifulSoup(html, "lxml")
    for row in soup.select("div.cf2_row"):
        label = row.select_one(".cf2_label")
        if not label:
            continue
        param, items = None, []
        for a in row.select(".cate_list a[href]"):
            m = GOTO_RE.search(a["href"])
            if m and m.group(2):
                param = m.group(1)
                items.append((m.group(2), a.get_text(strip=True)))
        if param and items:
            out[label.get_text(strip=True)] = (param, items)
    return out


def parse_total(html: str) -> int | None:
    m = TOTAL_RE.search(html)
    return int(m.group(1).replace(",", "")) if m else None


def crawler_running() -> list[int]:
    """본 수집기(all/backfill/watch)가 떠 있는 프로세스 번호. /proc이 없으면(Windows 등) 빈 목록."""
    pids = []
    try:
        for p in Path("/proc").iterdir():
            if p.name.isdigit() and int(p.name) != os.getpid():
                args = (p / "cmdline").read_bytes().split(b"\0")
                if b"recipe_crawler" in args and any(a in args for a in (b"all", b"backfill", b"watch")):
                    pids.append(int(p.name))
    except OSError:
        pass
    return pids


def _list_url(cfg: Config, param: str, code: str, page: int) -> str:
    return f"{cfg.base_url}{cfg.list_path}?{param}={code}&order={cfg.list_order}&page={page}"


def collect(cfg: Config, fetcher: Fetcher, groups: list[str], stop: threading.Event, min_id: int = 0) -> dict:
    """min_id: 이 번호보다 작은 레시피는 저장하지 않고, 한 쪽이 전부 그보다 작으면 그 분류를 끝낸다 (목록이 최신순이라서)."""
    out_dir = Path(cfg.data_dir) / "categories"
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path, prog_path = out_dir / "recipe_categories.csv", out_dir / "progress.json"
    progress = json.loads(prog_path.read_text(encoding="utf-8")) if prog_path.exists() else {}

    filters = parse_filters(fetcher.get(cfg.list_url(1)).text)
    unknown = [g for g in groups if g not in filters]
    if unknown:
        raise SystemExit(f"사이트에서 찾지 못한 분류 묶음: {unknown} (있는 것: {list(filters)})")

    new_file = not csv_path.exists()
    with open(csv_path, "a", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        if new_file:
            w.writerow(["recipe_id", "group", "code", "name"])
        for group in groups:
            param, items = filters[group]
            for code, name in items:
                key = f"{group}:{code}"
                st = progress.get(key, {})
                if st.get("min_id", 0) > min_id:  # 예전에 더 좁게 받았으면 다시 받는다
                    st = {}
                if st.get("done"):
                    continue
                st["min_id"] = min_id
                page = max(1, st.get("next_page", 1) - RESUME_OVERLAP_PAGES)
                rows = st.get("rows", 0)
                while not stop.is_set():
                    resp = fetcher.get(_list_url(cfg, param, code, page))
                    ids = parse_list_page(resp.text) if resp.status == 200 else []
                    if page == 1:
                        st["expected"] = parse_total(resp.text)
                    if not ids:
                        st["done"] = True
                        break
                    kept = [i for i in ids if i >= min_id]
                    if not kept:  # 이 쪽이 전부 더 옛날 글: 이후 쪽은 볼 필요 없음
                        st["done"] = True
                        break
                    w.writerows([i, group, code, name] for i in kept)
                    fh.flush()
                    rows += len(kept)
                    page += 1
                    st.update(next_page=page, rows=rows)
                    progress[key] = st
                    prog_path.write_text(json.dumps(progress, ensure_ascii=False), encoding="utf-8")
                progress[key] = st
                prog_path.write_text(json.dumps(progress, ensure_ascii=False), encoding="utf-8")
                if st.get("done"):
                    log.info("%s %s: %d건 (번호 %d 이상, 사이트 전체 표시 %s건)", group, name, rows, min_id, st.get("expected"))
                else:
                    return progress
    return progress


def load_unique(csv_path: str | Path) -> dict[tuple[int, str], tuple[str, str]]:
    """(recipe_id, 묶음) → (코드, 이름). 중복 줄은 하나로."""
    with open(csv_path, encoding="utf-8") as fh:
        return {(int(r["recipe_id"]), r["group"]): (r["code"], r["name"]) for r in csv.DictReader(fh)}


MERGED_NAME = Path("merged") / "recipes-with-category.jsonl"
ANNOTATED_FLAG = Path("categories") / "annotated"  # merge_category.py --in-place 가 끝나면 만든다
GROUP_SIZE = {"종류별": 17}


class Categorizer:
    """신규 글에 종류별 분류를 붙인다.

    분류 수집(종류별 17개 모두 완료)과 합치기(merged 파일 생성 또는 --in-place 갱신 완료 표시)가 끝난 뒤에만 켜진다(ready).
    새 글은 분류 목록 1쪽의 맨 위에 바로 나타나므로, 모르는 번호가 오면 17개 분류의 1쪽을 읽어 찾는다.
    찾은 (번호, 분류)는 recipe_categories.csv에도 덧붙여 분류 CSV가 계속 최신으로 유지된다.
    """

    TTL = 30.0  # 이 시간 안에는 같은 분류 1쪽을 다시 읽지 않는다(여러 글이 연달아 올라올 때)

    def __init__(self, cfg: Config, fetcher: Fetcher, group: str = "종류별", clock=time.monotonic):
        self.cfg, self.fetcher, self.group, self.clock = cfg, fetcher, group, clock
        self.dir = Path(cfg.data_dir)
        self._map: dict[int, tuple[str, str]] = {}
        self._known: set[int] | None = None
        self._items: list[tuple[str, str]] | None = None
        self._param = "cat4"
        self._fetched_at: float | None = None
        self._ready_at = -1e9
        self._ready = False

    def ready(self) -> bool:
        now = self.clock()
        if self._ready or now - self._ready_at < 60:
            return self._ready
        self._ready_at = now
        prog = self.dir / "categories" / "progress.json"
        try:
            st = {k: v for k, v in json.loads(prog.read_text(encoding="utf-8")).items() if k.startswith(self.group + ":")}
        except (OSError, ValueError):
            st = {}
        self._ready = (len(st) >= GROUP_SIZE.get(self.group, 1) and all(v.get("done") for v in st.values())
                       and ((self.dir / MERGED_NAME).exists() or (self.dir / ANNOTATED_FLAG).exists()))
        if self._ready:
            log.info("분류 수집·합치기가 끝나서, 이제부터 새 글에 분류를 붙입니다")
        return self._ready

    def lookup(self, rid: int) -> tuple[str, str] | None:
        """(코드, 이름). 못 찾으면 None."""
        if rid not in self._map and (self._fetched_at is None or self.clock() - self._fetched_at >= self.TTL):
            self._refresh()
        return self._map.get(rid)

    def _refresh(self) -> None:
        try:
            if self._items is None:
                f = parse_filters(self.fetcher.get(self.cfg.list_url(1)).text)
                self._param, self._items = f[self.group]
            found: list[tuple[int, str, str]] = []
            for code, name in self._items:
                resp = self.fetcher.get(_list_url(self.cfg, self._param, code, 1))
                if resp.status == 200:
                    found += [(i, code, name) for i in parse_list_page(resp.text)]
        except (FetchError, KeyError) as e:
            log.warning("분류 조회 실패(이번 글은 분류 없이 저장): %s", e)
            return
        self._fetched_at = self.clock()
        csv_path = self.dir / "categories" / "recipe_categories.csv"
        if self._known is None:
            self._known = {int(r["recipe_id"]) for r in csv.DictReader(open(csv_path, encoding="utf-8")) if r["group"] == self.group}
        with open(csv_path, "a", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            for i, code, name in found:
                self._map[i] = (code, name)
                if i not in self._known:
                    self._known.add(i)
                    w.writerow([i, self.group, code, name])
