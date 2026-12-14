"""inventory_items.food_kind, main_ingredients ('엄마 반찬' 같은 애매한 이름의 종류·주재료)

Revision ID: 0013_food_kind
Revises: 0012_symptom_logs
Create Date: 2026-10-02
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0013_food_kind"
down_revision: Union[str, None] = "0012_symptom_logs"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

KINDS = ("KIMCHI", "NAMUL", "STIR_FRY", "BRAISED", "SOUP", "FRIED", "OTHER")


def upgrade() -> None:
    op.add_column(
        "inventory_items",
        sa.Column("food_kind", sa.Enum(*KINDS, name="food_kind", native_enum=False, create_constraint=True),
                  nullable=True),
    )
    op.add_column("inventory_items", sa.Column("main_ingredients", JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("inventory_items", "main_ingredients")
    op.drop_column("inventory_items", "food_kind")
