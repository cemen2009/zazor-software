from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    environment: Literal["local", "test", "prod"] = Field(validation_alias="ENV")
    database_url: str = Field(validation_alias="DATABASE_URL")
    database_url_direct: str | None = Field(default=None, validation_alias="DATABASE_URL_DIRECT")
    jwt_secret: SecretStr = Field(validation_alias="JWT_SECRET")
    access_ttl_min: int = Field(default=15, ge=1, validation_alias="ACCESS_TTL_MIN")
    refresh_ttl_days: int = Field(default=14, ge=1, validation_alias="REFRESH_TTL_DAYS")
    cookie_secure: bool | None = Field(default=None, validation_alias="COOKIE_SECURE")
    registration_enabled: bool = Field(default=True, validation_alias="REGISTRATION_ENABLED")
    superadmin_email: str | None = Field(default=None, validation_alias="SUPERADMIN_EMAIL")
    superadmin_password: SecretStr | None = Field(
        default=None,
        validation_alias="SUPERADMIN_PASSWORD",
    )
    seed_demo_data: bool = Field(default=False, validation_alias="SEED_DEMO_DATA")
    default_timezone: str = Field(default="Europe/Kyiv", validation_alias="DEFAULT_TIMEZONE")
    log_level: str = Field(default="INFO", validation_alias="LOG_LEVEL")
    static_dir: Path = Field(default=Path("/app/static"), validation_alias="STATIC_DIR")

    @field_validator("jwt_secret")
    @classmethod
    def require_32_secret_bytes(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value().encode("utf-8")) < 32:
            raise ValueError("JWT_SECRET must contain at least 32 bytes")
        return value

    @model_validator(mode="after")
    def validate_production_settings(self) -> "Settings":
        if self.environment == "prod":
            required = {
                "DATABASE_URL_DIRECT": self.database_url_direct,
                "SUPERADMIN_EMAIL": self.superadmin_email,
                "SUPERADMIN_PASSWORD": self.superadmin_password,
            }
            missing = [name for name, value in required.items() if not value]
            if missing:
                raise ValueError(f"Required in prod: {', '.join(missing)}")
        return self

    @property
    def secure_cookies(self) -> bool:
        if self.cookie_secure is not None:
            return self.cookie_secure
        return self.environment == "prod"
