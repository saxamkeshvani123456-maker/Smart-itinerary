"""Persist validated itinerary snapshots and gallery associations."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "1803_saved_itineraries"
down_revision = "1802_manual_images"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "saved_itineraries",
        sa.Column("itinerary_id", UUID(as_uuid=True), primary_key=True),
        sa.Column("owner_hash", sa.String(64), nullable=False),
        sa.Column("trip_title", sa.Text(), nullable=False),
        sa.Column("prompt_version", sa.Text(), nullable=False),
        sa.Column("original_requirements", JSONB(), nullable=False),
        sa.Column("snapshot", JSONB(), nullable=False),
        sa.Column(
            "automatic_images", JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")
        ),
        sa.Column("schema_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "modified_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index(
        "ix_saved_itineraries_owner_order",
        "saved_itineraries",
        ["owner_hash", sa.text("created_at DESC"), sa.text("itinerary_id DESC")],
    )
    op.create_table(
        "saved_itinerary_galleries",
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


def downgrade() -> None:
    raise RuntimeError("Saved itinerary migration has no destructive downgrade.")
