"""API 요청 이벤트를 Kafka로 보낸다 (요청 1건 = 메시지 1건).

- KAFKA_BOOTSTRAP이 없으면 아무것도 하지 않는다 (지금 worker2 테스트 환경).
- 요청 처리는 절대 막지 않는다: 메시지는 메모리 큐에 넣고, 별도 스레드가 보낸다.
  큐가 가득 차거나 Kafka가 죽어 있으면 그 이벤트만 버리고 세어 둔다 (http 응답에는 영향 없음).
- 메시지 키는 서비스 이름 → 같은 서비스의 요청은 같은 파티션에서 순서가 유지된다.
"""
import json
import logging
import queue
import threading
import time
from datetime import datetime, timezone
from typing import Callable

from prometheus_client import Counter

log = logging.getLogger("events")

DROPPED = Counter("request_events_dropped_total", "Kafka로 못 보내고 버린 요청 이벤트 수", ["service", "reason"])
SENT = Counter("request_events_sent_total", "Kafka로 보낸 요청 이벤트 수", ["service"])

QUEUE_SIZE = 10_000
RETRY_SECONDS = 5.0


def request_event(service: str, request_id: str, method: str, route: str, path: str, status: int, ms: float) -> dict:
    return {"ts": datetime.now(timezone.utc).isoformat(), "service": service, "request_id": request_id,
            "method": method, "route": route, "path": path, "status": status, "ms": ms}


def kafka_send(bootstrap: str) -> Callable[[str, str, bytes], None]:
    """kafka-python 프로듀서를 처음 쓸 때 만든다. 패키지·브로커가 없으면 예외 → 호출한 쪽이 재시도한다."""
    from kafka import KafkaProducer

    producer = KafkaProducer(bootstrap_servers=bootstrap.split(","), acks=1, linger_ms=50, retries=3,
                             max_block_ms=2000, request_timeout_ms=5000)

    def send(topic: str, key: str, value: bytes) -> None:
        producer.send(topic, key=key.encode(), value=value)

    send.flush = producer.flush  # type: ignore[attr-defined]
    return send


class EventPublisher:
    def __init__(self, service: str, topic: str, connect: Callable[[], Callable[[str, str, bytes], None]],
                 queue_size: int = QUEUE_SIZE):
        self.service, self.topic, self._connect = service, topic, connect
        self._q: queue.Queue = queue.Queue(maxsize=queue_size)
        self._send = None
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="event-publisher", daemon=True)
        self._thread.start()

    def publish(self, event: dict) -> None:
        try:
            self._q.put_nowait(event)
        except queue.Full:
            DROPPED.labels(self.service, "queue_full").inc()

    def _run(self) -> None:
        while not self._stop.is_set() or not self._q.empty():
            try:
                event = self._q.get(timeout=0.5)
            except queue.Empty:
                continue
            try:
                if self._send is None:
                    self._send = self._connect()
                self._send(self.topic, self.service, json.dumps(event, ensure_ascii=False).encode("utf-8"))
                SENT.labels(self.service).inc()
            except Exception as e:  # 패키지 없음·브로커 불가·전송 실패 모두 이 이벤트만 버린다
                self._send = None
                DROPPED.labels(self.service, "send_failed").inc()
                log.warning("요청 이벤트 전송 실패(버림): %s", e)
                if self._stop.wait(RETRY_SECONDS):  # 브로커가 죽어 있을 때 계속 두드리지 않는다
                    return

    def close(self, timeout: float = 3.0) -> None:
        self._stop.set()
        self._thread.join(timeout)
        flush = getattr(self._send, "flush", None)
        if flush:
            try:
                flush(timeout=timeout)
            except Exception:
                pass


def build_publisher(service: str, bootstrap: str | None, topic: str) -> EventPublisher | None:
    if not bootstrap:
        return None
    log.info("요청 이벤트를 Kafka(%s) 토픽 %s 로 보냅니다", bootstrap, topic)
    return EventPublisher(service, topic, lambda: kafka_send(bootstrap))
