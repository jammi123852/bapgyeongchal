"""FINAL-3: 사건 기록 표의 created_at 기본값을 now() → clock_timestamp().

PostgreSQL now() 는 트랜잭션 시작 시각이라, 한 요청(트랜잭션) 안에서 여러 사건을 넣으면 같은 시각이 되고
ORDER BY created_at 순서가 정해지지 않는다(예: 남은 음식 만들 때 CREATE·STORE 사건 순서가 바뀜, 시험 간헐 실패
test_m14::test_storage_changes_keep_history_and_actual_time 의 원인). clock_timestamp() 는 같은 DB 서버 시계를 쓰되 행마다 실제 시각이다.
기존 행 값은 바꾸지 않는다(기본값만 변경).

Revision ID: 0035_event_clock_final3
Revises: 0034_demo_sessions_final1
Create Date: 2026-11-30
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0035_event_clock_final3"
down_revision: Union[str, None] = "0034_demo_sessions_final1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLES = ("leftover_events", "storage_events", "inventory_item_events", "item_uses", "meal_facts")


def upgrade() -> None:
    for t in TABLES:
        op.alter_column(t, "created_at", server_default=sa.text("clock_timestamp()"))


def downgrade() -> None:
    for t in TABLES:
        op.alter_column(t, "created_at", server_default=sa.text("now()"))
