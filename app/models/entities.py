import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, CheckConstraint, Index, String, Text, UniqueConstraint
from sqlalchemy.dialects.mysql import DATETIME, SMALLINT
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import CHAR, Integer

from app.core.database import Base
from app.core.time import utc_now


def new_uuid() -> str:
    return str(uuid.uuid4())


class ModelProfileRecord(Base):
    __tablename__ = "model_profiles"
    __table_args__ = (
        CheckConstraint("auth_type IN ('bearer', 'none')", name="ck_model_profiles_auth_type"),
        CheckConstraint("timeout_seconds BETWEEN 1 AND 600", name="ck_model_profiles_timeout"),
        CheckConstraint("max_retries BETWEEN 0 AND 10", name="ck_model_profiles_retries"),
        CheckConstraint(
            "model_type IN ('llm', 'multimodal_llm', 'embedding', 'rerank', 'asr', 'tts')",
            name="ck_model_profiles_type",
        ),
        CheckConstraint(
            "protocol IN ('openai.chat_completions', 'openai.responses', "
            "'openai.embeddings', 'jina.rerank', 'openai.audio_transcriptions', "
            "'openai.audio_speech')",
            name="ck_model_profiles_protocol",
        ),
        CheckConstraint("revision >= 1", name="ck_model_profiles_revision"),
        UniqueConstraint("idempotency_key", name="uq_model_profiles_idempotency_key"),
        Index("ix_model_profiles_enabled_type", "enabled", "model_type"),
        Index("ix_model_profiles_protocol", "protocol"),
        Index("ix_model_profiles_model", "model"),
        {"mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_bin"},
    )

    id: Mapped[str] = mapped_column(CHAR(36), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    model: Mapped[str] = mapped_column(String(255, collation="utf8mb4_bin"), nullable=False)
    model_type: Mapped[str] = mapped_column(String(32), nullable=False)
    protocol: Mapped[str] = mapped_column(String(64), nullable=False)
    endpoint: Mapped[str] = mapped_column(String(128), nullable=False)
    default_params: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    capabilities: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSON, nullable=False, default=dict
    )
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    base_url: Mapped[str] = mapped_column(String(1024), nullable=False)
    api_key: Mapped[str] = mapped_column(Text, nullable=False, default="")
    auth_type: Mapped[str] = mapped_column(String(32), nullable=False, default="bearer")
    headers: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    timeout_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    max_retries: Mapped[int] = mapped_column(SMALLINT, nullable=False, default=2)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    request_hash: Mapped[str | None] = mapped_column(CHAR(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DATETIME(fsp=6), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DATETIME(fsp=6), nullable=False, default=utc_now)
