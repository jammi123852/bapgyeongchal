"""users.demo_seeded_at (시연용 예시 냉장고)

예시 재료로 채운 계정은 실제 사용 기록이 아니다. 실사용 집계(scripts/usage_summary.py)에서
빼기 위해 채운 시각을 남긴다.

Revision ID: 0018_user_demo_seeded
Revises: 0017_recipe_source_own
Create Date: 2026-11-12
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0018_user_demo_seeded"
down_revision: Union[str, None] = "0017_recipe_source_own"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("demo_seeded_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "demo_seeded_at")
