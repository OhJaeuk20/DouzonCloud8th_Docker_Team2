"""문장 기반 검색 (명세 5장). 문장에서 상황·시간·재료를 읽어 Elasticsearch 질의를 만들고,
읽은 값을 parsed로 그대로 돌려주어 결과가 왜 나왔는지 보이게 한다. nori 분석은 ES가 하고,
여기서는 필터·가중치에 쓸 '시간'·'상황'·'재료'만 거친 규칙으로 뽑는다."""
import re

from . import catalog

INDEX = "yorijori.recipes"

# 상황 키워드. GET /situations가 그대로 돌려주는 목록이면서, 검색 문장에서 상황을 읽는 사전으로도 쓴다.
# 12-15: 크롤러 상황별 분류 수집 결과(recipe_categories.csv)를 바탕으로 5개 추가(사용자 확인).
SITUATIONS = {
    "night_snack": {"label": "야식", "description": "늦은 밤에 간단히 먹을 만한 메뉴", "keywords": ["야식"]},
    "hangover": {"label": "해장", "description": "술 마신 다음 날 속을 풀어 줄 메뉴", "keywords": ["해장", "숙취"]},
    "guest": {"label": "손님상", "description": "손님을 대접할 때 내놓기 좋은 메뉴", "keywords": ["손님", "접대", "손님상"]},
    "lunchbox": {"label": "도시락", "description": "싸서 다니기 좋은 도시락 메뉴", "keywords": ["도시락"]},
    "quick": {"label": "간단", "description": "손이 많이 가지 않는 간단한 메뉴", "keywords": ["간단", "후다닥", "초스피드"]},
    "snack": {"label": "간식", "description": "가볍게 먹을 간식 메뉴", "keywords": ["간식", "주전부리"]},
    "diet": {"label": "다이어트", "description": "다이어트할 때 먹기 좋은 메뉴", "keywords": ["다이어트", "저칼로리"]},
    "anju": {"label": "술안주", "description": "술과 함께 먹기 좋은 안주 메뉴", "keywords": ["술안주", "안주"]},
    "nutrition": {"label": "영양식", "description": "몸보신에 좋은 영양식 메뉴", "keywords": ["영양식", "보양식"]},
    "holiday": {"label": "명절", "description": "명절에 만드는 메뉴", "keywords": ["명절", "차례상"]},
}


def situations() -> list[dict]:
    return [{"code": code, "label": info["label"], "description": info["description"]} for code, info in SITUATIONS.items()]

_TIME_HOUR_MIN = re.compile(r"(\d+)\s*시간\s*(\d+)?\s*분?")
_TIME_MIN = re.compile(r"(\d+)\s*분")


def _parse_time(q: str) -> int | None:
    m = _TIME_HOUR_MIN.search(q)
    if m:
        return int(m.group(1)) * 60 + int(m.group(2) or 0)
    m = _TIME_MIN.search(q)
    return int(m.group(1)) if m else None


def _find_situation(q: str) -> str | None:
    return next((code for code, info in SITUATIONS.items() if any(k in q for k in info["keywords"])), None)


# 맛 키워드(12-14 추가). 상황과 달리 한 문장에 여러 개 걸릴 수 있어 situation과 분리했다.
FLAVORS = {
    "spicy": {"label": "매콤한", "keywords": ["매콤", "얼큰", "칼칼", "맵"]},
    "mild": {"label": "담백한", "keywords": ["담백", "삼삼"]},
    "rich": {"label": "진한", "keywords": ["진한", "걸쭉"]},
    "light": {"label": "시원한", "keywords": ["시원한", "깔끔"]},
}


def _find_flavors(q: str) -> list[str]:
    return [code for code, info in FLAVORS.items() if any(k in q for k in info["keywords"])]


# 재료 이름 바로 뒤에 이런 말이 오면 "넣고 싶은" 게 아니라 "빼고 싶은" 재료로 본다 (12-14 추가)
_NEGATION = re.compile(r"\s*(?:은|는|을|를|이|가)?\s*(빼고|빼서|빼줘|빼\s*주세요|없이|말고|제외|안\s*넣고|넣지\s*말고|넣지\s*않)")


def _classify_ingredients(q: str, names: list[str], limit: int = 5) -> tuple[list[str], list[str]]:
    """재료 사전(긴 이름 먼저)에서 문장에 나오는 이름을 찾아 넣고 싶은 것/빼고 싶은 것으로 가른다.
    찾으면 그 자리를 지워서 "대파"를 먼저 찾은 뒤 "파"가 같은 자리에서 다시 걸리는 것을 막는다."""
    want, avoid, remaining = [], [], q
    for name in names:
        idx = remaining.find(name)
        if idx == -1:
            continue
        end = idx + len(name)
        (avoid if _NEGATION.match(remaining, end) else want).append(name)
        remaining = remaining[:idx] + " " * len(name) + remaining[end:]
        if len(want) + len(avoid) >= limit:
            break
    return want, avoid


