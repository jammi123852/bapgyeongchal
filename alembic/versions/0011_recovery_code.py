"""users.recovery_code_hash, recovery_code_created_at (기기 옮기기 복구 코드)

기기 자동 계정은 앱을 지우거나 폰을 바꾸면 되찾을 방법이 없었다.
복구 코드(원문은 앱에 한 번만 보여줌)의 sha256 만 저장하고, 새 기기가 코드를 보내면
그 기기의 새 키를 이 계정에 연결한다.

Revision ID: 0011_recovery_code
Revises: 0010_recipe_recommendations
Create Date: 2026-09-30
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0011_recovery_code"
down_revision: Union[str, None] = "0010_recipe_recommendations"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("recovery_code_hash", sa.Text(), nullable=True))
    op.add_column("users", sa.Column("recovery_code_created_at", sa.DateTime(timezone=True), nullable=True))
    op.create_unique_constraint(op.f("uq_users_recovery_code_hash"), "users", ["recovery_code_hash"])


def downgrade() -> None:
    op.drop_constraint(op.f("uq_users_recovery_code_hash"), "users", type_="unique")
    op.drop_column("users", "recovery_code_created_at")
    op.drop_column("users", "recovery_code_hash")
