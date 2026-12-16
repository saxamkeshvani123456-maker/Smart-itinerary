from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Environment = Literal["development", "test", "production"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="APP_",
        env_file=Path(__file__).resolve().parents[2] / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
        str_strip_whitespace=True,
    )

    name: str = Field(default="Smart Itinerary API", min_length=1)
    version: str = Field(default="0.1.0", min_length=1)
    environment: Environment = "development"
    host: str = Field(default="127.0.0.1", min_length=1)
    port: int = Field(default=8000, ge=1, le=65535)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    debug: bool = False
    image_database_path: str = Field(
        default="data/manual-images.sqlite3", validation_alias="IMAGE_DATABASE_PATH"
    )

    image_storage_backend: Literal["sqlite", "postgresql"] = Field(
        default="sqlite", validation_alias="IMAGE_STORAGE_BACKEND"
    )

    db_host: str = Field(default="localhost", min_length=1, validation_alias="DB_HOST")
    db_port: int = Field(default=5432, ge=1, le=65535, validation_alias="DB_PORT")
    db_name: str = Field(default="smart_itinerary", min_length=1, validation_alias="DB_NAME")
    db_user: str = Field(default="smart_itinerary_user", min_length=1, validation_alias="DB_USER")
    db_password: SecretStr = Field(
        default=SecretStr(""), validation_alias="DB_PASSWORD", repr=False, exclude=True
    )

    @field_validator("db_password", mode="before")
    @classmethod
    def preserve_database_password(cls, value: object) -> object:
        return SecretStr(value) if isinstance(value, str) else value

    gemini_api_key: SecretStr | None = Field(
        default=None, validation_alias="GEMINI_API_KEY", repr=False, exclude=True
    )
    gemini_model: str = Field(default="gemini-3.5-flash-lite", validation_alias="GEMINI_MODEL")
    gemini_thinking_level: Literal["LOW"] | None = Field(
        default=None, validation_alias="GEMINI_THINKING_LEVEL"
    )

    @field_validator("gemini_thinking_level", mode="before")
    @classmethod
    def normalize_thinking_level(cls, value: object) -> object:
        return (value.strip().upper() or None) if isinstance(value, str) else value

    gemini_timeout_seconds: float = Field(
        default=20, gt=0, le=120, validation_alias="GEMINI_TIMEOUT_SECONDS"
    )
    gemini_max_retries: int = Field(default=2, ge=0, le=5, validation_alias="GEMINI_MAX_RETRIES")
    gemini_max_output_tokens: int = Field(
        default=512, ge=1, le=65536, validation_alias="GEMINI_MAX_OUTPUT_TOKENS"
    )

    @field_validator("gemini_api_key", mode="before")
    @classmethod
    def normalize_gemini_key(cls, value: object) -> object:
        return (value.strip() or None) if isinstance(value, str) else value
