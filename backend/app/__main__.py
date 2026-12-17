import uvicorn

from app.core.config import Settings
from app.core.event_loop import server_loop
from app.core.logging import configure_logging


def main() -> None:
    settings = Settings()
    configure_logging(settings, propagate=False)

    # Use the import string so Uvicorn can locate the app by its public entry point.
    uvicorn.run(
        "app.main:app",
        host=settings.host,
        port=settings.port,
        log_level="debug" if settings.debug else settings.log_level.lower(),
        access_log=False,
        loop=server_loop(),
    )


if __name__ == "__main__":
    main()
