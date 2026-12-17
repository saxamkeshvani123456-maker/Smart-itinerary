import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from app.core.config import Settings

_CONSOLE_TAG = "console"
_FILE_TAG = "rotating_file"


def _close_handler(logger: logging.Logger, handler: logging.Handler) -> None:
    logger.removeHandler(handler)
    try:
        handler.close()
    except OSError:
        pass


def configure_logging(settings: Settings, *, propagate: bool | None = None) -> None:
    """Configure console and optional bounded rotating local file logging safely."""
    logger = logging.getLogger("smart_itinerary")
    level_name = "DEBUG" if settings.debug else settings.log_level
    logger.setLevel(level_name)
    if propagate is not None:
        logger.propagate = propagate

    formatter = logging.Formatter("%(message)s")

    has_console = any(
        getattr(h, "_smart_itinerary_tag", None) == _CONSOLE_TAG for h in logger.handlers
    )
    if not has_console:
        console = logging.StreamHandler()
        console.setFormatter(formatter)
        console._smart_itinerary_tag = _CONSOLE_TAG  # type: ignore[attr-defined]
        logger.addHandler(console)

    for handler in list(logger.handlers):
        if getattr(handler, "_smart_itinerary_tag", None) == _FILE_TAG:
            _close_handler(logger, handler)

    if not settings.log_file_path:
        return

    try:
        if "\x00" in settings.log_file_path:
            raise ValueError("Log path contains null byte.")
        target = Path(settings.log_file_path).expanduser().resolve()
        if target.exists() and target.is_dir():
            raise ValueError("Log path points to a directory.")
        target.parent.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            target,
            maxBytes=settings.log_max_bytes,
            backupCount=settings.log_backup_count,
            encoding="utf-8",
        )
        file_handler.setFormatter(formatter)
        file_handler._smart_itinerary_tag = _FILE_TAG  # type: ignore[attr-defined]
        logger.addHandler(file_handler)
        try:
            os.chmod(target, 0o600)
        except OSError:
            pass
    except (OSError, ValueError) as exc:
        print(
            "smart_itinerary logging warning: could not initialize file handler "
            f"({type(exc).__name__})",
            file=sys.stderr,
        )
