"""FINAL-1: 데모 모드 세션 격리(users.demo_session_id · demo_scenario · demo_role).

데모 체험 계정은 '데모 세션' 하나에 묶인다. 체험자 본인(OWNER)과 그 세션 안의 가상 이웃(NEIGHBOR)만 같은 demo_session_id 를 갖는다.
이웃 나눔 목록·게시물·이웃 프로필은 같은 데모 세션 안에서만 보이고, 일반 계정(demo_session_id 없음)에는 데모 계정이 보이지 않는다.
기존 '예시 냉장고'(demo_seeded_at 만 있음) 계정은 그대로 일반 범위다.

Revision ID: 0034_demo_sessions_final1
Revises: 0033_hot_env_answers_m61
Create Date: 2026-11-29
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0034_demo_sessions_final1"
down_revision: Union[str, None] = "0033_hot_env_answers_m61"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("demo_session_id", sa.Uuid(), nullable=True))
    op.add_column("users", sa.Column("demo_scenario", sa.String(40), nullable=True))
    op.add_column("users", sa.Column("demo_role", sa.String(10), nullable=True))
    op.create_index("ix_users_demo_session_id", "users", ["demo_session_id"])


def downgrade() -> None:
    op.drop_index("ix_users_demo_session_id", table_name="users")
    op.drop_column("users", "demo_role")
    op.drop_column("users", "demo_scenario")
    op.drop_column("users", "demo_session_id")
