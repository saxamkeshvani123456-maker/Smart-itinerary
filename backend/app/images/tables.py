from sqlalchemy import (
    CheckConstraint,
    Column,
    ForeignKeyConstraint,
    Integer,
    LargeBinary,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
)

metadata = MetaData()

galleries = Table(
    "image_galleries",
    metadata,
    Column("gallery_id", String(36), primary_key=True),
    Column("destination_id", Text, nullable=False),
    Column("itinerary_hash", String(64), nullable=False),
    Column("token_hash", String(64), nullable=False),
    UniqueConstraint("gallery_id", "destination_id", name="uq_gallery_destination"),
)

images = Table(
    "manual_images",
    metadata,
    Column("image_id", String(36), primary_key=True),
    Column("gallery_id", String(36), nullable=False, index=True),
    Column("destination_id", Text, nullable=False),
    Column("mime_type", Text, nullable=False),
    Column("width", Integer, nullable=False),
    Column("height", Integer, nullable=False),
    Column("file_size", Integer, nullable=False),
    # Preserve the existing UTC ISO-8601 representation exactly.
    Column("created_at", Text, nullable=False),
    Column("image", LargeBinary, nullable=False),
    Column("thumbnail", LargeBinary, nullable=False),
    ForeignKeyConstraint(
        ["gallery_id", "destination_id"],
        ["image_galleries.gallery_id", "image_galleries.destination_id"],
        name="fk_image_gallery_destination",
    ),
    CheckConstraint("width > 0 AND height > 0", name="ck_image_dimensions"),
    CheckConstraint("file_size = octet_length(image) AND file_size > 0", name="ck_image_size"),
    CheckConstraint("octet_length(thumbnail) > 0", name="ck_thumbnail_size"),
)

verification = Table(
    "manual_image_migration",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=False),
    Column("gallery_count", Integer, nullable=False),
    Column("image_count", Integer, nullable=False),
    CheckConstraint("id = 1", name="ck_manual_image_migration_singleton"),
)