def parse(q: str) -> dict:
    ingredients, avoid_ingredients = _classify_ingredients(q, catalog.ingredient_names())
    return {
        "situation": _find_situation(q),
        "flavors": _find_flavors(q),
        "time_max": _parse_time(q),
        "ingredients": ingredients,
        "avoid_ingredients": avoid_ingredients,
    }


def clean_query(q: str, avoid_ingredients: list[str]) -> str:
    """전체 문장 검색(multi_match)에 보낼 문장에서 "재료 빼고" 구절을 통째로 지운다. 안 지우면 "빼고"라는
    말 자체가 전혀 관련 없는 글(예: 소금 "빼는" 법)을 엉뚱하게 끌어올린다(12-14)."""
    cleaned = q
    for name in avoid_ingredients:
        cleaned = re.sub(re.escape(name) + _NEGATION.pattern, " ", cleaned, count=1)
    return cleaned


FIELDS = ["title^3", "tags^2", "intro", "ingredients.name"]


def build_query(q: str, time_max: int | None, ingredients: list[str], page: int, size: int, strict: bool = True,
                 avoid_ingredients: list[str] | None = None) -> dict:
    """strict=True면 검색어 전체가 한 문서 안에 있어야 한다(operator=and, type=cross_fields로 여러 필드에 나뉜 단어도 인정).
    하나 안 넣으면 결과의 70~90%가 걸려 나오던 문제를 막는다. 다만 완전한 문장은 "것"·"안에"처럼 색인에 없는
    조사·형식 단어 때문에 0건이 되기 쉬우므로, 그럴 때는 strict=False(기존 or)로 한 번 더 찾는다.
    avoid_ingredients(12-14 추가)에 들어간 재료는 must_not으로 아예 뺀다("돼지고기 빼고 찌개"). ingredients.name뿐
    아니라 title도 같이 본다 — 일부 글(약 0.3%)은 재료 목록이 아예 비어 있어서 재료 필드만 보면 못 거른다.
    strict=False(느슨한 질의)에도 minimum_should_match(12-15 추가)를 둬서, 입력 단어 중 "육수"·"해물"처럼 하나만
    우연히 맞은 글이 상위로 끌려오는 것을 줄인다(재욱 피드백: "갈비탕해물육수"의 실제 일치 1건 vs 일부만 맞은 3건)."""
    multi_match: dict = {"query": q, "fields": FIELDS, "analyzer": "yorijori_nori"}
    if strict:
        multi_match.update(type="cross_fields", operator="and")
    else:
        multi_match["minimum_should_match"] = "60%"
    should = [{"match": {"ingredients.name": {"query": name, "analyzer": "yorijori_nori", "boost": 2}}} for name in ingredients]
    query: dict = {"bool": {"must": [{"multi_match": multi_match}]}}
    if should:
        query["bool"]["should"] = should
    if avoid_ingredients:
        query["bool"]["must_not"] = [
            {"multi_match": {"query": name, "fields": ["ingredients.name", "title"], "analyzer": "yorijori_nori"}}
            for name in avoid_ingredients]
    if time_max is not None:
        query["bool"]["filter"] = [{"range": {"cook_time_min": {"lte": time_max}}}]
    return {
        "query": query, "from": (page - 1) * size, "size": size, "track_total_hits": True,
        "_source": ["recipe_id", "title", "category", "cook_time_min", "difficulty_text", "views", "image_url"],
    }


def filter_relevant(hits: list[dict], ratio: float = 0.5) -> list[dict]:
    """cross_fields(+and)는 질의 단어가 제목·태그·재료 등 서로 다른 필드에 흩어져 있어도 전부 일치로 쳐주다 보니,
    점수가 1등보다 크게 낮은(겉으로만 맞는) 결과까지 같이 나올 수 있다(12-15, 재욱 피드백: "갈비탕해물육수" 검색
    4건 중 그 재료가 실제로 든 건 1건뿐이었음 — 실제로는 점수 1등이 그 1건이었고, 나머지는 단어가 여기저기
    흩어져서 걸린 것). 1등 점수의 ratio 미만인 결과는 자른다."""
    if not hits:
        return hits
    top = hits[0]["_score"]
    if not top:
        return hits
    return [h for h in hits if h["_score"] >= top * ratio]


def summarize(hit: dict) -> dict:
    """image_url은 ES 문서의 _source에 그대로 들어있다(매핑엔 없지만 몽고→ES 동기화가 문서 전체를 복사하면서
    같이 들어옴, 12-16 확인). 예전엔 ES에 없는 줄 알고 MariaDB를 따로 조회했었다(catalog.image_urls, 제거함)."""
    s = hit["_source"]
    return {"recipe_id": s.get("recipe_id"), "title": s.get("title"), "image_url": s.get("image_url"), "category": s.get("category"),
            "cook_time_min": s.get("cook_time_min"), "difficulty": s.get("difficulty_text"), "views": s.get("views"),
            "score": hit.get("_score")}
