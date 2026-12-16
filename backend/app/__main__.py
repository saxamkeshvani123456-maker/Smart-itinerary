import logging

import uvicorn

from app.core.config import Settings
from app.core.event_loop import server_loop


def main() -> None:
    settings = Settings()
    logger = logging.getLogger("smart_itinerary")
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
    logger.setLevel(settings.log_level)
    logger.propagate = False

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
