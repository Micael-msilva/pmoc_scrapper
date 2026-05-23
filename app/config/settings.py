"""Application settings loaded from environment variables."""

from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed application configuration for the PMOC engine."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    DATABASE_URL: str = Field(..., description="Async PostgreSQL connection URL.")
    LOG_LEVEL: str = Field(default="INFO", description="Application log level.")
    GOOGLE_MAPS_API_KEY: str | None = Field(
        default=None,
        description="Optional Google Maps API key.",
    )
    RULES_VERSION: str = Field(default="v1.0.0", description="Scoring rules version.")
    TARGET_CITY: str = Field(default="Foz do Iguaçu", description="Primary target city.")
    TARGET_STATE: str = Field(default="PR", description="Primary target state.")
    EXPORT_MIN_RISK_LEVEL: str = Field(default="alto", description="Minimum risk level for lead exports.")
    COLLECTION_TARGET_NEW: int = Field(default=20, description="Target number of new establishments per collection run.")
    COLLECTION_MAX_ROUNDS: int = Field(default=6, description="Maximum collector rounds per run when target is not reached.")
    PIPELINE_INTERVAL_MINUTES: int = Field(default=60, description="Interval in minutes for the continuous pipeline job.")

    @field_validator("DATABASE_URL")
    @classmethod
    def validate_database_url(cls, value: str) -> str:
        """Ensure the database URL uses the async PostgreSQL driver."""

        normalized_value = value.strip()
        if not normalized_value.startswith("postgresql+asyncpg://"):
            raise ValueError("DATABASE_URL must use the postgresql+asyncpg scheme.")
        return normalized_value

    @field_validator("COLLECTION_TARGET_NEW", "COLLECTION_MAX_ROUNDS", "PIPELINE_INTERVAL_MINUTES")
    @classmethod
    def validate_positive_ints(cls, value: int) -> int:
        """Ensure integer knobs are positive values."""

        if value < 1:
            raise ValueError("Value must be >= 1.")
        return value

    @field_validator("EXPORT_MIN_RISK_LEVEL")
    @classmethod
    def validate_export_min_risk_level(cls, value: str) -> str:
        """Accept only known risk-level thresholds for exports."""

        normalized = value.strip().lower()
        if normalized not in {"baixo", "moderado", "alto", "critico"}:
            raise ValueError("EXPORT_MIN_RISK_LEVEL must be one of: baixo, moderado, alto, critico.")
        return normalized


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached Settings instance."""

    return Settings()