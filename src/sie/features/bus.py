"""A Kafka-shaped event bus. ``InMemoryBus`` keeps Kafka's semantics that matter here (topics, key-hashed partitions,
per-partition order, committed offsets per consumer group) so the stream code runs in tests; ``KafkaBus`` is the same
interface over confluent-kafka for the docker-compose stack in ``streaming/``."""

from __future__ import annotations

import json
import zlib
from collections import defaultdict
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Message:
    topic: str
    partition: int
    offset: int
    key: str
    value: dict


class Bus(Protocol):
    def produce(self, topic: str, key: str, value: dict) -> None: ...
    def poll(self, group: str, topic: str, max_messages: int = 1000) -> list[Message]: ...
    def commit(self, group: str, messages: list[Message]) -> None: ...


class InMemoryBus:
    def __init__(self, partitions: int = 4) -> None:
        self.partitions = partitions
        self.logs: dict[str, list[list[Message]]] = defaultdict(lambda: [[] for _ in range(self.partitions)])
        self.committed: dict[tuple[str, str, int], int] = defaultdict(int)
        self.positions: dict[tuple[str, str, int], int] = {}

    def _partition(self, key: str) -> int:
        return zlib.crc32(key.encode()) % self.partitions

    def produce(self, topic: str, key: str, value: dict) -> None:
        p = self._partition(key)
        log = self.logs[topic][p]
        log.append(Message(topic, p, len(log), key, json.loads(json.dumps(value))))

    def poll(self, group: str, topic: str, max_messages: int = 1000) -> list[Message]:
        out: list[Message] = []
        for p, log in enumerate(self.logs[topic]):
            pos = self.positions.get((group, topic, p), self.committed[(group, topic, p)])
            take = log[pos : pos + max(0, max_messages - len(out))]
            out += take
            self.positions[(group, topic, p)] = pos + len(take)
        return out

    def commit(self, group: str, messages: list[Message]) -> None:
        for m in messages:
            k = (group, m.topic, m.partition)
            self.committed[k] = max(self.committed[k], m.offset + 1)

    def rewind(self, group: str, topic: str) -> None:
        """A consumer restart: resume from the last committed offsets, not from where polling got to."""
        for p in range(self.partitions):
            self.positions.pop((group, topic, p), None)


class KafkaBus:  # pragma: no cover - needs a broker; exercised by streaming/docker-compose.yml
    def __init__(self, servers: str) -> None:
        from confluent_kafka import Consumer, Producer

        self._Consumer = Consumer
        self.servers = servers
        self.producer = Producer({"bootstrap.servers": servers, "enable.idempotence": True})
        self.consumers: dict[tuple[str, str], object] = {}

    def produce(self, topic: str, key: str, value: dict) -> None:
        self.producer.produce(topic, key=key.encode(), value=json.dumps(value).encode())
        self.producer.poll(0)

    def _consumer(self, group: str, topic: str):
        k = (group, topic)
        if k not in self.consumers:
            c = self._Consumer({"bootstrap.servers": self.servers, "group.id": group, "enable.auto.commit": False, "auto.offset.reset": "earliest"})
            c.subscribe([topic])
            self.consumers[k] = c
        return self.consumers[k]

    def poll(self, group: str, topic: str, max_messages: int = 1000) -> list[Message]:
        msgs = self._consumer(group, topic).consume(max_messages, timeout=1.0)
        return [Message(m.topic(), m.partition(), m.offset(), m.key().decode(), json.loads(m.value())) for m in msgs if m.error() is None]

    def commit(self, group: str, messages: list[Message]) -> None:
        topics = {m.topic for m in messages}
        for t in topics:
            self._consumer(group, t).commit(asynchronous=False)
