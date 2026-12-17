import asyncio
import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from statistics import median, quantiles
from time import perf_counter

import httpx
import pytest
from db_sandbox import Sandbox
from db_workload import draft
from test_itinerary_generation import CASE_BY_NAME, ScriptedProvider

from app.ai.errors import AIProviderError, Failure
from app.core.config import Settings
from app.core.event_loop import database_loop_factory
from app.db.database import DatabaseUnavailable
from app.images.schemas import GalleryImage, RetrievedImage
from app.images.service import ImageRetrievalService
from app.itinerary.evaluation_cases import EvaluationCase, fixture_itinerary
from app.itinerary.persistence import SavedItineraries
from app.itinerary.plan_contract import PlanResponse
from app.itinerary.plan_keys import PlanKeyError, PlanKeys
from app.itinerary.schemas import ActivityTiming, Destination, ItineraryResult
from app.main import create_app

BASE = "/api/v1/itineraries"
CASE = CASE_BY_NAME["same-city-attractions"]
REQUEST = CASE.inputs.model_dump(mode="json", exclude_unset=True)
AUTH = {"X-Itinerary-Key": "synthetic-plan-owner"}


class Images:
    def __init__(self, mode: str = "complete") -> None:
        self.mode = mode
        self.calls = 0
        self.active = 0
        self.peak = 0

    async def retrieve(self, item: Destination, *, images_per_site: int = 4) -> RetrievedImage:
        self.calls += 1
        self.active += 1
        self.peak = max(self.active, self.peak)
        try:
            await asyncio.sleep(0)
            if self.mode == "fail":
                raise httpx.ConnectError("private Wikimedia error")
            if self.mode in {"partial", "slow"} and item.destination_id == "dest-2":
                if self.mode == "slow":
                    await asyncio.Event().wait()
                return RetrievedImage(destination_id=item.destination_id, status="missing")
            gallery = [
                GalleryImage.model_validate(
                    {
                        "image_url": f"https://upload.wikimedia.org/synthetic-{index}.jpg",
                        "author": "Synthetic author",
                        "license_name": "CC BY",
                    }
                )
                for index in range(images_per_site)
            ]
            return RetrievedImage(
                **dict(gallery[0]),
                destination_id=item.destination_id,
                status="found",
                gallery=gallery,
            )
        finally:
            self.active -= 1

    async def retrieve_itinerary(
        self, itinerary: ItineraryResult, *, images_per_site: int = 4
    ) -> list[RetrievedImage]:
        return list(
            await asyncio.gather(
                *(
                    self.retrieve(item, images_per_site=images_per_site)
                    for item in itinerary.destinations
                    if item.destination_type == "attraction"
                )
            )
        )


@asynccontextmanager
async def client_for(
    provider: ScriptedProvider,
    images: Images,
    database: Sandbox | None = None,
) -> AsyncIterator[httpx.AsyncClient]:
    settings = Settings(_env_file=None, environment="test")
    if database is not None:
        settings = database.settings.model_copy(
            update={
                "environment": "development",
                "host": "127.0.0.1",
                "image_storage_backend": "postgresql",
                "itinerary_access_key": type(database.settings.db_password)(
                    AUTH["X-Itinerary-Key"]
                ),
            }
        )
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        app.state.ai_provider = provider
        app.state.image_service = images
        if database is not None:
            app.state.database.engine.update_execution_options(
                schema_translate_map={None: database.schema}
            )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://localhost"
        ) as client:
            yield client


