import sys
import types

import pytest

from recipe_crawler.storage import KafkaSink, SinkError


class FakeKafkaError(Exception):
    pass


class FakeFuture:
    def __init__(self, raise_exc=None):
        self._raise = raise_exc

    def get(self, timeout=None):
        if self._raise:
            raise self._raise


class FakeProducer:
    instances: list["FakeProducer"] = []
    fail_first_n_sends = 0

    def __init__(self, *a, **kw):
        self.closed = False
        FakeProducer.instances.append(self)

    def send(self, topic, key=None, value=None):
        if FakeProducer.fail_first_n_sends > 0:
            FakeProducer.fail_first_n_sends -= 1
            return FakeFuture(raise_exc=FakeKafkaError("연결 끊김"))
        return FakeFuture()

    def close(self, timeout=None):
        self.closed = True

    def flush(self):
        pass


@pytest.fixture
def fake_kafka(monkeypatch):
    FakeProducer.instances = []
    FakeProducer.fail_first_n_sends = 0
    mod = types.ModuleType("kafka")
    mod.KafkaProducer = FakeProducer
    errors_mod = types.ModuleType("kafka.errors")
    errors_mod.KafkaError = FakeKafkaError
    monkeypatch.setitem(sys.modules, "kafka", mod)
    monkeypatch.setitem(sys.modules, "kafka.errors", errors_mod)
    monkeypatch.setattr("recipe_crawler.storage.time.sleep", lambda s: None)
    return FakeProducer


def test_write_reconnects_and_retries_after_broker_hiccup(fake_kafka):
    fake_kafka.fail_first_n_sends = 2  # 처음 두 번은 끊겨 있다가 세 번째에 성공
    sink = KafkaSink("broker1:9092,broker2:9092", "recipe")
    sink.write({"recipe_id": 1, "title": "김치찌개"})
    # 실패 2번 + 성공 1번 = producer가 2번 재연결되어 총 3개 인스턴스가 만들어짐
    assert len(fake_kafka.instances) == 3
    assert fake_kafka.instances[0].closed and fake_kafka.instances[1].closed
    assert not fake_kafka.instances[2].closed  # 마지막 건 계속 씀


def test_write_raises_sink_error_after_exhausting_attempts(fake_kafka):
    fake_kafka.fail_first_n_sends = 100  # 계속 실패
    sink = KafkaSink("broker1:9092", "recipe", max_attempts=3)
    with pytest.raises(SinkError):
        sink.write({"recipe_id": 2, "title": "된장찌개"})
    assert len(fake_kafka.instances) == 3  # max_attempts만큼만 시도
