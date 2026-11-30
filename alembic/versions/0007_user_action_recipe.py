"""user_actions.recipe_id ('이 요리 했어요' 원탭)

요리 추천 카드에서 한 번에 기록한 소진은 어떤 레시피 때문이었는지 남긴다.
(추천 경유 소진을 집계하는 recommendation_id 와 같은 역할, 레시피 추천용)

Revision ID: 0007_user_action_recipe
Revises: 0006_recipes
Create Date: 2026-09-30
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID as PGUUID

revision: str = "0007_user_action_recipe"
down_revision: Union[str, None] = "0006_recipes"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("user_actions", sa.Column("recipe_id", PGUUID(as_uuid=True), nullable=True))
    op.create_foreign_key(
        op.f("fk_user_actions_recipe_id_recipes"), "user_actions", "recipes", ["recipe_id"], ["id"],
        ondelete="SET NULL",
    )
    op.create_index(op.f("ix_user_actions_recipe_id"), "user_actions", ["recipe_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_user_actions_recipe_id"), table_name="user_actions")
    op.drop_constraint(op.f("fk_user_actions_recipe_id_recipes"), "user_actions", type_="foreignkey")
    op.drop_column("user_actions", "recipe_id")
