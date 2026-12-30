"""M1.5: 구매 단위 부분 사용량(item_uses) · 남은 수량(quantity_remaining) · 실제 조리 완료 시각(cook_times) · 제품 식별 정보(바코드·제조사·제조번호)

기존 행은 바꾸지 않는다: quantity_remaining 은 NULL 로 시작(과거 사용량을 복원하지 않음), 과거 조리에 사용량 행을 만들지 않는다.

Revision ID: 0027_item_uses_m15
Revises: 0026_meal_checks_m14
Create Date: 2026-11-28
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0027_item_uses_m15"
down_revision: Union[str, None] = "0026_meal_checks_m14"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("inventory_items", sa.Column("quantity_remaining", sa.Numeric(10, 3), nullable=True))
    op.add_column("inventory_items", sa.Column("barcode", sa.Text(), nullable=True))
    op.add_column("inventory_items", sa.Column("manufacturer", sa.Text(), nullable=True))
    op.add_column("inventory_items", sa.Column("lot_no", sa.Text(), nullable=True))
    op.create_check_constraint(op.f("ck_inventory_items_quantity_remaining_nonneg"), "inventory_items",
                               "quantity_remaining IS NULL OR quantity_remaining >= 0")
    op.create_table(
        "item_uses",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("inventory_item_id", sa.Uuid(), nullable=False),
        sa.Column("user_action_id", sa.Uuid(), nullable=False),
        sa.Column("cook_ref", sa.Text(), nullable=False),
        sa.Column("mode", sa.Text(), nullable=False),
        sa.Column("amount", sa.Numeric(10, 3), nullable=True),
        sa.Column("unit", sa.Text(), nullable=True),
        sa.Column("from_recipe", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("prev_remaining", sa.Numeric(10, 3), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("mode IN ('ALL', 'AMOUNT', 'UNKNOWN')", name=op.f("ck_item_uses_mode_values")),
        sa.CheckConstraint("amount IS NULL OR amount > 0", name=op.f("ck_item_uses_amount_pos")),
        sa.CheckConstraint("(mode = 'AMOUNT') = (amount IS NOT NULL)", name=op.f("ck_item_uses_amount_mode")),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_item_uses_user_id_users"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["inventory_item_id"], ["inventory_items.id"], name=op.f("fk_item_uses_inventory_item_id_inventory_items"),
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_action_id"], ["user_actions.id"], name=op.f("fk_item_uses_user_action_id_user_actions"),
                                ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_item_uses")),
    )
    op.create_index("ix_item_uses_item", "item_uses", ["inventory_item_id"])
    op.create_index("ix_item_uses_cook", "item_uses", ["user_id", "cook_ref"])
    op.create_table(
        "cook_times",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("cook_ref", sa.Text(), nullable=False),
        sa.Column("precision", sa.Text(), nullable=False),
        sa.Column("done_earliest", sa.DateTime(timezone=True), nullable=True),
        sa.Column("done_latest", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("superseded_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("precision IN ('EXACT', 'RANGE', 'DATE', 'UNKNOWN')", name=op.f("ck_cook_times_precision_values")),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_cook_times_user_id_users"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cook_times")),
    )
    op.create_index("ix_cook_times_ref", "cook_times", ["user_id", "cook_ref"])


def downgrade() -> None:
    op.drop_index("ix_cook_times_ref", table_name="cook_times")
    op.drop_table("cook_times")
    op.drop_index("ix_item_uses_cook", table_name="item_uses")
    op.drop_index("ix_item_uses_item", table_name="item_uses")
    op.drop_table("item_uses")
    op.drop_constraint(op.f("ck_inventory_items_quantity_remaining_nonneg"), "inventory_items", type_="check")
    for c in ("lot_no", "manufacturer", "barcode", "quantity_remaining"):
        op.drop_column("inventory_items", c)
