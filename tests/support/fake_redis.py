"""The few Redis and arq calls the admin panel makes, in memory: tests need no
Redis. `enqueue_job` refuses a taken id the way arq does."""

from __future__ import annotations

from typing import Any

from arq.constants import job_key_prefix, result_key_prefix


class FakeRedis:
    def __init__(self) -> None:
        self.keys: dict[str, bytes] = {}
        self.queues: dict[str, dict[bytes, float]] = {}
        self.enqueued: list[tuple[str, str, str]] = []

    async def exists(self, key: str) -> int:
        return int(key in self.keys)

    async def get(self, key: str) -> bytes | None:
        return self.keys.get(key)

    async def set(self, key: str, value: str, ex: Any = None) -> None:
        self.keys[key] = value.encode()

    async def delete(self, key: str) -> None:
        self.keys.pop(key, None)

    async def zrange(
        self, queue: str, start: int, end: int, withscores: bool
    ) -> list[tuple[bytes, float]]:
        return sorted(self.queues.get(queue, {}).items(), key=lambda item: item[1])

    async def enqueue_job(self, function: str, *, _job_id: str, _queue_name: str) -> object | None:
        if {job_key_prefix + _job_id, result_key_prefix + _job_id} & self.keys.keys():
            return None
        self.keys[job_key_prefix + _job_id] = b"job"
        self.enqueued.append((function, _job_id, _queue_name))
        return object()
