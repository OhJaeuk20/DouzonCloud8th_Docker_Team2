"""세션 저장소. REDIS_HOST가 있으면 Redis(키 session:<sid>, 값=회원 번호, 만료=session_ttl_sec), 없으면 프로세스 메모리(시험용).
sid는 추측할 수 없는 난수(secrets.token_urlsafe)이고, 쿠키에는 sid만 담는다."""
import secrets
import time
from functools import lru_cache

from common.config import get_settings
from common.errors import ApiError

PREFIX = "session:"
_memory: dict[str, tuple[float, int]] = {}


def _enabled() -> bool:
    return bool(get_settings().redis_host)


@lru_cache
def _redis():
    import redis

    s = get_settings()
    return redis.Redis(host=s.redis_host, port=s.redis_port, password=s.redis_password or None, decode_responses=True,
                       socket_connect_timeout=2, socket_timeout=3)


def _call(fn):
    import redis

    try:
        return fn(_redis())
    except redis.RedisError:
        raise ApiError(503, "STORE_UNAVAILABLE", "세션 저장소(Redis)에 연결할 수 없습니다") from None


def create(member_id: int) -> str:
    sid, ttl = secrets.token_urlsafe(32), get_settings().session_ttl_sec
    if _enabled():
        _call(lambda r: r.set(PREFIX + sid, str(member_id), ex=ttl))
    else:
        _memory[sid] = (time.time() + ttl, member_id)
    return sid


def get(sid: str | None) -> int | None:
    if not sid:
        return None
    if _enabled():
        raw = _call(lambda r: r.get(PREFIX + sid))
        return int(raw) if raw else None
    exp, member_id = _memory.get(sid, (0, 0))
    return member_id if exp > time.time() else None


def delete(sid: str) -> None:
    if _enabled():
        _call(lambda r: r.delete(PREFIX + sid))
    else:
        _memory.pop(sid, None)
