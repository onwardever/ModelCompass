from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="MODELCOMPASS_",
        env_file=".env",
        extra="ignore",
    )

    host: str = "127.0.0.1"
    port: int = 8000
    database_url: str
    log_level: str = "INFO"
    cors_origins: list[str] = []
    health_monitor_enabled: bool = True
    health_monitor_concurrency: int = 4
    health_monitor_poll_seconds: int = 5


@lru_cache
def get_settings() -> Settings:
    return Settings()
