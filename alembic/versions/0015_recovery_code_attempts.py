"""recovery_code_attempts (복구 코드 brute-force 제한)

/auth/recover 는 틀린 코드를 몇 번이든 시도할 수 있었다(§8-2). 클라이언트(IP)별로
15분 안에 실패 시도를 남겨 두고, 5번 넘으면 429 로 막는다. 원문 코드는 저장하지 않는다
(시도한 코드 값 자체를 남기지 않고 '실패했다'는 사실과 시각만 남긴다).
성공한 시도는 남기지 않는다 — 다른 사람의 실패가 내 성공을 막지 않게, 그리고
성공 직후엔 더 막을 이유가 없어서다.

Revision ID: 0015_recovery_code_attempts
Revises: 0014_meal_logs
Create Date: 2026-10-02
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID as PGUUID

revision: str = "0015_recovery_code_attempts"
down_revision: Union[str, None] = "0014_meal_logs"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "recovery_code_attempts",
        sa.Column("id", PGUUID(as_uuid=True), nullable=False),
        # 요청 클라이언트 식별자 (IP). 로그인이 없는 엔드포인트라 사용자로 묶을 수 없다.
        sa.Column("client_key", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_recovery_code_attempts")),
    )
    op.create_index(
        "ix_recovery_code_attempts_client_created", "recovery_code_attempts", ["client_key", "created_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_recovery_code_attempts_client_created", table_name="recovery_code_attempts")
    op.drop_table("recovery_code_attempts")
