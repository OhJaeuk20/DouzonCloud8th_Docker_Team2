"""상태 저장(SQLite)과 결과 저장(sink)."""
from __future__ import annotations

import gzip
import json
import logging
import os
import sqlite3
import threading
import time
from datetime import datetime, timezone
from typing import Any, Iterable

from .config import Config
from .parser import strip_reviews

log = logging.getLogger(__name__)

MAX_ATTEMPTS = 5


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class StateDB:
    """어떤 레시피를 봤고 어디까지 했는지 기록해서, 재시작해도 이어서 하게 한다."""

    def __init__(self, path: str):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False, timeout=30)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute(
            """CREATE TABLE IF NOT EXISTS recipes(
                 recipe_id INTEGER PRIMARY KEY,
                 status TEXT NOT NULL DEFAULT 'pending',   -- pending | done | gone | failed
                 attempts INTEGER NOT NULL DEFAULT 0,
                 last_error TEXT,
                 discovered_at TEXT NOT NULL,
                 fetched_at TEXT)"""
        )
        self._db.execute("CREATE INDEX IF NOT EXISTS idx_status ON recipes(status)")
        self._db.execute("CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT)")
        self._db.commit()

    # ---- 레시피 상태 ----
    def add_discovered(self, ids: Iterable[int]) -> list[int]:
        """처음 보는 ID만 pending으로 넣고, 새로 들어간 ID를 입력 순서대로 돌려준다."""
        new: list[int] = []
        with self._lock:
            for rid in ids:
                cur = self._db.execute(
                    "INSERT OR IGNORE INTO recipes(recipe_id, discovered_at) VALUES(?, ?)", (rid, _now())
                )
                if cur.rowcount:
                    new.append(rid)
            self._db.commit()
        return new

    def known(self, rid: int) -> bool:
        with self._lock:
            return self._db.execute("SELECT 1 FROM recipes WHERE recipe_id=?", (rid,)).fetchone() is not None

    def pending(self, limit: int = 500) -> list[int]:
        with self._lock:
            rows = self._db.execute(
                "SELECT recipe_id FROM recipes WHERE status='pending' ORDER BY recipe_id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [r[0] for r in rows]

    def retryable(self, limit: int = 3) -> list[int]:
        """한 번 이상 실패했지만 아직 포기하지 않은 것 (감시 중 조금씩 재시도용)."""
        with self._lock:
            rows = self._db.execute(
                "SELECT recipe_id FROM recipes WHERE status='pending' AND attempts>0 ORDER BY attempts, recipe_id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [r[0] for r in rows]

    def mark_done(self, rid: int) -> None:
        self._set(rid, "done", None)

    def mark_gone(self, rid: int, why: str) -> None:
        self._set(rid, "gone", why)

    def mark_failed(self, rid: int, err: str) -> None:
        with self._lock:
            row = self._db.execute("SELECT attempts FROM recipes WHERE recipe_id=?", (rid,)).fetchone()
            attempts = (row[0] if row else 0) + 1
            status = "failed" if attempts >= MAX_ATTEMPTS else "pending"
            self._db.execute(
                "UPDATE recipes SET status=?, attempts=?, last_error=? WHERE recipe_id=?",
                (status, attempts, err[:500], rid),
            )
            self._db.commit()

    def _set(self, rid: int, status: str, err: str | None) -> None:
        with self._lock:
            self._db.execute(
                "UPDATE recipes SET status=?, last_error=?, fetched_at=? WHERE recipe_id=?",
                (status, err, _now(), rid),
            )
            self._db.commit()

    def retry_failed(self) -> int:
        with self._lock:
            cur = self._db.execute("UPDATE recipes SET status='pending', attempts=0 WHERE status='failed'")
            self._db.commit()
            return cur.rowcount

    def counts(self) -> dict[str, int]:
        with self._lock:
            rows = self._db.execute("SELECT status, COUNT(*) FROM recipes GROUP BY status").fetchall()
        return {s: n for s, n in rows}

    # ---- 진행 위치 ----
    def get_kv(self, key: str, default: str | None = None) -> str | None:
        with self._lock:
            row = self._db.execute("SELECT v FROM kv WHERE k=?", (key,)).fetchone()
        return row[0] if row else default

    def set_kv(self, key: str, value: str) -> None:
        with self._lock:
            self._db.execute("INSERT INTO kv(k, v) VALUES(?, ?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (key, value))
            self._db.commit()


# ------------------------------------------------------------------ sinks
class SinkError(Exception):
    """sink 쓰기가 재시도를 다 썼지만 실패함. 이 레시피만 실패 처리하고 수집은 계속한다."""


class Sink:
    def write(self, rec: dict[str, Any], raw_html: str | None = None) -> None:  # pragma: no cover
        raise NotImplementedError

    def close(self) -> None:
        pass


class JsonlSink(Sink):
    """날짜별 JSON Lines 파일에 한 줄씩 추가. 몽고 import나 pandas로 바로 읽을 수 있다."""

    def __init__(self, data_dir: str):
        self.dir = os.path.join(data_dir, "out")
        os.makedirs(self.dir, exist_ok=True)
        self._lock = threading.Lock()

    def write(self, rec: dict[str, Any], raw_html: str | None = None) -> None:
        day = datetime.now(timezone.utc).strftime("%Y%m%d")
        line = json.dumps(rec, ensure_ascii=False)
        with self._lock, open(os.path.join(self.dir, f"recipes-{day}.jsonl"), "a", encoding="utf-8") as f:
            f.write(line + "\n")


class RawSink(Sink):
    """원본 HTML 보관. 파서를 고친 뒤 다시 크롤링하지 않고 재파싱할 때 쓴다."""

    def __init__(self, data_dir: str):
        self.dir = os.path.join(data_dir, "raw")
        os.makedirs(self.dir, exist_ok=True)

    def write(self, rec: dict[str, Any], raw_html: str | None = None) -> None:
        if raw_html is None:
            return
        with gzip.open(os.path.join(self.dir, f"{rec['recipe_id']}.html.gz"), "wt", encoding="utf-8") as f:
            f.write(strip_reviews(raw_html))  # 후기는 보관하지 않는다


class MongoSink(Sink):
    def __init__(self, uri: str, db: str, collection: str):
        from pymongo import MongoClient  # 필요할 때만 import

        self._col = MongoClient(uri)[db][collection]
        self._col.create_index("recipe_id", unique=True)

    def write(self, rec: dict[str, Any], raw_html: str | None = None) -> None:
        self._col.replace_one({"recipe_id": rec["recipe_id"]}, rec, upsert=True)


class KafkaSink(Sink):
    """브로커가 잠깐 끊겨도 바로 수집 전체를 멈추지 않고, 재연결해서 몇 번 더 시도한다."""

    def __init__(self, bootstrap: str, topic: str, max_attempts: int = 4):
        self._bootstrap = bootstrap
        self._topic = topic
        self._max_attempts = max_attempts
        self._p = self._connect()

    def _connect(self):
        from kafka import KafkaProducer  # kafka-python

        return KafkaProducer(
            bootstrap_servers=self._bootstrap.split(","),
            value_serializer=lambda v: json.dumps(v, ensure_ascii=False).encode("utf-8"),
            key_serializer=lambda k: str(k).encode("utf-8"),
            acks="all",
            retries=5,
        )

    def write(self, rec: dict[str, Any], raw_html: str | None = None) -> None:
        from kafka.errors import KafkaError

        last_err: Exception | None = None
        for attempt in range(1, self._max_attempts + 1):
            try:
                self._p.send(self._topic, key=rec["recipe_id"], value=rec).get(timeout=30)
                return
            except KafkaError as e:
                last_err = e
                log.warning("Kafka 전송 실패 %d/%d (recipe_id=%s): %s — 재연결 후 재시도",
                            attempt, self._max_attempts, rec.get("recipe_id"), e)
                if attempt < self._max_attempts:
                    try:
                        self._p.close(timeout=5)
                    except Exception:
                        pass
                    time.sleep(min(2 ** attempt, 30))
                    self._p = self._connect()
        raise SinkError(f"Kafka 전송 재시도 소진 (recipe_id={rec.get('recipe_id')}): {last_err}")

    def close(self) -> None:
        self._p.flush()
        self._p.close()


class MultiSink(Sink):
    def __init__(self, sinks: list[Sink]):
        self.sinks = sinks

    def write(self, rec: dict[str, Any], raw_html: str | None = None) -> None:
        for s in self.sinks:
            s.write(rec, raw_html)

    def close(self) -> None:
        for s in self.sinks:
            s.close()


def build_sinks(cfg: Config) -> Sink:
    names = [n.strip() for n in cfg.sinks.split(",") if n.strip()]
    sinks: list[Sink] = []
    for n in names:
        if n == "jsonl":
            sinks.append(JsonlSink(cfg.data_dir))
        elif n == "mongo":
            sinks.append(MongoSink(cfg.mongo_uri, cfg.mongo_db, cfg.mongo_collection))
        elif n == "kafka":
            sinks.append(KafkaSink(cfg.kafka_bootstrap, cfg.kafka_topic))
        else:
            raise ValueError(f"알 수 없는 sink: {n}")
    if cfg.save_raw:
        sinks.append(RawSink(cfg.data_dir))
    if not sinks:
        raise ValueError("SINKS가 비어 있습니다")
    return MultiSink(sinks)
