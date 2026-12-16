from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from hashlib import sha256
from hmac import compare_digest
from secrets import token_urlsafe
from uuid import uuid4

from fastapi import HTTPException
from pydantic import HttpUrl
from sqlalchemy import delete, func, insert, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.db.database import Database, DatabaseUnavailable
from app.images.manual import MAX_MANUAL_IMAGES, ManualImageStore, optimize_photo
from app.images.schemas import GalleryImage
from app.images.tables import galleries, images, verification


class AsyncSQLiteImageStore:
    """Explicit pre-cutover store using the existing SQLite implementation."""

    def __init__(self, path: str) -> None:
        self.store = ManualImageStore(path)

    async def create_gallery(self, destination_id: str, itinerary_hash: str) -> tuple[str, str]:
        return await run_in_threadpool(self.store.create_gallery, destination_id, itinerary_hash)

    async def authorize(self, gallery_id: str, token: str) -> tuple[str, str]:
        return await run_in_threadpool(self.store.authorize, gallery_id, token)

    async def upload(self, gallery_id: str, destination_id: str, raw: bytes) -> str:
        return await run_in_threadpool(self.store.upload, gallery_id, destination_id, raw)

    async def list(self, gallery_id: str, base_url: str) -> list[GalleryImage]:
        return await run_in_threadpool(self.store.list, gallery_id, base_url)

    async def get(
        self, gallery_id: str, image_id: str, thumbnail: bool
    ) -> tuple[bytes, str] | None:
        return await run_in_threadpool(self.store.get, gallery_id, image_id, thumbnail)

    async def delete(self, gallery_id: str, image_id: str) -> bool:
        return await run_in_threadpool(self.store.delete, gallery_id, image_id)


class PostgresImageStore:
    def __init__(self, database: Database) -> None:
        self.database = database

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[AsyncSession]:
        try:
            async with self.database.transaction() as session:
                if (
                    await session.scalar(select(verification.c.id).where(verification.c.id == 1))
                    != 1
                ):
                    raise DatabaseUnavailable
                yield session
        except DBAPIError:
            raise DatabaseUnavailable from None

    async def create_gallery(self, destination_id: str, itinerary_hash: str) -> tuple[str, str]:
        gallery_id, token = str(uuid4()), token_urlsafe(32)
        async with self.transaction() as session:
            await session.execute(
                insert(galleries).values(
                    gallery_id=gallery_id,
                    destination_id=destination_id,
                    itinerary_hash=itinerary_hash,
                    token_hash=sha256(token.encode()).hexdigest(),
                )
            )
        return gallery_id, token

    async def authorize(self, gallery_id: str, token: str) -> tuple[str, str]:
        async with self.transaction() as session:
            row = (
                await session.execute(
                    select(
                        galleries.c.destination_id,
                        galleries.c.itinerary_hash,
                        galleries.c.token_hash,
                    ).where(galleries.c.gallery_id == gallery_id)
                )
            ).one_or_none()
        if row is None or not compare_digest(row.token_hash, sha256(token.encode()).hexdigest()):
            raise HTTPException(404, "Gallery not found.")
        return str(row.destination_id), str(row.itinerary_hash)

    async def upload(self, gallery_id: str, destination_id: str, raw: bytes) -> str:
        width, height, image, thumbnail = await run_in_threadpool(optimize_photo, raw)
        image_id = str(uuid4())
        async with self.transaction() as session:
            # Serialize the count and insert on this gallery across processes.
            owner = await session.scalar(
                select(galleries.c.destination_id)
                .where(galleries.c.gallery_id == gallery_id)
                .with_for_update()
            )
            if owner != destination_id:
                raise HTTPException(404, "Gallery not found.")
            count = await session.scalar(
                select(func.count()).select_from(images).where(images.c.gallery_id == gallery_id)
            )
            if count is not None and count >= MAX_MANUAL_IMAGES:
                raise HTTPException(409, "This attraction already has eight uploaded photographs.")
            await session.execute(
                insert(images).values(
                    image_id=image_id,
                    gallery_id=gallery_id,
                    destination_id=destination_id,
                    mime_type="image/jpeg",
                    width=width,
                    height=height,
                    file_size=len(image),
                    created_at=datetime.now(UTC).isoformat(),
                    image=image,
                    thumbnail=thumbnail,
                )
            )
        return image_id

    async def list(self, gallery_id: str, base_url: str) -> list[GalleryImage]:
        async with self.transaction() as session:
            rows = (
                await session.execute(
                    select(images.c.image_id, images.c.width, images.c.height)
                    .where(images.c.gallery_id == gallery_id)
                    .order_by(images.c.created_at, images.c.image_id)
                )
            ).all()
        return [
            GalleryImage(
                source="manual",
                image_title=f"Uploaded photograph {row.image_id}",
                image_url=HttpUrl(f"{base_url}{row.image_id}/file"),
                thumbnail_url=HttpUrl(f"{base_url}{row.image_id}/thumbnail"),
                width=row.width,
                height=row.height,
            )
            for row in rows
        ]

    async def get(
        self, gallery_id: str, image_id: str, thumbnail: bool
    ) -> tuple[bytes, str] | None:
        column = images.c.thumbnail if thumbnail else images.c.image
        async with self.transaction() as session:
            row = (
                await session.execute(
                    select(column, images.c.mime_type).where(
                        images.c.gallery_id == gallery_id,
                        images.c.image_id == image_id,
                    )
                )
            ).one_or_none()
        return (bytes(row[0]), str(row[1])) if row is not None else None

    async def delete(self, gallery_id: str, image_id: str) -> bool:
        async with self.transaction() as session:
            result = await session.scalar(
                delete(images)
                .where(
                    images.c.gallery_id == gallery_id,
                    images.c.image_id == image_id,
                )
                .returning(images.c.image_id)
            )
        return result is not None
