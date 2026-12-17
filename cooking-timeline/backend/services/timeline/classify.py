"""단계 문장 → kind(hands/wait), heat, duration_min. 규칙 기반 초안.

기본 시간은 수집 데이터에서 "N분"이 한 번, 동사가 하나인 단계의 중앙값(2026-12-08)을 바탕으로 한다.
씻기·썰기·버무리기·섞기는 중앙값에 담가두는 시간이 섞여 있어 더 짧게 잡았다.
"""
import math
import re

# (이름, 정규식, kind, 불 사용, 기본 분) — 위에 있을수록 우선
RULES = [
    ("재우기", r"재[우워운]|숙성", "wait", False, 20),
    ("불리기", r"불[려리린]", "wait", False, 20),
    ("절이기", r"절[여이인]", "wait", False, 15),
    ("담그기", r"담[가그궈근]", "wait", False, 10),
    ("식히기", r"식[혀히힌]", "wait", False, 5),
    ("삶기", r"삶", "wait", True, 10),
    ("졸이기", r"[졸조](?:려|리|린)", "wait", True, 10),
    ("찌기", r"쪄|찐|찜기", "wait", True, 10),
    ("데치기", r"데[쳐치친]", "hands", True, 2),
    ("끓이기", r"끓", "wait", True, 7),
    ("튀기기", r"튀[겨기긴]", "hands", True, 4),
    ("부치기", r"부[쳐치친]|지[져지]", "hands", True, 3),
    ("굽기", r"굽|구[워우운]", "hands", True, 10),
    ("볶기", r"볶", "hands", True, 3),
    ("썰기", r"썰|썬|다[져지진]", "hands", False, 3),
    ("씻기", r"씻|헹[궈구군]", "hands", False, 2),
    ("버무리기", r"버무|무[쳐치친]", "hands", False, 3),
    ("섞기", r"섞", "hands", False, 2),
]
DEFAULT_MIN = 2
NO_BURNER = r"오븐|전자레인지|에어\s*프라이"
MAX_MIN = 600

_TIME = re.compile(r"(\d+(?:\.\d+)?)\s*(?:[~\-∼]\s*(\d+(?:\.\d+)?)\s*)?(시간|분(?!량)|초)")


def parse_minutes(text: str) -> int | None:
    """문장에 적힌 시간의 합(분, 올림). 범위는 큰 값. '1인분'의 '분'은 세지 않는다."""
    total = 0.0
    for m in _TIME.finditer(text):
        if text[m.end(3):].startswith("의"):  # "2분의 1"
            continue
        value = float(m.group(2) or m.group(1))
        total += value * {"시간": 60, "분": 1, "초": 1 / 60}[m.group(3)]
    return min(math.ceil(total), MAX_MIN) if total > 0 else None


def classify(text: str) -> dict:
    rule = next((r for r in RULES if re.search(r[1], text)), None)
    _, _, kind, heat, default = rule or (None, None, "hands", False, DEFAULT_MIN)
    if re.search(NO_BURNER, text):
        kind, heat = "wait", False
    minutes = parse_minutes(text)
    return {
        "kind": kind,
        "heat": "stove" if heat else None,
        "duration_min": minutes or default,
        "duration_source": "text" if minutes else "estimate",
    }
