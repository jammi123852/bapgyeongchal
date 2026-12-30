"""M3: 조리 과정 접촉 기록(cook_contacts) — 날재료 → 조리도구 → 다른 재료·음식 연결. 확인 상태를 칸마다 따로 둔다.

contact: CONFIRMED(같은 도구 사용 확인) / SEPARATE(따로 사용) / DK
washed: WASHED / NOT_WASHED / DK / NULL(묻지 않음) · order: SOURCE_FIRST / TARGET_FIRST / DK / NULL
불편감 분석 중 답한 기록(purpose SYMPTOM) — 동의 철회 시 삭제. 기존 행 없음.

Revision ID: 0029_cook_contacts_m3
Revises: 0028_shared_meals_m2
Create Date: 2026-11-28
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0029_cook_contacts_m3"
down_revision: Union[str, None] = "0028_shared_meals_m2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "cook_contacts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("symptom_id", sa.Uuid(), nullable=True),
        sa.Column("source_name", sa.Text(), nullable=False),
        sa.Column("source_unit_id", sa.Text(), nullable=True),
        sa.Column("source_cook_ref", sa.Text(), nullable=True),
        sa.Column("tool", sa.Text(), nullable=False),
        sa.Column("target_name", sa.Text(), nullable=False),
        sa.Column("target_cook_ref", sa.Text(), nullable=True),
        sa.Column("contact", sa.Text(), nullable=False),
        sa.Column("washed", sa.Text(), nullable=True),
        sa.Column("use_order", sa.Text(), nullable=True),
        sa.Column("purpose", sa.Text(), nullable=False, server_default="SYMPTOM"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("superseded_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("tool IN ('KNIFE', 'BOARD', 'TONGS', 'COOK_CONTAINER', 'STORE_CONTAINER', 'HAND', 'OTHER')",
                           name=op.f("ck_cook_contacts_tool_values")),
        sa.CheckConstraint("contact IN ('CONFIRMED', 'SEPARATE', 'DK')", name=op.f("ck_cook_contacts_contact_values")),
        sa.CheckConstraint("washed IS NULL OR washed IN ('WASHED', 'NOT_WASHED', 'DK')", name=op.f("ck_cook_contacts_washed_values")),
        sa.CheckConstraint("use_order IS NULL OR use_order IN ('SOURCE_FIRST', 'TARGET_FIRST', 'DK')", name=op.f("ck_cook_contacts_order_values")),
        sa.CheckConstraint("purpose = 'SYMPTOM'", name=op.f("ck_cook_contacts_purpose_values")),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_cook_contacts_user_id_users"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["symptom_id"], ["symptom_logs.id"], name=op.f("fk_cook_contacts_symptom_id_symptom_logs"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cook_contacts")),
    )
    op.create_index("ix_cook_contacts_user", "cook_contacts", ["user_id", "symptom_id"])


def downgrade() -> None:
    op.drop_index("ix_cook_contacts_user", table_name="cook_contacts")
    op.drop_table("cook_contacts")
