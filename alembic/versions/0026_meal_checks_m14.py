"""M1.4: 같은 요청 중복 저장 방지(request_keys), 식후 상태 기록(meal_checks), 남은 음식 상태 이력의 시각 근거(time_basis)

- request_keys: 앱이 저장 버튼마다 만든 요청 키. 같은 키로 다시 오면 저장하지 않고 처음 응답을 돌려준다.
- meal_checks: '식사 후 몸은 어땠나요' 답(건강 관련 기록, 불편감 동의 필요, 동의 철회 시 삭제). 한 섭취에 여러 번 남길 수 있고 덮어쓰지 않는다.
- leftover_events.time_basis: CONFIRMED_NOW(지금 했다고 확인) / USER_GIVEN(사용자가 고른 때) / PRESSED(누른 시각 이전으로만 앎) / UNKNOWN / NULL(M1.3 이전 행)
기존 행은 바꾸지 않는다.

Revision ID: 0026_meal_checks_m14
Revises: 0025_leftovers_purpose_m13
Create Date: 2026-11-28
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0026_meal_checks_m14"
down_revision: Union[str, None] = "0025_leftovers_purpose_m13"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "request_keys",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("route", sa.Text(), nullable=False),
        sa.Column("response", JSONB(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_request_keys_user_id_users"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_request_keys")),
        sa.UniqueConstraint("user_id", "key", name=op.f("uq_request_keys_user_id")),
    )
    op.create_table(
        "meal_checks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("intake_key", sa.Text(), nullable=False),
        sa.Column("intake_name", sa.Text(), nullable=False),
        sa.Column("eaten_earliest", sa.DateTime(timezone=True), nullable=True),
        sa.Column("eaten_latest", sa.DateTime(timezone=True), nullable=True),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("symptom_id", sa.Uuid(), nullable=True),
        sa.Column("purpose", sa.Text(), nullable=False, server_default="SYMPTOM"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("state IN ('OK', 'UNCOMFORTABLE', 'DK')", name=op.f("ck_meal_checks_state_values")),
        sa.CheckConstraint("purpose = 'SYMPTOM'", name=op.f("ck_meal_checks_purpose_values")),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_meal_checks_user_id_users"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["symptom_id"], ["symptom_logs.id"], name=op.f("fk_meal_checks_symptom_id_symptom_logs"),
                                ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_meal_checks")),
    )
    op.create_index("ix_meal_checks_user_intake", "meal_checks", ["user_id", "intake_key"])
    op.add_column("leftover_events", sa.Column("time_basis", sa.Text(), nullable=True))
    op.create_check_constraint(op.f("ck_leftover_events_time_basis_values"), "leftover_events",
                               "time_basis IS NULL OR time_basis IN ('CONFIRMED_NOW', 'USER_GIVEN', 'PRESSED', 'UNKNOWN')")


def downgrade() -> None:
    op.drop_constraint(op.f("ck_leftover_events_time_basis_values"), "leftover_events", type_="check")
    op.drop_column("leftover_events", "time_basis")
    op.drop_index("ix_meal_checks_user_intake", table_name="meal_checks")
    op.drop_table("meal_checks")
    op.drop_table("request_keys")
