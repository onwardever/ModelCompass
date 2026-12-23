import os
from collections.abc import Generator
from pathlib import Path

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text
from testcontainers.community.mysql import MySqlContainer

from alembic import command
from app.core.config import get_settings
from app.core.database import get_engine, get_session_factory

ROOT = Path(__file__).resolve().parents[1]
API = "/model-compass/api/v1/model-profiles"
HEALTH = "/model-compass/healthz"
os.environ.setdefault("MODELCOMPASS_HEALTH_MONITOR_ENABLED", "false")


@pytest.fixture(scope="session")
def database_url() -> Generator[str]:
    configured = os.getenv("MODELCOMPASS_TEST_DATABASE_URL")
    if configured:
        os.environ["MODELCOMPASS_DATABASE_URL"] = configured
        yield configured
        return
    container = MySqlContainer(
        image="mysql:8.0",
        dbname="modelcompass_test",
        username="modelcompass_test",
        password="modelcompass_test",
    )
    os.environ["TESTCONTAINERS_RYUK_DISABLED"] = "true"
    container.start()
    url = container.get_connection_url().replace("mysql://", "mysql+pymysql://", 1)
    os.environ["MODELCOMPASS_DATABASE_URL"] = url
    try:
        yield url
    finally:
        container.stop()


@pytest.fixture(scope="session")
def migrated_database(database_url: str) -> str:
    get_settings.cache_clear()
    get_engine.cache_clear()
    get_session_factory.cache_clear()
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
    return database_url


@pytest.fixture
def client(migrated_database: str) -> Generator[TestClient]:
    from app.main import app

    with get_session_factory()() as session:
        session.execute(text("DELETE FROM model_profiles"))
        session.commit()
    with TestClient(app) as test_client:
        yield test_client


def create_profile(client: TestClient, **overrides: object) -> dict:
    payload = {
        "name": "General chat",
        "model": "example-chat",
        "model_type": "llm",
        "protocol": "openai.chat_completions",
        "connection": {
            "provider": "example",
            "base_url": "https://api.example.com/v1",
            "api_key": "sk-test",
            "auth_type": "bearer",
            "headers": {"X-Test": "true"},
            "timeout_seconds": 60,
            "max_retries": 2,
        },
        "default_params": {"temperature": 0.2},
        "capabilities": {"streaming": True},
        "metadata": {"group": "test"},
        "enabled": True,
    }
    payload.update(overrides)
    response = client.post(API, json=payload)
    assert response.status_code == 201, response.text
    return response.json()
