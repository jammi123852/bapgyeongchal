"""M1.1 식사 기록 확인(meal_facts): 실제 섭취 여부·시각, 실제 재료, 질문 답 — 기존 기록은 바꾸지 않는다

기존 '이 요리 했어요'·원탭 기록에는 아무 행도 만들지 않는다(섭취 여부를 임의로 확정하지 않음 → 없음 = 확인 안 됨).

Revision ID: 0023_meal_facts_m11
Revises: 0022_symptom_onset_m1
Create Date: 2026-11-27
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0023_meal_facts_m11"
down_revision: Union[str, None] = "0022_symptom_onset_m1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "meal_facts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("record_kind", sa.Text(), nullable=False),
        sa.Column("record_ref", sa.Text(), nullable=False),
        sa.Column("fact_type", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=True),
        sa.Column("time_precision", sa.Text(), nullable=True),
        sa.Column("eaten_earliest", sa.DateTime(timezone=True), nullable=True),
        sa.Column("eaten_latest", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ingredients", JSONB(), nullable=True),
        sa.Column("source", sa.Text(), server_default="direct", nullable=False),
        sa.Column("question_id", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("superseded_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("fact_type IN ('INTAKE', 'INGREDIENTS', 'MISSING', 'ASKED')", name=op.f("ck_meal_facts_fact_type_values")),
        sa.CheckConstraint("record_kind IN ('cook', 'fridge', 'meal', 'session')", name=op.f("ck_meal_facts_record_kind_values")),
        sa.CheckConstraint("status IS NULL OR status IN ('EATEN', 'PARTIAL', 'NOT_EATEN', 'UNKNOWN', 'YES', 'NO', 'DK')",
                           name=op.f("ck_meal_facts_status_values")),
        sa.CheckConstraint("time_precision IS NULL OR time_precision IN ('EXACT', 'RANGE', 'DATE', 'UNKNOWN')",
                           name=op.f("ck_meal_facts_time_precision_values")),
        sa.CheckConstraint("eaten_earliest IS NULL OR eaten_latest IS NULL OR eaten_earliest <= eaten_latest",
                           name=op.f("ck_meal_facts_eaten_order")),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_meal_facts_user_id_users"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_meal_facts")),
    )
    op.create_index("ix_meal_facts_user_ref", "meal_facts", ["user_id", "record_kind", "record_ref"])


def downgrade() -> None:
    op.drop_index("ix_meal_facts_user_ref", table_name="meal_facts")
    op.drop_table("meal_facts")
