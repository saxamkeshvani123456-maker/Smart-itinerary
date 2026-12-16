"""Create PostgreSQL manual image tables."""

import sqlalchemy as sa
from alembic import op

revision = "1802_manual_images"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "image_galleries",
        sa.Column("gallery_id", sa.String(36), primary_key=True),
        sa.Column("destination_id", sa.Text(), nullable=False),
        sa.Column("itinerary_hash", sa.String(64), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.UniqueConstraint("gallery_id", "destination_id", name="uq_gallery_destination"),
    )
    op.create_table(
        "manual_images",
        sa.Column("image_id", sa.String(36), primary_key=True),
        sa.Column("gallery_id", sa.String(36), nullable=False),
        sa.Column("destination_id", sa.Text(), nullable=False),
        sa.Column("mime_type", sa.Text(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("file_size", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("image", sa.LargeBinary(), nullable=False),
        sa.Column("thumbnail", sa.LargeBinary(), nullable=False),
        sa.ForeignKeyConstraint(
            ["gallery_id", "destination_id"],
            ["image_galleries.gallery_id", "image_galleries.destination_id"],
            name="fk_image_gallery_destination",
        ),
        sa.CheckConstraint("width > 0 AND height > 0", name="ck_image_dimensions"),
        sa.CheckConstraint(
            "file_size = octet_length(image) AND file_size > 0", name="ck_image_size"
        ),
        sa.CheckConstraint("octet_length(thumbnail) > 0", name="ck_thumbnail_size"),
    )
    op.create_index("ix_manual_images_gallery_id", "manual_images", ["gallery_id"])
    op.create_table(
        "manual_image_migration",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("gallery_count", sa.Integer(), nullable=False),
        sa.Column("image_count", sa.Integer(), nullable=False),
        sa.CheckConstraint("id = 1", name="ck_manual_image_migration_singleton"),
    )


def downgrade() -> None:
    raise RuntimeError("Manual image storage migration has no destructive downgrade.")
