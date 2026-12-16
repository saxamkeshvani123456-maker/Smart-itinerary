import argparse
import json
import sqlite3
from collections import Counter
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import Connection, Table, create_engine, func, insert, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.pool import NullPool

from app.core.config import Settings
from app.db.database import CONNECT_TIMEOUT_SECONDS, database_url
from app.images.manual import MAX_MANUAL_IMAGES
from app.images.tables import galleries, images, verification

BLOB_COLUMNS = {"image", "thumbnail"}


class MigrationError(Exception):
    """Only fixed, safe messages may be used for migration errors."""


def verify_row(source: sqlite3.Row, target: dict[str, object]) -> None:
    for field in source.keys():
        if field in BLOB_COLUMNS:
            if sha256(source[field]).digest() != sha256(bytes_value(target[field])).digest():
                raise MigrationError("Photograph or thumbnail checksum conflict.")
        elif source[field] != target[field]:
            raise MigrationError("Existing record metadata conflict.")


def bytes_value(value: object) -> bytes:
    if not isinstance(value, bytes):
        raise MigrationError("Invalid image binary data.")
    return value


def validate_source(source: sqlite3.Connection) -> None:
    destinations = {}
    for row in source.execute("SELECT * FROM image_galleries"):
        if str(UUID(row["gallery_id"])) != row["gallery_id"]:
            raise MigrationError("Invalid source gallery identifier.")
        if any(len(row[key]) != 64 for key in ("token_hash", "itinerary_hash")):
            raise MigrationError("Invalid source gallery metadata.")
        destinations[row["gallery_id"]] = row["destination_id"]

    counts: Counter[str] = Counter()
    for row in source.execute("SELECT * FROM manual_images"):
        gallery_id = row["gallery_id"]
        counts[gallery_id] += 1
        if (
            str(UUID(row["image_id"])) != row["image_id"]
            or destinations.get(gallery_id) != row["destination_id"]
            or row["mime_type"] != "image/jpeg"
            or min(row["width"], row["height"]) <= 0
            or len(bytes_value(row["image"])) != row["file_size"]
            or not row["file_size"]
            or not bytes_value(row["thumbnail"])
            or counts[gallery_id] > MAX_MANUAL_IMAGES
        ):
            raise MigrationError("Invalid source photograph or gallery association.")


def transfer_table(
    source: sqlite3.Connection,
    target: Connection,
    table: Table,
    *,
    allow_insert: bool,
    dry_run: bool,
) -> tuple[int, int]:
    key = table.primary_key.columns.values()[0]
    source_count = source.execute(f"SELECT count(*) FROM {table.name}").fetchone()[0]
    processed = missing = 0
    seen: set[str] = set()
    for row in source.execute(f"SELECT * FROM {table.name}"):
        # The table names come from fixed SQLAlchemy metadata.
        identifier = row[key.name]
        if identifier in seen:
            raise MigrationError("Duplicate source identifier.")
        seen.add(identifier)
        query = select(table).where(key == identifier)
        existing = target.execute(query).mappings().one_or_none()
        if existing is None:
            if not allow_insert:
                raise MigrationError("A previously verified source record is missing.")
            missing += 1
            if dry_run:
                processed += 1
                continue
            target.execute(insert(table).values(dict(row)))
            existing = target.execute(query).mappings().one()
        verify_row(row, dict(existing))
        processed += 1
    if processed != source_count:
        raise MigrationError("Record count verification failed.")
    return processed, missing


def migrate(source_path: Path, target: Connection, *, dry_run: bool) -> dict[str, int | bool]:
    """Use one caller-managed PostgreSQL transaction for locks, verification and writes."""
    if any(Path(f"{source_path}{suffix}").exists() for suffix in ("-wal", "-journal", "-shm")):
        raise MigrationError("Use a quiescent SQLite backup without journal or WAL sidecars.")
    uri = source_path.resolve().as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as source:
        source.row_factory = sqlite3.Row
        source.execute("PRAGMA query_only = ON")
        source.execute("BEGIN")
        validate_source(source)
        target.execute(text("SET LOCAL lock_timeout = '5s'"))
        target.execute(text("SET LOCAL statement_timeout = '30s'"))
        target.execute(
            text(
                "LOCK TABLE image_galleries, manual_images, manual_image_migration "
                "IN SHARE ROW EXCLUSIVE MODE"
            )
        )
        previous = target.execute(select(verification)).mappings().one_or_none()
        already_verified = previous is not None
        report: dict[str, int | bool] = {
            "dry_run": dry_run,
            "previously_verified": already_verified,
        }
        counts = {}
        for name, table in (("galleries", galleries), ("images", images)):
            before = target.execute(select(func.count()).select_from(table)).scalar_one()
            processed, missing = transfer_table(
                source,
                target,
                table,
                allow_insert=not already_verified,
                dry_run=dry_run,
            )
            if not already_verified and before + missing != processed:
                raise MigrationError("Target contains records outside the SQLite source.")
            count_field = "gallery_count" if name == "galleries" else "image_count"
            if previous is not None and previous[count_field] != processed:
                raise MigrationError("Source counts differ from the verified migration.")
            counts[name] = processed
            report[name] = processed
            report[f"{name}_to_insert" if dry_run else f"{name}_inserted"] = missing
        if not dry_run and not already_verified:
            for name, table in (("galleries", galleries), ("images", images)):
                if target.scalar(select(func.count()).select_from(table)) != counts[name]:
                    raise MigrationError("Target record count verification failed.")
            target.execute(
                insert(verification).values(
                    id=1,
                    gallery_count=counts["galleries"],
                    image_count=counts["images"],
                )
            )
        return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify and import a read-only SQLite snapshot.")
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    try:
        engine = create_engine(
            database_url(Settings()),
            poolclass=NullPool,
            hide_parameters=True,
            connect_args={"connect_timeout": CONNECT_TIMEOUT_SECONDS},
        )
        try:
            with engine.begin() as target:
                report = migrate(args.source, target, dry_run=args.dry_run)
        finally:
            engine.dispose()
    except MigrationError as exc:
        print(f"Migration failed. {exc}")
        return 1
    except (ValidationError, SQLAlchemyError, sqlite3.Error, OSError, ValueError, TypeError):
        print("Migration failed. Check the source, PostgreSQL configuration and Alembic revision.")
        return 1
    print(json.dumps(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
