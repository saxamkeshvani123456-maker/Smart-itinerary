import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.images.tables import metadata as metadata

saved = sa.Table(
    "saved_itineraries",
    metadata,
    sa.Column("itinerary_id", UUID(as_uuid=True), primary_key=True),
    sa.Column("owner_hash", sa.String(64), nullable=False),
    sa.Column("trip_title", sa.Text(), nullable=False),
    sa.Column("prompt_version", sa.Text(), nullable=False),
    sa.Column("original_requirements", JSONB, nullable=False),
    sa.Column("snapshot", JSONB, nullable=False),
    sa.Column("automatic_images", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
    sa.Column("schema_version", sa.Integer(), nullable=False, server_default="1"),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    ),
    sa.Column(
        "modified_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    ),
)
sa.Index(
    "ix_saved_itineraries_owner_order",
    saved.c.owner_hash,
    saved.c.created_at.desc(),
    saved.c.itinerary_id.desc(),
)

links = sa.Table(
    "saved_itinerary_galleries",
    metadata,
    sa.Column(
        "itinerary_id",
        UUID(as_uuid=True),
        sa.ForeignKey("saved_itineraries.itinerary_id", ondelete="CASCADE"),
        primary_key=True,
    ),
    sa.Column("destination_id", sa.Text(), primary_key=True),
    sa.Column("gallery_id", sa.String(36), nullable=False, unique=True),
    sa.ForeignKeyConstraint(
        ["gallery_id", "destination_id"],
        ["image_galleries.gallery_id", "image_galleries.destination_id"],
        name="fk_saved_gallery_destination",
    ),
)