def test_plan_contract_and_stage_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    async def run() -> None:
        for case, outcome in [
            (CASE_BY_NAME["ambiguous"], "clarification_required"),
            (CASE_BY_NAME["insufficient-duration"], "infeasible"),
        ]:
            images = Images()
            provider = ScriptedProvider((fixture_itinerary(case), 1))
            async with client_for(provider, images) as client:
                invalid = await client.post(f"{BASE}/plan", json=REQUEST | {"images_per_site": 9})
                assert invalid.status_code == 422
                assert len(provider.calls) == 0
                response = await client.post(
                    f"{BASE}/plan", json=case.inputs.model_dump(mode="json", exclude_unset=True)
                )
            assert response.status_code == 200, response.text
            assert response.json()["outcome"] == outcome
            assert response.json()["image_availability"] == "not_applicable"
            assert [item["stage"] for item in response.json()["stages"]] == [
                "generation_and_validation"
            ]
            assert images.calls == 0

        broken = fixture_itinerary(CASE)
        assert broken.trip_overview is not None
        broken.trip_overview.traveller_count += 1
        for provider, status, code in [
            (ScriptedProvider(AIProviderError(Failure.TIMEOUT)), 504, "ai_timeout"),
            (ScriptedProvider(AIProviderError(Failure.UNAVAILABLE)), 503, "ai_unavailable"),
            (ScriptedProvider((broken, 1), (broken, 1)), 502, "itinerary_validation_failed"),
        ]:
            images = Images()
            async with client_for(provider, images) as client:
                response = await client.post(f"{BASE}/plan", json=REQUEST)
            assert response.status_code == status
            assert response.json()["error"]["code"] == code
            assert images.calls == 0

        for mode, availability in [
            ("partial", "partial"),
            ("fail", "unavailable"),
            ("slow", "partial"),
        ]:
            monkeypatch.setenv("ITINERARY_PLAN_IMAGE_TIMEOUT_SECONDS", "1")
            images = Images(mode)
            async with client_for(ScriptedProvider((fixture_itinerary(CASE), 1)), images) as client:
                response = await client.post(f"{BASE}/plan", json=REQUEST)
            assert response.status_code == 200
            body = response.json()
            assert body["image_availability"] == availability and body["outcome"] == "draft"
            assert body["missing_image_destination_ids"]
            assert body["schema_version"] == "1.0"
            assert body["warnings"][0]["code"] == "image_lookup_incomplete"
            assert "private Wikimedia error" not in response.text
            assert images.active == 0
            assert images.peak == 2

    asyncio.run(run(), loop_factory=database_loop_factory())


def test_key_cancellation_capacity_and_expiration() -> None:
    async def run() -> None:
        keys = PlanKeys(capacity=1, ttl_seconds=0)
        release = asyncio.Event()
        started = asyncio.Event()
        calls = 0
        expected = PlanResponse.model_validate(
            dict(draft()) | {"outcome": "draft", "total_duration_ms": 0}
        )

        async def operation() -> PlanResponse:
            nonlocal calls
            calls += 1
            started.set()
            await release.wait()
            return expected

        first = asyncio.create_task(keys.run(("owner", b"key"), b"input", operation))
        await asyncio.wait_for(started.wait(), 1)
        first.cancel()
        with pytest.raises(asyncio.CancelledError):
            await first
        with pytest.raises(PlanKeyError, match="different input"):
            await keys.run(("owner", b"key"), b"other", operation)
        with pytest.raises(PlanKeyError, match="full"):
            await keys.run(("other", b"key"), b"input", operation)
        follower = asyncio.create_task(keys.run(("owner", b"key"), b"input", operation))
        await asyncio.sleep(0)
        release.set()
        assert (await follower) == (expected, True)
        assert calls == 1
        assert (await keys.run(("other", b"key"), b"input", operation)) == (expected, False)

        async def failure() -> PlanResponse:
            raise ValueError("synthetic failure")

        with pytest.raises(ValueError):
            await keys.run(("owner", b"key"), b"input", failure)
        release.clear()
        started.clear()
        pending = asyncio.create_task(keys.run(("owner", b"key"), b"input", operation))
        await asyncio.wait_for(started.wait(), 1)
        await keys.aclose()
        with pytest.raises(asyncio.CancelledError):
            await pending
        assert not keys.entries

    asyncio.run(run())


