import hashlib
import hmac
import io
import secrets
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import HttpUrl

from app.images.schemas import GalleryImage

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 40_000_000
MAX_MANUAL_IMAGES = 8


class ManualImageStore:
    def __init__(self, path: str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS image_galleries (
                gallery_id TEXT PRIMARY KEY, destination_id TEXT NOT NULL,
                itinerary_hash TEXT NOT NULL, token_hash TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS manual_images (
                image_id TEXT PRIMARY KEY,
                gallery_id TEXT NOT NULL REFERENCES image_galleries(gallery_id),
                destination_id TEXT NOT NULL,
                mime_type TEXT NOT NULL, width INTEGER NOT NULL, height INTEGER NOT NULL,
                file_size INTEGER NOT NULL, created_at TEXT NOT NULL, image BLOB NOT NULL,
                thumbnail BLOB NOT NULL)""")
            db.execute("CREATE INDEX IF NOT EXISTS manual_gallery_idx ON manual_images(gallery_id)")

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=10)
        db.execute("PRAGMA foreign_keys = ON")
        db.row_factory = sqlite3.Row
        return db

    def create_gallery(self, destination_id: str, itinerary_hash: str) -> tuple[str, str]:
        gallery_id, token = str(uuid4()), secrets.token_urlsafe(32)
        with closing(self._connect()) as db, db:
            db.execute(
                "INSERT INTO image_galleries VALUES (?, ?, ?, ?)",
                (gallery_id, destination_id, itinerary_hash, self._token_hash(token)),
            )
        return gallery_id, token

    @staticmethod
    def _token_hash(token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()

    def authorize(self, gallery_id: str, token: str) -> tuple[str, str]:
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT destination_id, itinerary_hash, token_hash FROM image_galleries "
                "WHERE gallery_id=?",
                (gallery_id,),
            ).fetchone()
        if row is None or not hmac.compare_digest(row["token_hash"], self._token_hash(token)):
            raise HTTPException(404, "Gallery not found.")
        return str(row["destination_id"]), str(row["itinerary_hash"])

    def upload(self, gallery_id: str, destination_id: str, raw: bytes) -> str:
        width, height, image, thumbnail = optimize_photo(raw)
        image_id = str(uuid4())
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            count = db.execute(
                "SELECT COUNT(*) FROM manual_images WHERE gallery_id=?", (gallery_id,)
            ).fetchone()[0]
            if count >= MAX_MANUAL_IMAGES:
                raise HTTPException(409, "This attraction already has eight uploaded photographs.")
            db.execute(
                "INSERT INTO manual_images VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    image_id,
                    gallery_id,
                    destination_id,
                    "image/jpeg",
                    width,
                    height,
                    len(image),
                    datetime.now(UTC).isoformat(),
                    image,
                    thumbnail,
                ),
            )
        return image_id

    def list(self, gallery_id: str, base_url: str) -> list[GalleryImage]:
        with closing(self._connect()) as db, db:
            rows = db.execute(
                "SELECT image_id, width, height FROM manual_images "
                "WHERE gallery_id=? ORDER BY created_at",
                (gallery_id,),
            ).fetchall()
        return [
            GalleryImage(
                source="manual",
                image_title=f"Uploaded photograph {row['image_id']}",
                image_url=HttpUrl(f"{base_url}{row['image_id']}/file"),
                thumbnail_url=HttpUrl(f"{base_url}{row['image_id']}/thumbnail"),
                width=row["width"],
                height=row["height"],
            )
            for row in rows
        ]

    def get(
        self, gallery_id: str, image_id: str, thumbnail: bool = False
    ) -> tuple[bytes, str] | None:
        with closing(self._connect()) as db, db:
            row = db.execute(
                "SELECT image, thumbnail FROM manual_images WHERE image_id=? AND gallery_id=?",
                (image_id, gallery_id),
            ).fetchone()
        return (row["thumbnail"] if thumbnail else row["image"], "image/jpeg") if row else None

    def delete(self, gallery_id: str, image_id: str) -> bool:
        with closing(self._connect()) as db, db:
            cursor = db.execute(
                "DELETE FROM manual_images WHERE image_id=? AND gallery_id=?",
                (image_id, gallery_id),
            )
        return cursor.rowcount == 1


def optimize_photo(raw: bytes) -> tuple[int, int, bytes, bytes]:
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "Photograph exceeds the 5 MB limit.")
    try:
        with Image.open(io.BytesIO(raw)) as source:
            if source.format not in {"JPEG", "PNG", "WEBP"}:
                raise HTTPException(415, "Use JPEG, PNG, or WebP images.")
            if source.width * source.height > MAX_PIXELS:
                raise HTTPException(413, "Image dimensions exceed the safe pixel limit.")
            if getattr(source, "is_animated", False):
                raise HTTPException(415, "Use a still photograph.")
            source.verify()
        with Image.open(io.BytesIO(raw)) as source:
            image = ImageOps.exif_transpose(source).convert("RGB")
            image.thumbnail((1920, 1920), Image.Resampling.LANCZOS)
            thumb = image.copy()
            thumb.thumbnail((480, 480), Image.Resampling.LANCZOS)
            main_io, thumb_io = io.BytesIO(), io.BytesIO()
            image.save(main_io, format="JPEG", quality=88, optimize=True)
            thumb.save(thumb_io, format="JPEG", quality=82, optimize=True)
    except (
        UnidentifiedImageError,
        OSError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
        SyntaxError,
        ValueError,
    ):
        raise HTTPException(422, "Image content is corrupt or unsafe.") from None
    return image.width, image.height, main_io.getvalue(), thumb_io.getvalue()
