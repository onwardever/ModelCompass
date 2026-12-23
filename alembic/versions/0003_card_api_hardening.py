"""Add idempotent model card creation.

Revision ID: 0003_card_api_hardening
Revises: 0002_model_cards
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0003_card_api_hardening"
down_revision: str | None = "0002_model_cards"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("model_cards", sa.Column("idempotency_key", sa.String(128), nullable=True))
    op.add_column("model_cards", sa.Column("request_hash", sa.CHAR(64), nullable=True))
    op.create_unique_constraint(
        "uq_model_cards_idempotency_key", "model_cards", ["idempotency_key"]
    )


def downgrade() -> None:
    op.drop_constraint("uq_model_cards_idempotency_key", "model_cards", type_="unique")
    op.drop_column("model_cards", "request_hash")
    op.drop_column("model_cards", "idempotency_key")
