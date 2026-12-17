"""설정은 환경변수로만 받는다. 값이 없으면 해당 의존 서비스는 '미설정'으로 취급한다."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore", secrets_dir="/run/secrets")

    service_name: str = "unknown"
    log_level: str = "INFO"

    mariadb_host: str | None = None
    mariadb_port: int = 3306
    mariadb_user: str | None = None
    mariadb_password: str | None = None
    mariadb_database: str | None = None

    redis_host: str | None = None
    redis_port: int = 6379
    redis_password: str | None = None

    session_ttl_sec: int = 7 * 24 * 3600   # 세션 7일(명세 2장)
    cookie_secure: bool = True              # 로컬 http 시험에서만 false
    cookie_samesite: str = "lax"            # 프론트가 다른 origin(https)에서 바로 호출하면 "none"(이땐 secure도 true여야 브라우저가 쿠키를 받음)

    cors_allow_origins: str | None = None   # 쉼표로 구분된 프론트 origin 목록(예: https://192.168.0.229). 비우면 CORS 미들웨어 비활성(기존 동작 유지)

    es_url: str | None = None          # 예: https://worker6:9200
    es_user: str | None = None
    es_password: str | None = None
    es_ca_cert: str | None = None      # 자체 서명 인증서 경로. 비우면 시스템 CA로 검증(공인 인증서일 때만)

    kafka_bootstrap: str | None = None      # 예: worker1:9092,worker2:9092,worker4:9092. 없으면 이벤트를 보내지 않음
    kafka_topic_requests: str = "api.requests"

    kakao_rest_api_key: str | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
