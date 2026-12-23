"""recipes.source 에 OWN 추가 (밥경찰 자체 레시피, data/own_recipes/*.json → scripts/import_recipes_own.py)

enum 은 native_enum=False(VARCHAR + CHECK, app/db/base.py enum_column). 값 추가는
CHECK 제약을 지우고 새 값 포함해 다시 거는 것으로 충분하다(ALTER TYPE 불필요).
ck_recipes_recipe_source 는 §10-21 "alembic check 오탐 10건"에 포함되는 enum CHECK 중 하나다.

Revision ID: 0017_recipe_source_own
Revises: 0016_user_action_undo
Create Date: 2026-10-03
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0017_recipe_source_own"
down_revision: Union[str, None] = "0016_user_action_undo"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

OLD_VALUES = "'FOODSAFETY', 'YOUTUBE'"
NEW_VALUES = "'FOODSAFETY', 'YOUTUBE', 'OWN'"


def upgrade() -> None:
    op.drop_constraint(op.f("ck_recipes_recipe_source"), "recipes", type_="check")
    op.create_check_constraint(op.f("ck_recipes_recipe_source"), "recipes", f"(source)::text = ANY (ARRAY[{NEW_VALUES}])")


def downgrade() -> None:
    # 내려받을 때 OWN 행이 남아 있으면 CHECK 위반이 난다 — 먼저 recipes WHERE source='OWN' 을 지워야 한다.
    op.drop_constraint(op.f("ck_recipes_recipe_source"), "recipes", type_="check")
    op.create_check_constraint(op.f("ck_recipes_recipe_source"), "recipes", f"(source)::text = ANY (ARRAY[{OLD_VALUES}])")
