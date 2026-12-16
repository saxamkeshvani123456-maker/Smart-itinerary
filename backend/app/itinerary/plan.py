import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from time import perf_counter

from fastapi import HTTPException
from pydantic import JsonValue

from app.core.observability import current_request_id
from app.db.database import DatabaseUnavailable
from app.images.schemas import RetrievedImage
from app.images.service import ImageRetrievalService
from app.itinerary.persistence import SavedItineraries
from app.itinerary.plan_contract import PlanResponse, PlanWarning, StageTiming
from app.itinerary.schemas import Destination
from app.itinerary.service import ItineraryGenerationError, ItineraryGenerationService
from app.travel.schemas import TravelRequirementsInput

logger = logging.getLogger("smart_itinerary.workflow")
SAVE_TIMEOUT_SECONDS = 15


def elapsed(started: float) -> float:
    return round((perf_counter() - started) * 1000, 2)


class PlanService:
    def __init__(
        self,
        generation: ItineraryGenerationService,
        images: ImageRetrievalService,
        store: SavedItineraries | None,
        image_timeout_seconds: float,
    ) -> None:
        self.generation = generation
        self.images = images
        self.store = store
        self.image_timeout_seconds = image_timeout_seconds

    async def plan(
        self,
        requirements: TravelRequirementsInput,
        original: dict[str, JsonValue],
        *,
        request_id: str,
        images_per_site: int,
    ) -> PlanResponse:
        started = perf_counter()
        stages: list[StageTiming] = []

        def stage(name: StageTiming) -> None:
            stages.append(name)
            logger.info(
                json.dumps(
                    {"event": "itinerary_plan_stage", "request_id": request_id, **name.model_dump()}
                )
            )

        try:
            draft = await self.generation.generate(requirements, request_id=request_id)
        except ItineraryGenerationError:
            stage(
                StageTiming(
                    stage="generation_and_validation", duration_ms=elapsed(started), status="failed"
                )
            )
            raise
        stage(
            StageTiming(
                stage="generation_and_validation", duration_ms=elapsed(started), status="completed"
            )
        )
        outcome = draft.itinerary.planning_status
        response = PlanResponse(
            **dict(draft),
            outcome=outcome,
            total_duration_ms=0,
        )

        async def persist(operation: Callable[[], Awaitable[None]], name: StageTiming) -> bool:
            begin = perf_counter()
            try:
                async with asyncio.timeout(SAVE_TIMEOUT_SECONDS):
                    await operation()
            except (TimeoutError, DatabaseUnavailable):
                name.status = "failed"
            finally:
                name.duration_ms = elapsed(begin)
            stage(name)
            return name.status == "completed"

        if outcome == "draft":
            store = self.store
            if store is not None:

                async def save_draft() -> None:
                    response.itinerary_id = await store.save(original, draft)

                if not await persist(
                    save_draft,
                    StageTiming(stage="save_itinerary", duration_ms=0, status="completed"),
                ):
                    response.outcome = "persistence_failed"
                    response.warnings.append(
                        PlanWarning(
                            code="itinerary_save_failed",
                            message="The draft is available, but saving could not be confirmed.",
                        )
                    )

            if response.outcome == "draft":
                attractions = [
                    item
                    for item in draft.itinerary.destinations
                    if item.destination_type == "attraction"
                ]
                if attractions:
                    begin = perf_counter()
                    results = await self.find_images(attractions, images_per_site)
                    response.automatic_images = results
                    found = sum(result.status == "found" for result in results.values())
                    response.missing_image_destination_ids = [
                        key for key, value in results.items() if value.status != "found"
                    ]
                    incomplete = any(
                        result.status != "found" or len(result.gallery) < images_per_site
                        for result in results.values()
                    )
                    response.image_availability = (
                        "unavailable" if not found else "partial" if incomplete else "complete"
                    )
                    stage(
                        StageTiming(
                            stage="find_photographs",
                            duration_ms=elapsed(begin),
                            status="failed"
                            if not found
                            else "partial"
                            if incomplete
                            else "completed",
                        )
                    )
                    if incomplete:
                        response.warnings.append(
                            PlanWarning(
                                code="image_lookup_incomplete",
                                message=(
                                    "Some photographs are missing. Retry image lookup "
                                    "or add a manual gallery."
                                ),
                            )
                        )
                    itinerary_id = response.itinerary_id
                    if found and store is not None and itinerary_id is not None:

                        async def save_images() -> None:
                            try:
                                await store.remember_images(
                                    itinerary_id, draft.itinerary, list(results.values())
                                )
                            except HTTPException as exc:
                                if exc.status_code != 404:
                                    raise
                                raise DatabaseUnavailable from None

                        if not await persist(
                            save_images,
                            StageTiming(
                                stage="save_photograph_references",
                                duration_ms=0,
                                status="completed",
                            ),
                        ):
                            response.warnings.append(
                                PlanWarning(
                                    code="image_reference_save_failed",
                                    message=(
                                        "The itinerary is saved. Retry image lookup to save "
                                        "photograph references."
                                    ),
                                )
                            )

        response.stages = stages
        response.total_duration_ms = elapsed(started)
        return response

    async def find_images(
        self, attractions: list[Destination], images_per_site: int
    ) -> dict[str, RetrievedImage]:
        async def lookup(item: Destination) -> RetrievedImage:
            try:
                return await self.images.retrieve(item, images_per_site=images_per_site)
            except Exception as exc:
                logger.warning(
                    json.dumps(
                        {
                            "event": "itinerary_image_lookup_failed",
                            "request_id": current_request_id.get(),
                            "exception_type": type(exc).__name__,
                        }
                    )
                )
                return RetrievedImage(destination_id=item.destination_id, status="unavailable")

        # The shared image service limits actual provider work across all requests.
        tasks = {item.destination_id: asyncio.create_task(lookup(item)) for item in attractions}
        try:
            done, _ = await asyncio.wait(tasks.values(), timeout=self.image_timeout_seconds)
            return {
                key: task.result()
                if task in done
                else RetrievedImage(destination_id=key, status="unavailable")
                for key, task in tasks.items()
            }
        finally:
            for task in tasks.values():
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks.values(), return_exceptions=True)
