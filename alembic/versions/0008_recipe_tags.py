"""recipes.tags (요리 분류 칩: 국·탕·찌개 / 조림 / 볶음 …)

재료 양(ingredients[].amount)은 JSONB 안에 들어가므로 스키마 변경이 없다 (재적재로 채움).

Revision ID: 0008_recipe_tags
Revises: 0007_user_action_recipe
Create Date: 2026-09-30
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0008_recipe_tags"
down_revision: Union[str, None] = "0007_user_action_recipe"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("recipes", sa.Column("tags", JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False))


def downgrade() -> None:
    op.drop_column("recipes", "tags")
