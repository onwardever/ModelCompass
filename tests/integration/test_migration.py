import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from alembic.config import Config
from sqlalchemy import text

from alembic import command
from app.core.database import get_session_factory

ROOT = Path(__file__).resolve().parents[2]


def test_legacy_data_migrates_to_self_contained_cards(migrated_database: str) -> None:
    config = Config(str(ROOT / "alembic.ini"))
    command.downgrade(config, "0001_initial")
    connection_id = str(uuid4())
    card_id = str(uuid4())
    now = datetime.now(UTC).replace(tzinfo=None)
    try:
        with get_session_factory()() as session:
            session.execute(
                text(
                    "INSERT INTO connections (id, name, provider, description, base_url, "
                    "api_key, auth_type, headers, timeout_seconds, max_retries, enabled, "
                    "created_at, updated_at) VALUES (:id, :name, :provider, NULL, :base_url, "
                    ":api_key, 'bearer', :headers, 60, 2, FALSE, :created_at, :updated_at)"
                ),
                {
                    "id": connection_id,
                    "name": "Legacy connection",
                    "provider": "legacy",
                    "base_url": "https://legacy.example.com/v1",
                    "api_key": "sk-legacy",
                    "headers": json.dumps({}),
                    "created_at": now,
                    "updated_at": now,
                },
            )
            session.execute(
                text(
                    "INSERT INTO model_configs (id, connection_id, name, model, model_type, "
                    "protocol, endpoint, default_params, capabilities, metadata, description, "
                    "enabled, created_at, updated_at) VALUES (:id, :connection_id, 'Legacy card', "
                    "'legacy-model', 'llm', 'openai.chat_completions', '/chat/completions', "
                    "'{}', '{}', '{}', NULL, TRUE, :created_at, :updated_at)"
                ),
                {
                    "id": card_id,
                    "connection_id": connection_id,
                    "created_at": now,
                    "updated_at": now,
                },
            )
            session.commit()

        command.upgrade(config, "head")
        with get_session_factory()() as session:
            row = (
                session.execute(
                    text("SELECT * FROM model_profiles WHERE id = :id"), {"id": card_id}
                )
                .mappings()
                .one()
            )
            assert row["name"] == "Legacy card"
            assert row["provider"] == "legacy"
            assert row["api_key"] == "sk-legacy"
            assert row["revision"] == 1
            assert row["enabled"] == 0
            health = (
                session.execute(
                    text("SELECT * FROM model_profile_health WHERE profile_id = :id"),
                    {"id": card_id},
                )
                .mappings()
                .one()
            )
            assert health["monitor_enabled"] == 0
            assert health["status"] == "unknown"
            assert health["interval_seconds"] == 300

        command.downgrade(config, "0001_initial")
        with get_session_factory()() as session:
            restored = session.execute(
                text("SELECT id FROM model_configs WHERE id = :id"), {"id": card_id}
            ).one()
            assert restored[0] == card_id
        command.upgrade(config, "head")
    finally:
        command.upgrade(config, "head")
