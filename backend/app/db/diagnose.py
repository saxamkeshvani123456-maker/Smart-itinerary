import asyncio

from pydantic import ValidationError

from app.core.config import Settings
from app.core.event_loop import database_loop_factory
from app.db.database import Database, DatabaseUnavailable


async def diagnose(settings: Settings) -> int:
    database = Database(settings)
    try:
        await database.check()
    except DatabaseUnavailable:
        print("PostgreSQL unavailable. Check the server and database configuration.")
        return 1
    finally:
        await database.aclose()
    print("PostgreSQL connected (SELECT 1).")
    return 0


def main() -> int:
    try:
        settings = Settings()
    except ValidationError:
        print("Invalid configuration. Check the database environment settings.")
        return 1
    return asyncio.run(diagnose(settings), loop_factory=database_loop_factory())


if __name__ == "__main__":
    raise SystemExit(main())
