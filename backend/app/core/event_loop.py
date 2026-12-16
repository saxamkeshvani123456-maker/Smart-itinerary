import asyncio
import sys
from collections.abc import Callable


def selector_loop() -> asyncio.AbstractEventLoop:
    """Create the selector loop required by Psycopg's async driver on Windows."""
    return asyncio.SelectorEventLoop()


def database_loop_factory() -> Callable[[], asyncio.AbstractEventLoop] | None:
    return selector_loop if sys.platform == "win32" else None


def server_loop() -> str:
    return "app.core.event_loop:selector_loop" if database_loop_factory() else "auto"
