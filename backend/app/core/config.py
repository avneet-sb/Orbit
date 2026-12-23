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

    database_url: str = "postgresql+psycopg://orbit:orbit_local_dev_password@localhost:5432/orbit"
    test_database_url: str | None = None

    @property
    def effective_test_database_url(self) -> str:
        """Return explicit TEST_DATABASE_URL or derive orbit_test from database_url."""
        if self.test_database_url:
            return self.test_database_url
        base, _, _ = self.database_url.rpartition("/")
        return f"{base}/orbit_test"

    ollama_base_url: str = "http://localhost:11434"
    ollama_chat_model: str = "gemma4:12b-mlx"
    ollama_embedding_model: str = "embeddinggemma"

    sandbox_manager_url: str | None = None
    sandbox_timeout_seconds: int = 5
    sandbox_max_timeout_seconds: int = 10
    sandbox_max_io_bytes: int = 65_536

    jwt_secret_key: str = "change-me-local-dev-jwt-secret-key"
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 60
    jwt_cookie_name: str = "orbit_business_session"
    developer_jwt_cookie_name: str = "orbit_developer_session"
    jwt_cookie_secure: bool = False

    cors_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
