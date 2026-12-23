"""Initial configuration schema.

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import mysql

from alembic import op

revision: str = "0001_initial"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "connections",
        sa.Column("id", sa.CHAR(36), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("provider", sa.String(64), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("base_url", sa.String(1024), nullable=False),
        sa.Column("api_key", sa.Text(), nullable=False),
        sa.Column("auth_type", sa.String(32), nullable=False),
        sa.Column("headers", sa.JSON(), nullable=False),
        sa.Column("timeout_seconds", sa.Integer(), nullable=False),
        sa.Column("max_retries", mysql.SMALLINT(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_connections"),
        sa.CheckConstraint("auth_type IN ('bearer', 'none')", name="ck_connections_auth_type"),
        sa.CheckConstraint("timeout_seconds BETWEEN 1 AND 600", name="ck_connections_timeout"),
        sa.CheckConstraint("max_retries BETWEEN 0 AND 10", name="ck_connections_retries"),
        mysql_charset="utf8mb4",
        mysql_collate="utf8mb4_bin",
    )
    op.create_index("ix_connections_enabled", "connections", ["enabled"])
    op.create_table(
        "model_configs",
        sa.Column("id", sa.CHAR(36), nullable=False),
        sa.Column("connection_id", sa.CHAR(36), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("model", sa.String(255, collation="utf8mb4_bin"), nullable=False),
        sa.Column("model_type", sa.String(32), nullable=False),
        sa.Column("protocol", sa.String(64), nullable=False),
        sa.Column("endpoint", sa.String(128), nullable=False),
        sa.Column("default_params", sa.JSON(), nullable=False),
        sa.Column("capabilities", sa.JSON(), nullable=False),
        sa.Column("metadata", sa.JSON(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.ForeignKeyConstraint(
            ["connection_id"],
            ["connections.id"],
            name="fk_model_configs_connection",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_model_configs"),
        sa.UniqueConstraint(
            "connection_id",
            "model",
            "protocol",
            name="uq_model_configs_connection_model_protocol",
        ),
        sa.CheckConstraint(
            "model_type IN ('llm', 'multimodal_llm', 'embedding', 'rerank', 'asr', 'tts')",
            name="ck_model_configs_type",
        ),
        sa.CheckConstraint(
            "protocol IN ('openai.chat_completions', 'openai.responses', "
            "'openai.embeddings', 'jina.rerank', 'openai.audio_transcriptions', "
            "'openai.audio_speech')",
            name="ck_model_configs_protocol",
        ),
        mysql_charset="utf8mb4",
        mysql_collate="utf8mb4_bin",
    )
    op.create_index("ix_model_configs_enabled_type", "model_configs", ["enabled", "model_type"])
    op.create_index("ix_model_configs_protocol", "model_configs", ["protocol"])


def downgrade() -> None:
    op.drop_index("ix_model_configs_protocol", table_name="model_configs")
    op.drop_index("ix_model_configs_enabled_type", table_name="model_configs")
    op.drop_table("model_configs")
    op.drop_index("ix_connections_enabled", table_name="connections")
    op.drop_table("connections")
