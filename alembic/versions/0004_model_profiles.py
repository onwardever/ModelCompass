"""Rename model cards to model profiles and add the service namespace.

Revision ID: 0004_model_profiles
Revises: 0003_card_api_hardening
Create Date: 2026-12-22
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0004_model_profiles"
down_revision: str | None = "0003_card_api_hardening"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

INDEX_NAMES = {
    "ix_model_cards_enabled_type": "ix_model_profiles_enabled_type",
    "ix_model_cards_protocol": "ix_model_profiles_protocol",
    "ix_model_cards_model": "ix_model_profiles_model",
    "uq_model_cards_idempotency_key": "uq_model_profiles_idempotency_key",
}
CHECKS = {
    "auth_type": "auth_type IN ('bearer', 'none')",
    "timeout": "timeout_seconds BETWEEN 1 AND 600",
    "retries": "max_retries BETWEEN 0 AND 10",
    "type": "model_type IN ('llm', 'multimodal_llm', 'embedding', 'rerank', 'asr', 'tts')",
    "protocol": (
        "protocol IN ('openai.chat_completions', 'openai.responses', 'openai.embeddings', "
        "'jina.rerank', 'openai.audio_transcriptions', 'openai.audio_speech')"
    ),
    "revision": "revision >= 1",
}


def rename_objects(old_table: str, old_prefix: str, new_prefix: str, reverse: bool = False) -> None:
    indexes = list(INDEX_NAMES.items())
    if reverse:
        indexes = [(new_name, old_name) for old_name, new_name in indexes]
    for old_name, new_name in indexes:
        op.execute(f"ALTER TABLE {old_table} RENAME INDEX {old_name} TO {new_name}")
    for suffix, expression in CHECKS.items():
        op.drop_constraint(f"ck_{old_prefix}_{suffix}", old_table, type_="check")
        op.create_check_constraint(f"ck_{new_prefix}_{suffix}", old_table, expression)


def upgrade() -> None:
    op.rename_table("model_cards", "model_profiles")
    rename_objects("model_profiles", "model_cards", "model_profiles")


def downgrade() -> None:
    rename_objects("model_profiles", "model_profiles", "model_cards", reverse=True)
    op.rename_table("model_profiles", "model_cards")
