import asyncio
from types import SimpleNamespace

import pytest
from uvicorn import Config

from app.core import event_loop
from app.core.config import Settings
from app.db import diagnose


@pytest.mark.parametrize("platform", ["linux", "darwin"])
def test_non_windows_loop_defaults(monkeypatch: pytest.MonkeyPatch, platform: str) -> None:
    monkeypatch.setattr(event_loop, "sys", SimpleNamespace(platform=platform))
    assert event_loop.server_loop() == "auto"
    assert event_loop.database_loop_factory() is None


def test_uvicorn_resolves_windows_selector_factory(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(event_loop, "sys", SimpleNamespace(platform="win32"))
    factory = Config("app.main:app", loop=event_loop.server_loop()).get_loop_factory()
    assert factory is not None
    loop = factory()
    try:
        assert isinstance(loop, asyncio.SelectorEventLoop)
    finally:
        loop.close()


def test_diagnostic_runs_on_windows_selector_loop(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(event_loop, "sys", SimpleNamespace(platform="win32"))

    async def check_loop(settings: Settings) -> int:
        assert isinstance(asyncio.get_running_loop(), asyncio.SelectorEventLoop)
        return 0

    monkeypatch.setattr(diagnose, "diagnose", check_loop)
    assert diagnose.main() == 0
