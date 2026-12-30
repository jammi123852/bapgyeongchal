"""EXP-RECOVERY-02: 증상 경과 기록 표 symptom_observations 추가(새 표만 — 기존 표·데이터 변경 없음).

Revision ID: 0037_symptom_observations_rec02
Revises: 0036_event_seq_qa04
Create Date: 2026-12-02
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0037_symptom_observations_rec02"
down_revision: Union[str, None] = "0036_event_seq_qa04"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "symptom_observations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("symptom_log_id", sa.Uuid(), sa.ForeignKey("symptom_logs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("quick", sa.Text(), nullable=True),
        sa.Column("pain", sa.Boolean(), nullable=True),
        sa.Column("diarrhea", sa.Boolean(), nullable=True),
        sa.Column("vomiting", sa.Boolean(), nullable=True),
        sa.Column("loose_today", sa.SmallInteger(), nullable=True),
        sa.Column("appetite", sa.Boolean(), nullable=True),
        sa.Column("can_drink", sa.Boolean(), nullable=True),
        sa.Column("can_cook", sa.Boolean(), nullable=True),
        sa.Column("red_check", JSONB(), nullable=True),
        sa.Column("medical_checked", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("seq", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("clock_timestamp()")),
    )
    op.create_index("ix_symptom_observations_user_id", "symptom_observations", ["user_id"])
    op.create_index("ix_symptom_observations_log", "symptom_observations", ["symptom_log_id", "observed_at"])


def downgrade() -> None:
    op.drop_table("symptom_observations")
