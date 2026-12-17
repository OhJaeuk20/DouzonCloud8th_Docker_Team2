"""모든 back 서비스가 공유하는 FastAPI 앱 팩토리.

- 모든 API는 /api/v1 아래 (명세 2장)
- X-Request-Id: 받으면 그대로, 없으면 생성해서 응답 헤더와 로그에 남김 (명세 10장)
- /health, /health/ready, /metrics 제공 (명세 10장)
"""
import json
import logging
import sys
import time
import uuid

from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

from .config import get_settings
from .deps import check_all
from .errors import ApiError, install_error_handlers
from .events import build_publisher, request_event

API_PREFIX = "/api/v1"

REQUESTS = Counter("http_requests_total", "HTTP 요청 수", ["service", "method", "route", "status"])
LATENCY = Histogram("http_request_duration_seconds", "HTTP 요청 지연", ["service", "method", "route"])


class JsonFormatter(logging.Formatter):
    def format(self, r: logging.LogRecord) -> str:
        d = {"ts": self.formatTime(r, "%Y-%m-%dT%H:%M:%S%z"), "level": r.levelname, "msg": r.getMessage()}
        for k in ("service", "request_id", "method", "path", "status", "ms"):
            if hasattr(r, k):
                d[k] = getattr(r, k)
        if r.exc_info:
            d["exc"] = self.formatException(r.exc_info)
        return json.dumps(d, ensure_ascii=False)


def _setup_logging(level: str) -> None:
    h = logging.StreamHandler(sys.stdout)
    h.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [h]
    root.setLevel(level)
    logging.getLogger("uvicorn.access").disabled = True  # 접근 로그는 아래 미들웨어가 JSON으로 남김


def not_implemented(summary: str):
    async def handler():
        raise ApiError(501, "NOT_IMPLEMENTED", f"아직 구현 전입니다: {summary}")
    return handler


def stub(router: APIRouter, method: str, path: str, summary: str, status_code: int = 200) -> None:
    """명세의 엔드포인트 자리를 먼저 만들어 둔다. 구현하면 이 줄을 실제 핸들러로 바꾼다."""
    router.add_api_route(path, not_implemented(summary), methods=[method], summary=summary,
                         status_code=status_code, responses={501: {"description": "아직 구현 전"}})


def create_app(service: str, deps: list[str], routers: list[APIRouter]) -> FastAPI:
    settings = get_settings()
    _setup_logging(settings.log_level)
    log = logging.getLogger("app")

    app = FastAPI(title=f"cooking-{service}", version="0.1.0",
                  docs_url=f"{API_PREFIX}/{service}/docs", openapi_url=f"{API_PREFIX}/{service}/openapi.json")
    install_error_handlers(app)
    if settings.cors_allow_origins:
        origins = [o.strip() for o in settings.cors_allow_origins.split(",") if o.strip()]
        app.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=True,
                            allow_methods=["GET", "POST", "PUT", "DELETE"],
                            allow_headers=["Content-Type", "Authorization"])
    publisher = build_publisher(service, settings.kafka_bootstrap, settings.kafka_topic_requests)
    app.state.event_publisher = publisher
    if publisher:
        app.add_event_handler("shutdown", publisher.close)

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        rid = request.headers.get("X-Request-Id") or uuid.uuid4().hex
        request.state.request_id = rid
        start = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
        finally:
            elapsed = time.perf_counter() - start
            route = request.scope.get("route")
            route_path = getattr(route, "path", "unmatched")
            # starlette 1.x부터 include_router(prefix=...)가 route.path에 안 녹아듦(12-16 fastapi/starlette 업글로 발견)
            if route_path != "unmatched" and not route_path.startswith(API_PREFIX):
                route_path = API_PREFIX + route_path
            REQUESTS.labels(service, request.method, route_path, str(status)).inc()
            LATENCY.labels(service, request.method, route_path).observe(elapsed)
            if not route_path.endswith(("/health", "/metrics")):
                log.info("request", extra={"service": service, "request_id": rid, "method": request.method,
                                           "path": request.url.path, "status": status, "ms": round(elapsed * 1000, 1)})
                pub = getattr(app.state, "event_publisher", None)
                if pub:
                    pub.publish(request_event(service, rid, request.method, route_path, request.url.path,
                                                    status, round(elapsed * 1000, 1)))
        response.headers["X-Request-Id"] = rid
        return response

    ops = APIRouter(prefix=API_PREFIX, tags=["운영"])

    @ops.get("/health", summary="생존 확인 (의존 서비스 안 봄)")
    async def health():
        return {"status": "ok"}

    @ops.get("/health/ready", summary="의존 서비스 연결 확인")
    async def ready():
        results = await check_all(deps, settings)
        ok = all(v == "ok" for v in results.values())
        return JSONResponse({"status": "ok" if ok else "fail", "service": service, "deps": results},
                            status_code=200 if ok else 503)

    @ops.get("/metrics", summary="Prometheus 지표 (내부망 전용)", include_in_schema=False)
    async def metrics():
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    app.include_router(ops)
    for r in routers:
        app.include_router(r, prefix=API_PREFIX)
    return app
