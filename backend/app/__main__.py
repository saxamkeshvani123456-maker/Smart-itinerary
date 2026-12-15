import logging

import uvicorn

from app.core.config import Settings
from app.core.observability import logger


def main() -> None:
    settings = Settings()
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
    )


if __name__ == "__main__":
    main()
