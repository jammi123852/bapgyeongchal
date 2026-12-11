"""symptom_logs, users.symptom_consent_at (식후 불편감 기록, 별도 동의)

2026-10-02 사용자 결정으로 도입 (freeze 문서의 '스키마에도 만들지 않는다' 를 바꿈).
최소 수집: 고정 증상 코드 + 정도만, 자유 입력 없음. 동의 철회·삭제는 실제 DELETE.

Revision ID: 0012_symptom_logs
Revises: 0011_recovery_code
Create Date: 2026-10-02
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID

revision: str = "0012_symptom_logs"
down_revision: Union[str, None] = "0011_recovery_code"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("symptom_consent_at", sa.DateTime(timezone=True), nullable=True))
    op.create_table(
        "symptom_logs",
        sa.Column("id", PGUUID(as_uuid=True), nullable=False),
        sa.Column("user_id", PGUUID(as_uuid=True), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("symptoms", JSONB(), nullable=False),
        sa.Column("severity", sa.SmallInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("severity BETWEEN 1 AND 3", name=op.f("ck_symptom_logs_severity_range")),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_symptom_logs_user_id_users"),
                                ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_symptom_logs")),
    )
    op.create_index("ix_symptom_logs_user_occurred", "symptom_logs", ["user_id", "occurred_at"])


def downgrade() -> None:
    op.drop_index("ix_symptom_logs_user_occurred", table_name="symptom_logs")
    op.drop_table("symptom_logs")
    op.drop_column("users", "symptom_consent_at")
