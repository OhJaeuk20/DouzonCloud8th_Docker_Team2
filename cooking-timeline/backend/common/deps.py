"""/health/ready 에서 쓰는 의존 서비스 연결 확인. 드라이버는 필요한 서비스에만 설치되므로 지연 import."""
import asyncio

import httpx

from .config import Settings

TIMEOUT = 2.0


async def check_mariadb(s: Settings) -> None:
    import aiomysql
    if not s.mariadb_host:
        raise RuntimeError("MARIADB_HOST 미설정")
    conn = await aiomysql.connect(host=s.mariadb_host, port=s.mariadb_port, user=s.mariadb_user,
                                  password=s.mariadb_password or "", db=s.mariadb_database,
                                  connect_timeout=TIMEOUT)
    try:
        async with conn.cursor() as cur:
            await cur.execute("SELECT 1")
    finally:
        conn.close()


async def check_redis(s: Settings) -> None:
    import redis.asyncio as aioredis
    if not s.redis_host:
        raise RuntimeError("REDIS_HOST 미설정")
    r = aioredis.Redis(host=s.redis_host, port=s.redis_port, password=s.redis_password,
                       socket_connect_timeout=TIMEOUT, socket_timeout=TIMEOUT)
    try:
        await r.ping()
    finally:
        await r.aclose()


async def check_elasticsearch(s: Settings) -> None:
    if not s.es_url:
        raise RuntimeError("ES_URL 미설정")
    auth = (s.es_user, s.es_password) if s.es_user else None
    async with httpx.AsyncClient(timeout=TIMEOUT, auth=auth, verify=s.es_ca_cert or True) as c:
        r = await c.get(f"{s.es_url}/_cluster/health")
        r.raise_for_status()
        if r.json().get("status") == "red":
            raise RuntimeError("cluster status red")


CHECKS = {"mariadb": check_mariadb, "redis": check_redis, "elasticsearch": check_elasticsearch}


async def check_all(names: list[str], s: Settings) -> dict[str, str]:
    async def one(name):
        try:
            await asyncio.wait_for(CHECKS[name](s), TIMEOUT + 1)
            return name, "ok"
        except Exception as e:  # noqa: BLE001 - 사유를 그대로 보고
            return name, f"fail: {type(e).__name__}: {e}"[:200]
    return dict(await asyncio.gather(*(one(n) for n in names)))
