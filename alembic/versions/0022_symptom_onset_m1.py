"""M1 식후 불편감: 증상 시작 시각의 정확도·구간, 1~5단계 강도, 없었던 증상, 음식 외 요인(선택)

기존 기록은 그대로 읽힌다: severity_scale 기본 3(옛 1~3단계), onset_precision NULL = 옛 기록(정확도 미기록).

Revision ID: 0022_symptom_onset_m1
Revises: 0021_share_weight_allergens
Create Date: 2026-11-27
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0022_symptom_onset_m1"
down_revision: Union[str, None] = "0021_share_weight_allergens"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("symptom_logs", sa.Column("severity_scale", sa.SmallInteger(), server_default="3", nullable=False))
    op.drop_constraint(op.f("ck_symptom_logs_severity_range"), "symptom_logs", type_="check")
    op.create_check_constraint(
        op.f("ck_symptom_logs_severity_range"), "symptom_logs",
        "severity_scale IN (3, 5) AND severity >= 1 AND severity <= severity_scale",
    )
    op.add_column("symptom_logs", sa.Column("onset_precision", sa.Text(), nullable=True))
    op.create_check_constraint(
        op.f("ck_symptom_logs_onset_precision_values"), "symptom_logs",
        "onset_precision IS NULL OR onset_precision IN ('EXACT', 'APPROX', 'UNKNOWN')",
    )
    op.add_column("symptom_logs", sa.Column("onset_earliest", sa.DateTime(timezone=True), nullable=True))
    op.add_column("symptom_logs", sa.Column("onset_latest", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(
        op.f("ck_symptom_logs_onset_order"), "symptom_logs",
        "onset_earliest IS NULL OR onset_latest IS NULL OR onset_earliest <= onset_latest",
    )
    op.add_column("symptom_logs", sa.Column("absent_symptoms", JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False))
    op.add_column("symptom_logs", sa.Column("contact_with_sick", sa.Text(), nullable=True))
    op.create_check_constraint(
        op.f("ck_symptom_logs_contact_values"), "symptom_logs",
        "contact_with_sick IS NULL OR contact_with_sick IN ('YES', 'NO', 'UNKNOWN')",
    )
    op.add_column("symptom_logs", sa.Column("ongoing", sa.Boolean(), nullable=True))
    op.add_column("symptom_logs", sa.Column("gi_duration_hours", sa.SmallInteger(), nullable=True))
    op.create_check_constraint(
        op.f("ck_symptom_logs_gi_duration_range"), "symptom_logs",
        "gi_duration_hours IS NULL OR (gi_duration_hours >= 0 AND gi_duration_hours <= 720)",
    )


def downgrade() -> None:
    for name in ("gi_duration_range", "contact_values", "onset_order", "onset_precision_values"):
        op.drop_constraint(op.f(f"ck_symptom_logs_{name}"), "symptom_logs", type_="check")
    for col in ("gi_duration_hours", "ongoing", "contact_with_sick", "absent_symptoms", "onset_latest",
                "onset_earliest", "onset_precision"):
        op.drop_column("symptom_logs", col)
    op.drop_constraint(op.f("ck_symptom_logs_severity_range"), "symptom_logs", type_="check")
    op.execute("UPDATE symptom_logs SET severity = LEAST(severity, 3)")
    op.create_check_constraint(op.f("ck_symptom_logs_severity_range"), "symptom_logs", "severity BETWEEN 1 AND 3")
    op.drop_column("symptom_logs", "severity_scale")
