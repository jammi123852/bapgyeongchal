"""M1.3 편의성: '아직 안 먹음'(NOT_YET) 섭취 상태, 기록 목적(purpose) 구분, 남은 음식(leftovers)·상태 이력(leftover_events)

기존 행은 바꾸지 않는다: meal_facts.purpose NULL = 목적 미기록(동의 철회 시 예전처럼 삭제), meal_logs.purpose NULL = 기존 식사 기록(유지).
기존 조리 기록에 남은 음식·섭취 상태를 만들어 넣지 않는다.

Revision ID: 0025_leftovers_purpose_m13
Revises: 0024_meal_history_m12
Create Date: 2026-11-28
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0025_leftovers_purpose_m13"
down_revision: Union[str, None] = "0024_meal_history_m12"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

OLD_STATUS = ("status IS NULL OR status IN ('EATEN', 'PARTIAL', 'NOT_EATEN', 'UNKNOWN', 'YES', 'NO', 'DK', "
              "'COMPLETE', 'HAS_MORE', 'PARTIAL_MEMORY', 'LATER', 'SKIP')")
NEW_STATUS = ("status IS NULL OR status IN ('EATEN', 'PARTIAL', 'NOT_EATEN', 'UNKNOWN', 'NOT_YET', 'YES', 'NO', 'DK', "
              "'COMPLETE', 'HAS_MORE', 'PARTIAL_MEMORY', 'LATER', 'SKIP')")
PURPOSE = "purpose IS NULL OR purpose IN ('GENERAL', 'SYMPTOM')"


def upgrade() -> None:
    op.drop_constraint(op.f("ck_meal_facts_status_values"), "meal_facts", type_="check")
    op.create_check_constraint(op.f("ck_meal_facts_status_values"), "meal_facts", NEW_STATUS)
    op.add_column("meal_facts", sa.Column("purpose", sa.Text(), nullable=True))
    op.create_check_constraint(op.f("ck_meal_facts_purpose_values"), "meal_facts", PURPOSE)
    op.add_column("meal_logs", sa.Column("purpose", sa.Text(), nullable=True))
    op.create_check_constraint(op.f("ck_meal_logs_purpose_values"), "meal_logs", PURPOSE)
    op.create_table(
        "leftovers",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("cook_ref", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("cooked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("scope", sa.Text(), nullable=True),
        sa.Column("amount", sa.Text(), nullable=True),
        sa.Column("amount_note", sa.Text(), nullable=True),
        sa.Column("storage", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False, server_default="STORED"),
        sa.Column("stored_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("scope IS NULL OR scope IN ('MY_PORTION', 'WHOLE', 'UNKNOWN')", name=op.f("ck_leftovers_scope_values")),
        sa.CheckConstraint("amount IS NULL OR amount IN ('LITTLE', 'HALF', 'LOTS', 'UNKNOWN')", name=op.f("ck_leftovers_amount_values")),
        sa.CheckConstraint("storage IS NULL OR storage IN ('FRIDGE', 'FREEZER', 'ROOM', 'UNKNOWN')", name=op.f("ck_leftovers_storage_values")),
        sa.CheckConstraint("status IN ('STORED', 'FINISHED', 'DISCARDED', 'OTHERS_ATE', 'UNKNOWN')", name=op.f("ck_leftovers_status_values")),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_leftovers_user_id_users"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_leftovers")),
    )
    op.create_index("ix_leftovers_user_status", "leftovers", ["user_id", "status"])
    op.create_table(
        "leftover_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("leftover_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("event", sa.Text(), nullable=False),
        sa.Column("storage", sa.Text(), nullable=True),
        sa.Column("at_earliest", sa.DateTime(timezone=True), nullable=True),
        sa.Column("at_latest", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reheated", sa.Text(), nullable=True),
        sa.Column("intake_fact_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("event IN ('CREATE', 'STORE', 'EAT', 'EAT_PARTIAL', 'DISCARD', 'OTHERS_ATE', 'EDIT')",
                           name=op.f("ck_leftover_events_event_values")),
        sa.CheckConstraint("reheated IS NULL OR reheated IN ('YES', 'NO', 'DK')", name=op.f("ck_leftover_events_reheated_values")),
        sa.ForeignKeyConstraint(["leftover_id"], ["leftovers.id"], name=op.f("fk_leftover_events_leftover_id_leftovers"),
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_leftover_events_user_id_users"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_leftover_events")),
    )


def downgrade() -> None:
    op.drop_table("leftover_events")
    op.drop_index("ix_leftovers_user_status", table_name="leftovers")
    op.drop_table("leftovers")
    op.drop_constraint(op.f("ck_meal_logs_purpose_values"), "meal_logs", type_="check")
    op.drop_column("meal_logs", "purpose")
    op.drop_constraint(op.f("ck_meal_facts_purpose_values"), "meal_facts", type_="check")
    op.drop_column("meal_facts", "purpose")
    op.execute("DELETE FROM meal_facts WHERE status = 'NOT_YET'")
    op.drop_constraint(op.f("ck_meal_facts_status_values"), "meal_facts", type_="check")
    op.create_check_constraint(op.f("ck_meal_facts_status_values"), "meal_facts", OLD_STATUS)