def test_saved_plan_duplicate_requests_and_recovery(
    database_sandbox: Sandbox,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database_sandbox.upgrade()
    provider = ScriptedProvider((fixture_itinerary(CASE), 1), (fixture_itinerary(CASE), 1))
    images = Images()

    async def run() -> None:
        headers = AUTH | {"Idempotency-Key": "same-request"}
        async with client_for(provider, images, database_sandbox) as client:
            assert (await client.post(f"{BASE}/plan", json=REQUEST)).status_code == 403
            one, two = await asyncio.gather(
                *(client.post(f"{BASE}/plan", json=REQUEST, headers=headers) for _ in range(2))
            )
            assert one.status_code == two.status_code == 200
            a, b = one.json(), two.json()
            assert a["request_id"] != b["request_id"]
            assert a["itinerary_id"] == b["itinerary_id"]
            assert sorted((a["replayed"], b["replayed"])) == [False, True]
            assert a["image_availability"] == "complete"
            assert all(len(item["gallery"]) == 4 for item in a["automatic_images"].values())
            assert a["manual_gallery_ids"] == {}
            assert [item["stage"] for item in a["stages"]] == [
                "generation_and_validation",
                "save_itinerary",
                "find_photographs",
                "save_photograph_references",
            ]
            assert len(provider.calls) == 1 and images.calls == 2
            trips = (await client.get(f"{BASE}/saved", headers=AUTH)).json()
            assert len(trips["items"]) == 1
            conflict = await client.post(
                f"{BASE}/plan", json=REQUEST | {"images_per_site": 2}, headers=headers
            )
            assert conflict.status_code == 409
            assert conflict.json()["error"]["code"] == "idempotency_conflict"

            async def reject(self: SavedItineraries, *args: object) -> None:
                raise DatabaseUnavailable

            with monkeypatch.context() as patch:
                patch.setattr(SavedItineraries, "remember_images", reject)
                response = await client.post(f"{BASE}/plan", json=REQUEST, headers=AUTH)
            assert response.status_code == 200
            recovery = response.json()
            assert recovery["warnings"][0]["code"] == "image_reference_save_failed"
            recovery_id = recovery["itinerary_id"]
            fresh = await client.post(
                f"{BASE}/images",
                params={"itinerary_id": recovery_id},
                headers=AUTH,
                json={"itinerary": recovery["itinerary"]},
            )
            assert fresh.status_code == 200
            assert len(provider.calls) == 2

        async with client_for(ScriptedProvider(), Images(), database_sandbox) as restarted:
            for identifier in (recovery_id, a["itinerary_id"]):
                saved = await restarted.get(f"{BASE}/saved/{identifier}", headers=AUTH)
                assert saved.status_code == 200
                assert len(saved.json()["automatic_images"]) == 2
                assert saved.json()["draft"]["itinerary"] == a["itinerary"]

    asyncio.run(run(), loop_factory=database_loop_factory())


def test_postgres_failure_returns_draft_and_replays_without_regenerating(
    database_sandbox: Sandbox,
) -> None:
    # The isolated schema exists but has no saved itinerary table.
    provider = ScriptedProvider((fixture_itinerary(CASE), 1))
    images = Images()

    async def run() -> None:
        headers = AUTH | {"Idempotency-Key": "keep-failed-save-result"}
        async with client_for(provider, images, database_sandbox) as client:
            for replayed in (False, True):
                response = await client.post(f"{BASE}/plan", headers=headers, json=REQUEST)
                assert response.status_code == 503
                body = response.json()
                assert body["outcome"] == "persistence_failed" and body["replayed"] == replayed
                assert body["itinerary"]["planning_status"] == "draft"
                assert body["itinerary_id"] is None
            assert len(provider.calls) == 1 and images.calls == 0

    asyncio.run(run(), loop_factory=database_loop_factory())


def test_measure_mocked_plan_endpoint_overhead() -> None:
    async def run() -> None:
        samples = 24
        provider = ScriptedProvider(*[(fixture_itinerary(CASE), 1)] * (3 * samples + 4))
        images = Images()
        async with client_for(provider, images) as client:
            durations: dict[str, list[float]] = {"generate": [], "plan": []}
            enrichment = []
            for index in range(samples + 2):
                for name in durations:
                    started = perf_counter()
                    response = await client.post(f"{BASE}/{name}", json=REQUEST)
                    duration_ms = (perf_counter() - started) * 1000
                    assert response.status_code == 200
                    if index >= 2:
                        durations[name].append(duration_ms)
                        if name == "plan":
                            data = response.json()
                            enrichment.append(
                                data["total_duration_ms"] - data["stages"][0]["duration_ms"]
                            )
            for name, values in (durations | {"plan_after_generation": enrichment}).items():
                p95 = quantiles(values, n=20, method="inclusive")[18]
                print(f"{name}: n={samples}, median={median(values):.2f} ms, p95={p95:.2f} ms")

            async def timed_plan() -> float:
                started = perf_counter()
                response = await client.post(f"{BASE}/plan", json=REQUEST)
                assert response.status_code == 200
                return (perf_counter() - started) * 1000

            concurrent = []
            for _ in range(3):
                concurrent.extend(await asyncio.gather(*(timed_plan() for _ in range(8))))
            p95 = quantiles(concurrent, n=20, method="inclusive")[18]
            print(
                f"concurrent_plan: n={samples}, median={median(concurrent):.2f} ms, "
                f"p95={p95:.2f} ms"
            )

    asyncio.run(run())


def test_image_coalescing_cancels_only_after_last_waiter() -> None:
    async def run() -> None:
        started = asyncio.Event()
        provider_cancelled = asyncio.Event()
        calls = 0

        async def handle(request: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                provider_cancelled.set()
            raise AssertionError("Provider request must be cancelled")

        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
            service = ImageRetrievalService(http)
            item = next(
                d
                for d in fixture_itinerary(CASE).destinations
                if d.destination_type == "attraction"
            )
            assert item.image_search is not None
            first = asyncio.create_task(service.retrieve(item))
            async with asyncio.timeout(1):
                await started.wait()
            second = asyncio.create_task(service.retrieve(item))
            await asyncio.sleep(0)
            first.cancel()
            with pytest.raises(asyncio.CancelledError):
                await first
            assert not provider_cancelled.is_set()
            second.cancel()
            with pytest.raises(asyncio.CancelledError):
                await second
            assert provider_cancelled.is_set() and calls == 1
            assert not service._pending and not service._waiters
            await service.aclose()

    asyncio.run(run())


def test_frontend_plan_matrix_on_postgres(database_sandbox: Sandbox) -> None:
    database_sandbox.upgrade()
    cases = [
        CASE_BY_NAME[name]
        for name in (
            "same-city-attractions",
            "multiple-cities",
            "mixed-destinations",
            "automatic-duration",
            "fixed-dates",
            "one-way",
            "overnight",
            "ambiguous",
            "insufficient-duration",
        )
    ]
    cases.append(
        EvaluationCase(
            "one-day",
            CASE_BY_NAME["mandatory-attraction"].inputs.model_copy(
                update={
                    "starting_location": "Jaipur",
                    "trip_duration_days": 1,
                }
            ),
            CASE_BY_NAME["mandatory-attraction"].places,
            "draft",
            False,
        )
    )
    cases.append(
        EvaluationCase(
            "long",
            CASE.inputs.model_copy(update={"trip_duration_days": 14}),
            CASE.places,
            "draft",
            False,
        )
    )
    international = cases[6]
    cases.append(
        EvaluationCase(
            "overnight",
            international.inputs.model_copy(update={"starting_location": "Dubai, UAE"}),
            international.places,
            "draft",
            False,
        )
    )
    plans = [fixture_itinerary(case) for case in cases]
    leg = plans[-1].days[0].activities[0]
    leg.name = "Overnight flight to Jaipur"
    leg.timing = ActivityTiming(
        end_day_offset=1, start_utc_offset_minutes=240, end_utc_offset_minutes=330
    )
    leg.estimated_duration_minutes = 390

    async def run() -> None:
        provider = ScriptedProvider(*[(item, 1) for item in plans])
        images = Images()
        async with client_for(provider, images, database_sandbox) as client:
            for case in cases:
                before = images.calls
                response = await client.post(
                    f"{BASE}/plan",
                    headers=AUTH,
                    json=case.inputs.model_dump(mode="json", exclude_unset=True),
                )
                assert response.status_code == 200, (case.name, response.text)
                body = response.json()
                assert body["outcome"] == case.expected
                if case.expected != "draft":
                    assert body["itinerary_id"] is None and images.calls == before
                    continue
                assert body["validation"]["metrics"]["schedule_conflicts"] == 0
                assert body["validation"]["metrics"]["scheduled_mandatory_attractions"] == sum(
                    place.kind == "attraction" for place in case.places
                )
                saved = await client.get(f"{BASE}/saved/{body['itinerary_id']}", headers=AUTH)
                assert saved.json()["draft"]["itinerary"] == body["itinerary"]
                assert body["generation"]["correction_count"] == 0
            assert len(provider.calls) == len(cases)

    asyncio.run(run(), loop_factory=database_loop_factory())


def test_replay_reads_current_gallery_state_and_respects_deletion(
    database_sandbox: Sandbox,
) -> None:
    database_sandbox.upgrade()
    database_sandbox.enable_images()

    async def run() -> None:
        provider = ScriptedProvider((fixture_itinerary(CASE), 1))
        images = Images("fail")
        headers = AUTH | {"Idempotency-Key": "fixture-replay"}
        async with client_for(provider, images, database_sandbox) as client:
            response = await client.post(f"{BASE}/plan", json=REQUEST, headers=headers)
            assert response.status_code == 200, response.text
            original = response.json()
            assert original["image_availability"] == "unavailable"
            trip_id = original["itinerary_id"]
            target = f"{BASE}/saved/{trip_id}"
            itinerary = original["itinerary"]
            attraction = next(
                place
                for place in itinerary["destinations"]
                if place["destination_type"] == "attraction"
            )
            gallery = await client.post(
                f"{BASE}/images/manual/galleries",
                json={"itinerary": itinerary, "destination_id": attraction["destination_id"]},
            )
            assert gallery.status_code == 201, gallery.text
            gallery_id = gallery.json()["gallery_id"]
            attachment = await client.post(
                f"{target}/galleries",
                json={"gallery_id": gallery_id},
                headers=AUTH | {"X-Gallery-Key": gallery.json()["access_key"]},
            )
            assert attachment.status_code == 204
            images.mode = "complete"
            refresh = await client.post(
                f"{BASE}/images",
                params={"itinerary_id": trip_id},
                json={"itinerary": itinerary},
                headers=AUTH,
            )
            assert refresh.status_code == 200
            before_replay = images.calls
            replay = await client.post(f"{BASE}/plan", json=REQUEST, headers=headers)
            assert replay.status_code == 200, replay.text
            result = replay.json()
            assert result["replayed"] and result["image_availability"] == "complete"
            assert result["manual_gallery_ids"] == {attraction["destination_id"]: gallery_id}
            assert result["stages"] == original["stages"]
            assert images.calls == before_replay
            assert (await client.delete(target, headers=AUTH)).status_code == 204
            assert (
                await client.post(f"{BASE}/plan", json=REQUEST, headers=headers)
            ).status_code == 404
            assert len(provider.calls) == 1

    asyncio.run(run(), loop_factory=database_loop_factory())


def test_plan_body_limit_and_openapi_security() -> None:
    app = create_app(Settings(_env_file=None, environment="test"))
    schema = app.openapi()
    assert schema["paths"][f"{BASE}/plan"]["post"]["security"] == [{"ItineraryKey": []}]
    assert schema["paths"][f"{BASE}/saved/{{itinerary_id}}/galleries"]["post"]["security"] == [
        {"ItineraryKey": [], "GalleryKey": []}
    ]

    async def run() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://localhost",
        ) as client:
            response = await client.post(
                f"{BASE}/plan",
                content=b" " * (256 * 1024 + 1),
                headers={"Content-Type": "application/json"},
            )
            assert response.status_code == 413
            assert response.json()["request_id"] == response.headers["X-Request-ID"]

    asyncio.run(run())


def test_plan_validation_failure_logs_sanitized_failure_event_once(
    caplog: pytest.LogCaptureFixture,
) -> None:
    wrong = fixture_itinerary(CASE)
    assert wrong.trip_overview is not None
    wrong.trip_title = "PRIVATE_PLAN_DRAFT_DO_NOT_LOG"
    wrong.trip_overview.traveller_count = 9
    caplog.set_level(logging.INFO, logger="smart_itinerary")

    async def run() -> None:
        provider = ScriptedProvider((wrong, 1), (wrong, 1))
        async with client_for(provider, Images("complete")) as client:
            response = await client.post(
                f"{BASE}/plan",
                json=REQUEST | {"special_instructions": "PRIVATE_PLAN_INSTRUCTIONS_DO_NOT_LOG"},
            )
        assert response.status_code == 502
        body = response.json()
        assert body["error"]["code"] == "itinerary_validation_failed"
        request_id = response.headers["X-Request-ID"]
        events = [
            json.loads(record.message)
            for record in caplog.records
            if record.name == "smart_itinerary.itinerary"
            and '"itinerary_generation_failed"' in record.message
        ]
        assert len(events) == 1
        event = events[0]
        assert event["request_id"] == request_id
        assert event["route"] == f"{BASE}/plan"
        assert event["http_status"] == 502
        assert event["provider_attempt_count"] == 2
        assert event["correction_count"] == 1
        assert event["token_usage"] == {"input_tokens": 20, "output_tokens": 40, "total_tokens": 60}
        assert any(issue["code"] == "traveller_count" for issue in event["validation_issues"])
        assert "PRIVATE_PLAN_DRAFT_DO_NOT_LOG" not in caplog.text
        assert "PRIVATE_PLAN_INSTRUCTIONS_DO_NOT_LOG" not in caplog.text

    asyncio.run(run(), loop_factory=database_loop_factory())
