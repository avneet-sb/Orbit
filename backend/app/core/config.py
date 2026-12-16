from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    orbit_env: str = "development"
    orbit_app_name: str = "Orbit"
    orbit_org_name: str = "Acme Technologies"

    database_url: str = "postgresql+psycopg://orbit:orbit_local_dev_password@localhost:5433/orbit"
    test_database_url: str = "postgresql+psycopg://orbit:orbit_local_dev_password@localhost:5433/orbit_test"

    ollama_base_url: str = "http://localhost:11434"
    ollama_chat_model: str = "gemma3:4b"
    ollama_embedding_model: str = "embeddinggemma"

    cors_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
