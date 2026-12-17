"""HTML 파서.

사이트 구조가 바뀌어도 버티도록 두 단계로 읽는다.
  1) JSON-LD(schema.org Recipe)가 있으면 그것을 우선 사용
  2) 없는 항목은 CSS 선택자 후보를 차례로 시도 (옛 구조 → 일반 구조)
어느 항목을 어떻게 읽었는지는 parse_flags에 남기므로, 비는 항목이 생기면 diagnose로 바로 알 수 있다.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any

from bs4 import BeautifulSoup

RECIPE_LINK_RE = re.compile(r"/recipe/(\d+)(?:[/?#]|$)")
MIN_RE = re.compile(r"(\d+)\s*분")
HOUR_RE = re.compile(r"(\d+)\s*시간")


# 눈에 보이지 않는 문자(제로폭 공백, 단어 결합자, BOM)는 검색·비교를 방해하므로 제거한다.
INVISIBLE_RE = re.compile("[\u200b\u200c\u200d\u2060\ufeff]")


def _clean(s: str | None) -> str:
    s = INVISIBLE_RE.sub("", s or "")
    return re.sub(r"\s+", " ", s).strip()   # \s에는 줄바꿈과 \xa0(줄바꿈 없는 공백)도 포함


# ---------------------------------------------------------------- 목록 페이지
def parse_list_page(html: str) -> list[int]:
    """목록 페이지에서 등장 순서대로 레시피 ID를 뽑는다 (중복 제거)."""
    soup = BeautifulSoup(html, "lxml")
    ids: list[int] = []
    seen: set[int] = set()
    for a in soup.find_all("a", href=True):
        m = RECIPE_LINK_RE.search(a["href"])
        if not m:
            continue
        rid = int(m.group(1))
        if rid not in seen:
            seen.add(rid)
            ids.append(rid)
    return ids


# ---------------------------------------------------------------- 상세 페이지
def _jsonld_recipe(soup: BeautifulSoup) -> dict[str, Any] | None:
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.string or tag.get_text() or "")
        except (ValueError, TypeError):
            continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            node = stack.pop()
            if isinstance(node, dict):
                t = node.get("@type")
                if t == "Recipe" or (isinstance(t, list) and "Recipe" in t):
                    return node
                stack.extend(v for v in node.values() if isinstance(v, (dict, list)))
            elif isinstance(node, list):
                stack.extend(node)
    return None


def _iso_duration_to_min(s: str | None) -> int | None:
    if not s:
        return None
    m = re.fullmatch(r"P(?:\d+D)?T?(?:(\d+)H)?(?:(\d+)M)?", s.strip())
    if not m or not (m.group(1) or m.group(2)):
        return None
    return int(m.group(1) or 0) * 60 + int(m.group(2) or 0)


def _text_to_min(s: str) -> int | None:
    """'20분 이내', '1시간 30분' 같은 표기를 분으로."""
    if not s:
        return None
    h = HOUR_RE.search(s)
    m = MIN_RE.search(s)
    if not (h or m):
        return None
    return (int(h.group(1)) * 60 if h else 0) + (int(m.group(1)) if m else 0)


def _servings_to_int(s: str) -> int | None:
    m = re.search(r"(\d+)", s or "")
    return int(m.group(1)) if m else None


def _first_text(soup: BeautifulSoup, selectors: list[str]) -> str:
    for sel in selectors:
        el = soup.select_one(sel)
        if el and _clean(el.get_text()):
            return _clean(el.get_text())
    return ""


def _steps_from_jsonld(node: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []

    def walk(items: Any) -> None:
        if isinstance(items, dict):
            items = [items]
        for it in items or []:
            if isinstance(it, str):
                out.append({"text": _clean(it), "image": None})
            elif isinstance(it, dict):
                if it.get("itemListElement"):
                    walk(it["itemListElement"])
                else:
                    img = it.get("image")
                    if isinstance(img, dict):
                        img = img.get("url")
                    elif isinstance(img, list):
                        img = img[0] if img else None
                    out.append({"text": _clean(it.get("text") or it.get("name")), "image": img})

    walk(node.get("recipeInstructions"))
    return [s for s in out if s["text"]]


def _steps_from_html(soup: BeautifulSoup) -> list[dict[str, Any]]:
    steps: list[dict[str, Any]] = []
    blocks = soup.select("div.view_step_cont")
    if not blocks:
        blocks = soup.select("[id^=stepdescr]")
    for b in blocks:
        # 단계 설명 아래의 '재료/도구' 같은 부가 요소는 텍스트에서 제외
        for junk in b.select("script, style"):
            junk.decompose()
        text = _clean(b.get_text(" "))
        img = b.find("img")
        if text:
            steps.append({"text": text, "image": img.get("src") if img else None})
    return steps


MATERIAL_RE = re.compile(r"viewMaterial\(\s*'?(\d+)'?\s*\)")
SEASONING_GROUP_RE = re.compile(r"양념|소스|드레싱|조미|시즈닝")
PARSER_VERSION = 2


def _own_text(el: Any) -> str:
    """el 안의 글자 중 span/p(메모) 안에 있는 것은 빼고 모은다. (<a>스파게티면 <span>500원 동전크기</span></a> → 스파게티면)"""
    parts: list[str] = []
    for t in el.find_all(string=True):
        p = t.parent
        in_note = False
        while p is not None and p is not el:
            if p.name in ("span", "p"):
                in_note = True
                break
            p = p.parent
        if not in_note:
            parts.append(str(t))
    return _clean(" ".join(parts))


def _ingredients_from_html(soup: BeautifulSoup) -> list[dict[str, Any]]:
    """재료 묶음([재료] · [양념 재료])과 줄을 읽는다.
    줄마다 이름 · 양 · 메모(이름 옆 작은 글씨) · 만개 재료번호(material_id, 없을 수 있음) · 양념 묶음 여부."""
    out: list[dict[str, Any]] = []
    containers = soup.select("#divConfirmedMaterialArea") or soup.select("div.ready_ingre3")
    for c in containers:
        group = ""
        for el in c.find_all(["b", "li"]):
            if el.name == "b":
                group = _clean(el.get_text()).strip("[] ")
                continue
            name_el = el.select_one(".ingre_list_name") or el.find("a")
            amt_el = el.select_one(".ingre_list_ea")
            if not name_el:
                continue
            name = _own_text(name_el)
            name = re.sub(r"\s*구매\s*$", "", name)
            if not name:
                continue
            note_el = name_el.find(["span", "p"])
            link = name_el if name_el.name == "a" else name_el.find("a", href=True)
            m = MATERIAL_RE.search(link.get("href", "")) if link is not None else None
            out.append({
                "group": group,
                "name": name,
                "amount": _clean(amt_el.get_text()) if amt_el else "",
                "note": _clean(note_el.get_text()) if note_el else "",
                "material_id": int(m.group(1)) if m else None,
                "is_seasoning": bool(SEASONING_GROUP_RE.search(group)),
            })
    return out


def _views_from_html(soup: BeautifulSoup) -> int | None:
    el = soup.select_one(".view_cate_num .hit")
    digits = re.sub(r"\D", "", el.get_text()) if el else ""
    return int(digits) if digits else None


def _tags_from_html(soup: BeautifulSoup) -> list[str]:
    tags: list[str] = []
    for a in soup.select("div.view_tag a, .view_tag a"):
        t = _clean(a.get_text()).lstrip("#")
        if t:
            tags.append(t)
    return tags


def _meta(soup: BeautifulSoup, prop: str) -> str:
    el = soup.find("meta", attrs={"property": prop}) or soup.find("meta", attrs={"name": prop})
    return _clean(el.get("content")) if el and el.get("content") else ""


def _image_from_ld(value: Any) -> str | None:
    """schema.org의 image는 문자열·문자열 배열·ImageObject({url:...})·그 배열 중 하나일 수 있다."""
    if isinstance(value, str):
        return value or None
    if isinstance(value, dict):
        return value.get("url") or value.get("contentUrl") or None
    if isinstance(value, list):
        for item in value:
            url = _image_from_ld(item)
            if url:
                return url
    return None


def parse_recipe(recipe_id: int, url: str, html: str) -> dict[str, Any]:
    soup = BeautifulSoup(html, "lxml")
    flags: dict[str, str] = {}
    ld = _jsonld_recipe(soup)

    # ---- 제목
    title = _clean(ld.get("name")) if ld else ""
    if title:
        flags["title"] = "jsonld"
    else:
        title = _first_text(soup, ["div.view2_summary h3", "h3"]) or _meta(soup, "og:title")
        flags["title"] = "html" if title else "missing"

    # ---- 소개
    intro = _clean(ld.get("description")) if ld else ""
    if intro:
        flags["intro"] = "jsonld"
    else:
        intro = _first_text(soup, ["div.view2_summary_in", "#recipeIntro"]) or _meta(soup, "og:description")
        flags["intro"] = "html" if intro else "missing"

    # ---- 인분/시간/난이도 (요약 표기)
    servings_text = _first_text(soup, ["span.view2_summary_info1"])
    time_text = _first_text(soup, ["span.view2_summary_info2"])
    level_text = _first_text(soup, ["span.view2_summary_info3"])
    if ld:
        servings_text = servings_text or _clean(str(ld.get("recipeYield") or ""))
    cook_time_min = _iso_duration_to_min(ld.get("totalTime") or ld.get("cookTime")) if ld else None
    if cook_time_min is None:
        cook_time_min = _text_to_min(time_text)
    flags["cook_time"] = "ok" if cook_time_min is not None else "missing"
    flags["servings"] = "ok" if servings_text else "missing"

    # ---- 재료
    ingredients = _ingredients_from_html(soup)
    if ingredients:
        flags["ingredients"] = "html"
    elif ld and ld.get("recipeIngredient"):
        ingredients = [{"group": "", "name": _clean(x), "amount": "", "note": "", "material_id": None, "is_seasoning": False}
                       for x in ld["recipeIngredient"]]
        flags["ingredients"] = "jsonld(이름·양 미분리)"
    else:
        flags["ingredients"] = "missing"

    # ---- 조리 순서
    steps = _steps_from_html(soup)
    if steps:
        flags["steps"] = "html"
    elif ld:
        steps = _steps_from_jsonld(ld)
        flags["steps"] = "jsonld" if steps else "missing"
    else:
        flags["steps"] = "missing"
    for i, s in enumerate(steps, 1):
        s["no"] = i
        s["minutes"] = [int(x) for x in MIN_RE.findall(s["text"])]

    # ---- 기타
    tags = _tags_from_html(soup)
    # 작성자 이름은 서비스에 필요 없는 개인 식별 정보라 저장하지 않는다.
    ingredients_ld = [_clean(x) for x in (ld.get("recipeIngredient") or [])] if ld else []
    views = _views_from_html(soup)
    registered_at = _clean(ld.get("datePublished")) if ld else ""

    # ---- 대표 사진 (12-14 추가)
    image_url = _image_from_ld(ld.get("image")) if ld else None
    if image_url:
        flags["image_url"] = "jsonld"
    else:
        image_url = _meta(soup, "og:image") or None
        flags["image_url"] = "html" if image_url else "missing"
    rating = None
    review_count = None
    if ld and isinstance(ld.get("aggregateRating"), dict):
        ar = ld["aggregateRating"]
        try:
            rating = float(ar.get("ratingValue"))
            review_count = int(ar.get("reviewCount") or ar.get("ratingCount") or 0)
        except (TypeError, ValueError):
            pass

    return {
        "recipe_id": recipe_id,
        "url": url,
        "title": title,
        "intro": intro,
        "servings_text": servings_text,
        "servings": _servings_to_int(servings_text),
        "cook_time_text": time_text,
        "cook_time_min": cook_time_min,
        "difficulty_text": level_text,
        "ingredients": ingredients,
        "ingredients_ld": ingredients_ld,
        "steps": steps,
        "tags": tags,
        "image_url": image_url,
        "registered_at": registered_at or None,
        "rating": rating,
        "review_count": review_count,
        "views": views,
        "parser_version": PARSER_VERSION,
        "crawled_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "parse_flags": flags,
    }


def is_usable(rec: dict[str, Any]) -> bool:
    """제목이 있고 재료나 순서 중 하나는 읽혔을 때만 '성공'으로 본다 (빈 껍데기 저장 방지)."""
    return bool(rec["title"]) and bool(rec["ingredients"] or rec["steps"])


# ---- 원본 HTML에서 후기 영역 제거 (후기는 수집하지 않기로 함, 2026-12-09)
_REPLY_OPEN = re.compile(r'<div[^>]*class="[^"]*\bview_reply\b[^"]*"[^>]*>')
_DIV_TOKEN = re.compile(r"<div\b|</div\s*>")
_REVIEW_TITLES = ("요리 후기", "포토 리뷰")


def strip_reviews(html: str) -> str:
    """'요리 후기'·'포토 리뷰' 영역(view_reply div)만 잘라낸다. 나머지는 글자 그대로 둔다. '댓글' 영역은 그대로."""
    out, pos = [], 0
    for m in _REPLY_OPEN.finditer(html):
        if m.start() < pos:
            continue
        title = re.search(r'class="reply_tit"[^>]*>(.{0,60})', html[m.end():m.end() + 600], re.S)
        if not title or not any(t in title.group(1) for t in _REVIEW_TITLES):
            continue
        depth, end = 1, None
        for t in _DIV_TOKEN.finditer(html, m.end()):
            depth += 1 if t.group(0).startswith("<div") else -1
            if depth == 0:
                end = t.end()
                break
        if end is None:  # 짝이 안 맞으면 건드리지 않는다
            continue
        out.append(html[pos:m.start()])
        pos = end
    out.append(html[pos:])
    return "".join(out)
