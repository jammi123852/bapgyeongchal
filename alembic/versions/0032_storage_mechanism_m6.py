"""M6: 구매분 보관 이력(storage_events) · 원인 구분 질문 답(mechanism_answers) · 검사로 확인된 원인(선택 기록).

storage_events: 냉장고 재고 하나의 보관 사건. 버튼 누른 시각(created_at)과 실제 시각(at_earliest~at_latest)을 따로 둔다.
  event: PURCHASE / OPEN / STORE / MOVE / THAW_START / THAW_DONE / USE_PART / COOK / DISCARD
  location: ROOM(상온) / FRIDGE(냉장) / FREEZER(냉동) / FRIDGE_THAW(냉장 해동 중) / OTHER / UNKNOWN / NULL(위치 변화 없는 사건)
  time_basis: CONFIRMED_NOW(지금 했다고 확인) / USER_GIVEN(고른 때) / PRESSED(누른 시각 이전이라는 것만 앎) / UNKNOWN
  measured_temp_c: 사용자가 직접 잰 온도(선택). 보관 장소를 실제 식품 온도로 보지 않는다.
  기존 재고에는 행을 만들지 않는다(과거 보관 이력을 지어내지 않음 — 기존 inventory_item_events 의 누른 시각만 사용).
mechanism_answers: 배 아파요 원인별 발생 조건 구분 질문의 답(건강 관련 — 불편감 동의 철회 시 삭제).
symptom_logs.lab_cause / lab_recorded_at: 사용자가 검사 결과로 확인된 원인을 직접 적은 경우만(앱이 추정하지 않음).

Revision ID: 0032_storage_mechanism_m6
Revises: 0031_episodes_guest_m5
Create Date: 2026-11-29
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0032_storage_mechanism_m6"
down_revision: Union[str, None] = "0031_episodes_guest_m5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _ts(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def upgrade() -> None:
    op.create_table(
        "storage_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("inventory_item_id", sa.Uuid(), nullable=False),
        sa.Column("event", sa.Text(), nullable=False),
        sa.Column("location", sa.Text(), nullable=True),
        _ts("at_earliest"), _ts("at_latest"),
        sa.Column("time_basis", sa.Text(), nullable=False),
        sa.Column("measured_temp_c", sa.Numeric(5, 1), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("event IN ('PURCHASE', 'OPEN', 'STORE', 'MOVE', 'THAW_START', 'THAW_DONE', 'USE_PART', 'COOK', 'DISCARD')",
                           name=op.f("ck_storage_events_event_values")),
        sa.CheckConstraint("location IS NULL OR location IN ('ROOM', 'FRIDGE', 'FREEZER', 'FRIDGE_THAW', 'OTHER', 'UNKNOWN')",
                           name=op.f("ck_storage_events_location_values")),
        sa.CheckConstraint("time_basis IN ('CONFIRMED_NOW', 'USER_GIVEN', 'PRESSED', 'UNKNOWN')", name=op.f("ck_storage_events_time_basis_values")),
        sa.CheckConstraint("at_earliest IS NULL OR at_latest IS NULL OR at_earliest <= at_latest", name=op.f("ck_storage_events_at_order")),
        sa.CheckConstraint("measured_temp_c IS NULL OR (measured_temp_c >= -40 AND measured_temp_c <= 100)", name=op.f("ck_storage_events_temp_range")),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_storage_events_user_id_users"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["inventory_item_id"], ["inventory_items.id"], name=op.f("fk_storage_events_inventory_item_id_inventory_items"),
                                ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_storage_events")),
    )
    op.create_index("ix_storage_events_item", "storage_events", ["inventory_item_id", "created_at"])
    op.create_table(
        "mechanism_answers",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("symptom_id", sa.Uuid(), nullable=False),
        sa.Column("question_id", sa.Text(), nullable=False),
        sa.Column("target_key", sa.Text(), nullable=True),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        _ts("superseded_at"),
        sa.CheckConstraint("answer IN ('YES', 'NO', 'DK', 'SKIP')", name=op.f("ck_mechanism_answers_answer_values")),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_mechanism_answers_user_id_users"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["symptom_id"], ["symptom_logs.id"], name=op.f("fk_mechanism_answers_symptom_id_symptom_logs"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_mechanism_answers")),
    )
    op.add_column("symptom_logs", sa.Column("lab_cause", sa.Text(), nullable=True))
    op.add_column("symptom_logs", _ts("lab_recorded_at"))


def downgrade() -> None:
    op.drop_column("symptom_logs", "lab_recorded_at")
    op.drop_column("symptom_logs", "lab_cause")
    op.drop_table("mechanism_answers")
    op.drop_index("ix_storage_events_item", table_name="storage_events")
    op.drop_table("storage_events")
