"""환경 변수 기반 설정. 컨테이너에서는 .env 또는 compose의 environment로 값을 넣는다."""
from __future__ import annotations

import os
from dataclasses import dataclass


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


def _env_float(name: str, default: float) -> float:
    return float(os.environ.get(name, default))


def _env_int(name: str, default: int) -> int:
    return int(os.environ.get(name, default))


def _env_bool(name: str, default: bool) -> bool:
    return os.environ.get(name, "1" if default else "0").strip().lower() in ("1", "true", "yes", "y")


@dataclass(frozen=True)
class Config:
    # --- 대상 사이트 ---
    base_url: str = "https://www.10000recipe.com"
    # 최신순 목록. 새 글이 앞쪽 페이지로 들어가므로 전체 수집과 감시 모두 이 정렬을 쓴다.
    list_path: str = "/recipe/list.html"
    list_order: str = "date"          # diagnose 명령으로 실제로 최신순인지 확인할 것
    list_extra_params: str = "cat="   # 필요하면 "cat4=63" 같은 카테고리 조건을 추가

    # --- 요청 예절 ---
    user_agent: str = "recipe-study-crawler/1.0 (personal study project; contact: you@example.com)"
    respect_robots: bool = True
    backfill_interval: float = 1.0    # 전체 수집: 요청 시작 간격(초). 전역 제한
    backfill_workers: int = 2         # 상세 페이지 동시 요청 수 (간격 제한은 전체 합산)
    watch_interval: float = 3.0       # 신규 확인 주기(초)
    watch_jitter: float = 0.5         # 주기에 더하는 무작위 0~jitter초
    timeout: float = 20.0
    max_retries: int = 5
    forbidden_cooldown_sec: float = 30.0      # 403(차단으로 추정) 받으면 추가로 쉬는 시간(초)
    forbidden_slowdown_factor: float = 1.5    # 403마다 전역 요청 간격을 이 배수로 늘림(사이트가 더 막기 전에 먼저 느려짐)
    forbidden_max_interval: float = 30.0      # 전역 요청 간격이 이 이상으로는 안 늘어나게 하는 상한

    # --- 전체 수집 범위 ---
    max_pages: int = 20000            # 안전장치. 목록이 이 페이지를 넘으면 중단
    watch_pages: int = 1              # 감시 때 확인할 목록 앞쪽 페이지 수

    # --- 저장 ---
    data_dir: str = "/data"
    sinks: str = "jsonl"              # 쉼표로 구분: jsonl,mongo,kafka
    save_raw: bool = False            # True면 원본 HTML을 gzip으로 저장 (파서 수정 후 재파싱용)
    mongo_uri: str = "mongodb://localhost:27017"
    mongo_db: str = "omm"
    mongo_collection: str = "recipes_raw"
    kafka_bootstrap: str = "localhost:9092"
    kafka_topic: str = "recipe"

    @classmethod
    def from_env(cls) -> "Config":
        d = cls()
        return cls(
            base_url=_env("BASE_URL", d.base_url).rstrip("/"),
            list_path=_env("LIST_PATH", d.list_path),
            list_order=_env("LIST_ORDER", d.list_order),
            list_extra_params=_env("LIST_EXTRA_PARAMS", d.list_extra_params),
            user_agent=_env("USER_AGENT", d.user_agent),
            respect_robots=_env_bool("RESPECT_ROBOTS", d.respect_robots),
            backfill_interval=_env_float("BACKFILL_INTERVAL", d.backfill_interval),
            backfill_workers=_env_int("BACKFILL_WORKERS", d.backfill_workers),
            watch_interval=_env_float("WATCH_INTERVAL", d.watch_interval),
            watch_jitter=_env_float("WATCH_JITTER", d.watch_jitter),
            timeout=_env_float("HTTP_TIMEOUT", d.timeout),
            max_retries=_env_int("MAX_RETRIES", d.max_retries),
            forbidden_cooldown_sec=_env_float("FORBIDDEN_COOLDOWN_SEC", d.forbidden_cooldown_sec),
            forbidden_slowdown_factor=_env_float("FORBIDDEN_SLOWDOWN_FACTOR", d.forbidden_slowdown_factor),
            forbidden_max_interval=_env_float("FORBIDDEN_MAX_INTERVAL", d.forbidden_max_interval),
            max_pages=_env_int("MAX_PAGES", d.max_pages),
            watch_pages=_env_int("WATCH_PAGES", d.watch_pages),
            data_dir=_env("DATA_DIR", d.data_dir),
            sinks=_env("SINKS", d.sinks),
            save_raw=_env_bool("SAVE_RAW", d.save_raw),
            mongo_uri=_env("MONGO_URI", d.mongo_uri),
            mongo_db=_env("MONGO_DB", d.mongo_db),
            mongo_collection=_env("MONGO_COLLECTION", d.mongo_collection),
            kafka_bootstrap=_env("KAFKA_BOOTSTRAP", d.kafka_bootstrap),
            kafka_topic=_env("KAFKA_TOPIC", d.kafka_topic),
        )

    def list_url(self, page: int) -> str:
        extra = f"&{self.list_extra_params}" if self.list_extra_params else ""
        return f"{self.base_url}{self.list_path}?order={self.list_order}&page={page}{extra}"

    def recipe_url(self, recipe_id: int) -> str:
        return f"{self.base_url}/recipe/{recipe_id}"
