"""user_actions.undone_at, user_actions.seq (원탭 기록 되돌리기)

행을 지우지 않고 undone_at 만 남긴다: '그때 이렇게 기록했었다' 는 사실 자체는 보존하고,
성적표·추천 지표 집계(stats.py, recommendations.py, symptom_check.py) 에서만 제외한다.

seq: '이 재고의 가장 최근 행동' 을 찾을 때 created_at(timestamptz) 만으로는 안 된다 —
같은 트랜잭션 안의 여러 행동은 now() 가 완전히 같을 수 있다(테스트에서 실제로 발생,
conftest.py "한 트랜잭션이라 now() 동일 → 이벤트 순서 단언 금지" 참고). DB 가 매기는
증가 전용 번호(IDENTITY) 로 삽입 순서를 깨지지 않게 고정한다.

Revision ID: 0016_user_action_undo
Revises: 0015_recovery_code_attempts
Create Date: 2026-10-02
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0016_user_action_undo"
down_revision: Union[str, None] = "0015_recovery_code_attempts"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("user_actions", sa.Column("undone_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "user_actions",
        sa.Column("seq", sa.BigInteger(), sa.Identity(always=False), nullable=False),
    )
    op.create_unique_constraint(op.f("uq_user_actions_seq"), "user_actions", ["seq"])


def downgrade() -> None:
    op.drop_constraint(op.f("uq_user_actions_seq"), "user_actions", type_="unique")
    op.drop_column("user_actions", "seq")
    op.drop_column("user_actions", "undone_at")
