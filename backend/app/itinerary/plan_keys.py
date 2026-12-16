import asyncio
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from typing import Any

from app.itinerary.plan_contract import PlanResponse


class PlanKeyError(Exception):
    def __init__(self, code: str, message: str, status: int) -> None:
        super().__init__(message)
        self.code = code
        self.status = status


@dataclass(slots=True)
class Entry:
    fingerprint: bytes
    task: asyncio.Task[PlanResponse]
    expires_at: float | None = None


class PlanKeys:
    """One event loop owns each process-local idempotency table."""

    def __init__(self, *, capacity: int = 32, ttl_seconds: float = 900) -> None:
        self.entries: dict[tuple[str, bytes], Entry] = {}
        self.capacity = capacity
        self.ttl_seconds = ttl_seconds

    async def run(
        self,
        key: tuple[str, bytes],
        fingerprint: bytes,
        operation: Callable[[], Coroutine[Any, Any, PlanResponse]],
    ) -> tuple[PlanResponse, bool]:
        loop = asyncio.get_running_loop()
        now = loop.time()
        for candidate, entry in list(self.entries.items()):
            if entry.expires_at is not None and entry.expires_at <= now:
                del self.entries[candidate]
        existing = self.entries.get(key)
        if existing is not None:
            if existing.fingerprint != fingerprint:
                raise PlanKeyError(
                    "idempotency_conflict",
                    "The idempotency key was used with different input.",
                    409,
                )
            return await asyncio.shield(existing.task), True
        if len(self.entries) >= self.capacity:
            raise PlanKeyError(
                "idempotency_capacity", "The idempotency table is full. Try later.", 503
            )

        task = asyncio.create_task(operation())
        entry = Entry(fingerprint, task)
        self.entries[key] = entry

        def finish(completed: asyncio.Task[PlanResponse]) -> None:
            # Observe errors even when the original HTTP caller has gone away.
            failed = completed.cancelled() or completed.exception() is not None
            if self.entries.get(key) is entry:
                if failed:
                    del self.entries[key]
                else:
                    entry.expires_at = loop.time() + self.ttl_seconds

        task.add_done_callback(finish)
        return await asyncio.shield(task), False

    async def aclose(self) -> None:
        tasks = [entry.task for entry in self.entries.values()]
        self.entries.clear()
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
