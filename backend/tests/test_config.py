import logging
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.logging import configure_logging


def test_environment_overrides_dotenv(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("APP_NAME=From dotenv\nAPP_PORT=8123\nAPP_DEBUG=true\n", encoding="utf-8")
    monkeypatch.delenv("APP_NAME", raising=False)
    monkeypatch.delenv("APP_DEBUG", raising=False)
    monkeypatch.setenv("APP_PORT", "8443")

    settings = Settings(_env_file=env_file)

    assert settings.name == "From dotenv"
    assert settings.port == 8443
    assert settings.debug is True


@pytest.mark.parametrize(
    ("key", "value"),
    [("APP_PORT", "65536"), ("APP_ENVIRONMENT", "unknown"), ("APP_LOG_LEVEL", "VERBOSE")],
)
def test_invalid_environment_configuration_fails_at_startup(
    monkeypatch: pytest.MonkeyPatch, key: str, value: str
) -> None:
    monkeypatch.setenv(key, value)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


@pytest.mark.parametrize("value", ["0", "301", "nan", "inf"])
def test_invalid_itinerary_deadline_is_rejected(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("ITINERARY_SHORT_TIMEOUT_SECONDS", value)
    with pytest.raises(ValidationError, match="ITINERARY_SHORT_TIMEOUT_SECONDS"):
        Settings(_env_file=None)


def test_optional_rotating_file_logging_rotates_and_handles_invalid_path(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    log_path = tmp_path / "logs" / "app.log"
    settings = Settings(
        _env_file=None,
        log_file_path=str(log_path),
        log_max_bytes=1024,
        log_backup_count=2,
    )
    try:
        configure_logging(settings)
        logger = logging.getLogger("smart_itinerary.test")
        for idx in range(40):
            logger.info('{"event":"test_rotation","seq":%d,"pad":"%s"}', idx, "x" * 60)
        assert log_path.exists()
        assert (tmp_path / "logs" / "app.log.1").exists()
        assert not (tmp_path / "logs" / "app.log.3").exists()

        # Directory path should warn to stderr without raising.
        bad = Settings(_env_file=None, log_file_path=str(tmp_path))
        configure_logging(bad)
        assert "logging warning" in capsys.readouterr().err
    finally:
        configure_logging(Settings(_env_file=None))
