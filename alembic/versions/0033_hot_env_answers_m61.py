"""M6.1: '특별히 더운 곳이었나요' 선택 질문 답(storage_hot_answers).

사용자에게 실제 온도를 묻지 않는다. 상온 구간이 1~2시간 사이처럼 공식 고온 기준(32.2℃ 넘는 곳 1시간)이 결과를 바꿀 수 있을 때만,
그 보관 구간 하나에 대해 '네/아니요/모르겠어요'를 선택으로 받는다. 답은 온도 값이 아니며, '네'만으로 기준 초과를 확정하지 않는다.
  target: inventory_item_id(냉장고 재고) 또는 leftover_id(남은 음식) 중 하나
  segment_key: 보관 구간 식별자(위치@시작 시각) — 답을 그 구간에만 붙인다
  superseded_at: 고쳐 답하면 이전 답에 시각을 남기고 새 행을 만든다

Revision ID: 0033_hot_env_answers_m61
Revises: 0032_storage_mechanism_m6
Create Date: 2026-11-29
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0033_hot_env_answers_m61"
down_revision: Union[str, None] = "0032_storage_mechanism_m6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "storage_hot_answers",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("inventory_item_id", sa.Uuid(), nullable=True),
        sa.Column("leftover_id", sa.Uuid(), nullable=True),
        sa.Column("segment_key", sa.Text(), nullable=False),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("superseded_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("answer IN ('YES', 'NO', 'DK')", name=op.f("ck_storage_hot_answers_answer_values")),
        sa.CheckConstraint("(inventory_item_id IS NULL) <> (leftover_id IS NULL)", name=op.f("ck_storage_hot_answers_one_target")),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_storage_hot_answers_user_id_users"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["inventory_item_id"], ["inventory_items.id"], name=op.f("fk_storage_hot_answers_inventory_item_id_inventory_items"),
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["leftover_id"], ["leftovers.id"], name=op.f("fk_storage_hot_answers_leftover_id_leftovers"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_storage_hot_answers")),
    )
    op.create_index("ix_storage_hot_answers_item", "storage_hot_answers", ["inventory_item_id"])
    op.create_index("ix_storage_hot_answers_leftover", "storage_hot_answers", ["leftover_id"])


def downgrade() -> None:
    op.drop_index("ix_storage_hot_answers_leftover", table_name="storage_hot_answers")
    op.drop_index("ix_storage_hot_answers_item", table_name="storage_hot_answers")
    op.drop_table("storage_hot_answers")
