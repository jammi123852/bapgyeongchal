"""meal_logs (냉장고 밖 식사 기록), users.allergens (밥경찰 기능)

Revision ID: 0014_meal_logs
Revises: 0013_food_kind
Create Date: 2026-10-02
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID

revision: str = "0014_meal_logs"
down_revision: Union[str, None] = "0013_food_kind"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "meal_logs",
        sa.Column("id", PGUUID(as_uuid=True), nullable=False),
        sa.Column("user_id", PGUUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("eaten_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "dining_type",
            sa.Enum("DIRECT_COOK", "DINING_OUT", "UNKNOWN", name="dining_type", native_enum=False, create_constraint=True),
            server_default="UNKNOWN",
            nullable=False,
        ),
        sa.Column("features", JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("main_ingredients", JSONB(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_meal_logs_user_id_users"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_meal_logs")),
    )
    op.create_index("ix_meal_logs_user_eaten", "meal_logs", ["user_id", "eaten_at"])
    op.add_column("users", sa.Column("allergens", JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "allergens")
    op.drop_index("ix_meal_logs_user_eaten", table_name="meal_logs")
    op.drop_table("meal_logs")
