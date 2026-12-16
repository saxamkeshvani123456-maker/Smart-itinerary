"""Measure local PostgreSQL application operations with synthetic data."""

import argparse
import asyncio
import json
import math
import platform
import tracemalloc
from collections.abc import Awaitable, Callable
from hashlib import sha256
from statistics import median
from time import perf_counter

from db_sandbox import Sandbox, UnsafeTestDatabase, configured_url, sandbox
from db_workload import draft, jpeg
from sqlalchemy import event, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.pool import AsyncAdaptedQueuePool

from app.core.event_loop import database_loop_factory
from app.db.database import DatabaseUnavailable
from app.images.postgres import PostgresImageStore
from app.itinerary.persistence import SavedItineraries


def summary(values: list[float]) -> dict[str, float | int]:
    ordered = sorted(values)
    return {
        "n": len(values),
        "median_ms": round(median(values), 2),
        "p95_ms": round(ordered[math.ceil(0.95 * len(values)) - 1], 2),
    }


async def measure[T](
    target: Awaitable[T],
    samples: list[float],
) -> T:
    started = perf_counter()
    result = await target
    samples.append((perf_counter() - started) * 1000)
    return result


async def benchmark(isolated: Sandbox, n: int, concurrency: int) -> dict[str, object]:
    work = draft()
    payload = jpeg()
    samples: dict[str, list[float]] = {
        label: [] for label in ("save", "get", "list", "upload", "image_get", "concurrent_mix")
    }
    async with isolated.database() as database:
        pool = database.engine.pool
        assert isinstance(pool, AsyncAdaptedQueuePool)
        peak_connections = 0

        def checkout(*_args: object) -> None:
            nonlocal peak_connections
            peak_connections = max(peak_connections, pool.checkedout())

        event.listen(pool, "checkout", checkout)
        store = SavedItineraries(database, sha256(b"benchmark-owner").hexdigest())
        photos = PostgresImageStore(database)
        destination = work.itinerary.destinations[0].destination_id
        async with database.engine.connect() as connection:
            version = await connection.scalar(text("SHOW server_version"))

        saved_ids = [await measure(store.save({}, work), samples["save"]) for _ in range(n)]
        for identifier in saved_ids:
            await measure(store.get(identifier), samples["get"])
        for _ in range(n):
            await measure(store.page(20, 0), samples["list"])

        gallery = ""
        stored_bytes = 0
        for index in range(n):
            if index % 8 == 0:
                gallery, _ = await photos.create_gallery(destination, "benchmark")
            image = await measure(photos.upload(gallery, destination, payload), samples["upload"])
            result = await measure(photos.get(gallery, image, False), samples["image_get"])
            assert result is not None
            stored_bytes = len(result[0])

        async def mix(index: int) -> None:
            operations: tuple[Callable[[], Awaitable[object]], ...] = (
                lambda: store.save({}, work),
                lambda: store.get(saved_ids[index % n]),
                lambda: store.page(20, 0),
            )
            await measure(operations[index % 3](), samples["concurrent_mix"])

        await asyncio.gather(*(mix(index) for index in range(concurrency)))
        samples["concurrent_mix"].clear()
        for start in range(0, n * 3, concurrency):
            await asyncio.gather(
                *(mix(index) for index in range(start, min(start + concurrency, n * 3)))
            )
        # Measure Python allocation peaks separately so tracing does not skew latency.
        tracemalloc.start()
        try:
            await asyncio.gather(*(store.get(saved_ids[i % n]) for i in range(concurrency)))
            _, allocation_peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()

        assert pool.checkedout() == 0
        return {
            "python": platform.python_version(),
            "os": platform.platform(),
            "postgresql": version,
            "seed_itineraries": n,
            "jpeg_input_bytes": len(payload),
            "jpeg_stored_bytes": stored_bytes,
            "concurrent_batch_size": concurrency,
            "latencies": {label: summary(values) for label, values in samples.items()},
            "pool_capacity": pool.size(),
            "peak_checked_out": peak_connections,
            "final_checked_out": pool.checkedout(),
            "python_allocation_peak_bytes_concurrent_reads": allocation_peak,
        }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=24)
    parser.add_argument("--concurrency", type=int, default=10)
    args = parser.parse_args()
    if not 8 <= args.samples <= 200 or not 2 <= args.concurrency <= 20:
        parser.error("samples must be 8-200 and concurrency must be 2-20")
    url = configured_url()
    if not url:
        parser.error("Set MANUAL_IMAGES_TEST_URL for a dedicated local test database.")
    try:
        with sandbox(url) as isolated:
            isolated.upgrade()
            isolated.enable_images()
            results = asyncio.run(
                benchmark(isolated, args.samples, args.concurrency),
                loop_factory=database_loop_factory(),
            )
    except (UnsafeTestDatabase, SQLAlchemyError, DatabaseUnavailable):
        print("Benchmark failed. Verify the isolated test database configuration and permissions.")
        return 1
    print(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
