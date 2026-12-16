import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import BaseModel, JsonValue
from sqlalchemy import Select, delete, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import Database, DatabaseUnavailable
from app.images.schemas import GalleryImage, RetrievedImage
from app.itinerary.schemas import ItineraryResult
from app.itinerary.service import GeneratedItinerary
from app.itinerary.tables import links, saved


class TripSummary(BaseModel):
    itinerary_id: UUID
    trip_title: str
    prompt_version: str
    created_at: datetime
    modified_at: datetime
    schema_version: int


class SavedTrip(TripSummary):
    original_requirements: dict[str, JsonValue]
    draft: GeneratedItinerary
    automatic_images: dict[str, RetrievedImage]
    manual_gallery_ids: dict[str, UUID]


class SavedPage(BaseModel):
    items: list[TripSummary]
    next_offset: int | None


class SavedItineraries:
    def __init__(self, database: Database, owner_hash: str) -> None:
        self.database = database
        self.scope = saved.c.owner_hash == owner_hash
        self.owner_hash = owner_hash

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[AsyncSession]:
        try:
            async with self.database.transaction() as session:
                yield session
        except DBAPIError:
            raise DatabaseUnavailable from None

    def _trip(self, itinerary_id: UUID) -> Select[tuple[Any]]:
        return select(saved).where(self.scope, saved.c.itinerary_id == itinerary_id)

    async def save(self, original: dict[str, JsonValue], draft: GeneratedItinerary) -> UUID:
        if draft.itinerary.planning_status != "draft" or draft.validation.errors:
            raise ValueError("Only validated drafts can be saved.")
        itinerary_id = uuid4()
        async with self.transaction() as session:
            await session.execute(
                insert(saved).values(
                    itinerary_id=itinerary_id,
                    owner_hash=self.owner_hash,
                    trip_title=draft.itinerary.trip_title,
                    prompt_version=draft.generation.prompt_version,
                    original_requirements=original,
                    snapshot=draft.model_dump(mode="json", exclude={"itinerary_id"}),
                )
            )
        return itinerary_id

    async def require_saved(self, itinerary_id: UUID) -> None:
        async with self.transaction() as session:
            exists = await session.scalar(
                select(saved.c.itinerary_id).where(
                    self.scope,
                    saved.c.itinerary_id == itinerary_id,
                )
            )
        if exists is None:
            raise HTTPException(404, "Itinerary not found.")

    async def get(self, itinerary_id: UUID) -> SavedTrip:
        # A single READ COMMITTED snapshot keeps the itinerary and its links consistent.
        associations = (
            select(func.jsonb_object_agg(links.c.destination_id, links.c.gallery_id))
            .where(links.c.itinerary_id == saved.c.itinerary_id)
            .scalar_subquery()
            .label("gallery_associations")
        )
        async with self.transaction() as session:
            row = (
                (await session.execute(self._trip(itinerary_id).add_columns(associations)))
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise HTTPException(404, "Itinerary not found.")
        draft = GeneratedItinerary.model_validate_json(json.dumps(row["snapshot"]))
        draft.itinerary_id = itinerary_id
        return SavedTrip(
            **{name: row[name] for name in TripSummary.model_fields},
            original_requirements=row["original_requirements"],
            draft=draft,
            automatic_images=row["automatic_images"],
            manual_gallery_ids=row["gallery_associations"] or {},
        )

    async def page(self, limit: int, offset: int) -> SavedPage:
        async with self.transaction() as session:
            rows = (
                (
                    await session.execute(
                        select(*(saved.c[name] for name in TripSummary.model_fields))
                        .where(self.scope)
                        .order_by(saved.c.created_at.desc(), saved.c.itinerary_id.desc())
                        .limit(limit + 1)
                        .offset(offset)
                    )
                )
                .mappings()
                .all()
            )
        return SavedPage(
            items=[TripSummary.model_validate(row) for row in rows[:limit]],
            next_offset=offset + limit if len(rows) > limit and offset + limit <= 10_000 else None,
        )

    async def delete(self, itinerary_id: UUID) -> None:
        async with self.transaction() as session:
            deleted = await session.scalar(
                delete(saved)
                .where(
                    self.scope,
                    saved.c.itinerary_id == itinerary_id,
                )
                .returning(saved.c.itinerary_id)
            )
            if deleted is None:
                raise HTTPException(404, "Itinerary not found.")

    async def remember_images(
        self,
        itinerary_id: UUID,
        itinerary: ItineraryResult,
        results: list[RetrievedImage],
    ) -> None:
        attractions = {
            item.destination_id
            for item in itinerary.destinations
            if item.destination_type == "attraction"
        }
        updates = [
            item
            for item in results
            if item.status == "found"
            and item.destination_id in attractions
            and item.source == "automatic"
            and item.image_url
        ]
        if not updates:
            return
        async with self.transaction() as session:
            stored_images = await session.scalar(
                select(saved.c.automatic_images)
                .where(self.scope, saved.c.itinerary_id == itinerary_id)
                .with_for_update()
            )
            if stored_images is None:
                raise HTTPException(404, "Itinerary not found.")
            images = dict(stored_images)
            for item in updates:
                current = item.model_dump(mode="json", exclude={"manual_gallery"})
                previous = images.get(item.destination_id, {}).get("gallery", [])
                distinct: dict[str, dict[str, Any]] = {}
                cover = item.model_dump(mode="json", include=set(GalleryImage.model_fields))
                for photo in [cover, *current["gallery"], *previous]:
                    if photo["source"] == "automatic" and photo["image_url"]:
                        distinct.setdefault(photo["image_url"], photo)
                current["gallery"] = list(distinct.values())[:8]
                images[item.destination_id] = current
            await session.execute(
                update(saved)
                .where(
                    self.scope,
                    saved.c.itinerary_id == itinerary_id,
                )
                .values(automatic_images=images, modified_at=func.now())
            )

    async def associate(self, itinerary_id: UUID, destination_id: str, gallery_id: UUID) -> None:
        async with self.transaction() as session:
            exists = await session.scalar(
                select(saved.c.itinerary_id)
                .where(self.scope, saved.c.itinerary_id == itinerary_id)
                .with_for_update()
            )
            if exists is None:
                raise HTTPException(404, "Itinerary not found.")
            added = await session.scalar(
                pg_insert(links)
                .values(
                    itinerary_id=itinerary_id,
                    destination_id=destination_id,
                    gallery_id=str(gallery_id),
                )
                .on_conflict_do_nothing()
                .returning(links.c.gallery_id)
            )
            if added is None:
                previous = await session.scalar(
                    select(links.c.gallery_id).where(
                        links.c.itinerary_id == itinerary_id,
                        links.c.destination_id == destination_id,
                    )
                )
                if previous != str(gallery_id):
                    raise HTTPException(409, "Gallery association already exists.")
            else:
                await session.execute(
                    update(saved)
                    .where(
                        self.scope,
                        saved.c.itinerary_id == itinerary_id,
                    )
                    .values(modified_at=func.now())
                )
