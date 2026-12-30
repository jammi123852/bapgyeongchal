"""M1.2 식사 이력 복원: 기록 범위 확인(COVERAGE)·식사 종류(ORIGIN) 사실, 먹은 시각 정확도·종류가 있는 식사 기록

기존 행은 그대로 읽힌다: meal_logs.eaten_precision NULL = 기존(정확한 시각), origin NULL = 미기록.

Revision ID: 0024_meal_history_m12
Revises: 0023_meal_facts_m11
Create Date: 2026-11-28
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0024_meal_history_m12"
down_revision: Union[str, None] = "0023_meal_facts_m11"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

OLD_TYPES = "fact_type IN ('INTAKE', 'INGREDIENTS', 'MISSING', 'ASKED')"
NEW_TYPES = "fact_type IN ('INTAKE', 'INGREDIENTS', 'MISSING', 'ASKED', 'COVERAGE')"
OLD_STATUS = "status IS NULL OR status IN ('EATEN', 'PARTIAL', 'NOT_EATEN', 'UNKNOWN', 'YES', 'NO', 'DK')"
NEW_STATUS = ("status IS NULL OR status IN ('EATEN', 'PARTIAL', 'NOT_EATEN', 'UNKNOWN', 'YES', 'NO', 'DK', "
              "'COMPLETE', 'HAS_MORE', 'PARTIAL_MEMORY', 'LATER', 'SKIP')")
ORIGINS = "origin IS NULL OR origin IN ('HOME', 'EAT_OUT', 'DELIVERY', 'SNACK', 'LEFTOVER', 'OTHER')"
PRECISION = "eaten_precision IS NULL OR eaten_precision IN ('EXACT', 'RANGE', 'DATE', 'UNKNOWN')"


def upgrade() -> None:
    op.drop_constraint(op.f("ck_meal_facts_fact_type_values"), "meal_facts", type_="check")
    op.create_check_constraint(op.f("ck_meal_facts_fact_type_values"), "meal_facts", NEW_TYPES)
    op.drop_constraint(op.f("ck_meal_facts_status_values"), "meal_facts", type_="check")
    op.create_check_constraint(op.f("ck_meal_facts_status_values"), "meal_facts", NEW_STATUS)
    op.add_column("meal_logs", sa.Column("origin", sa.Text(), nullable=True))
    op.add_column("meal_logs", sa.Column("eaten_precision", sa.Text(), nullable=True))
    op.add_column("meal_logs", sa.Column("eaten_latest", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(op.f("ck_meal_logs_origin_values"), "meal_logs", ORIGINS)
    op.create_check_constraint(op.f("ck_meal_logs_eaten_precision_values"), "meal_logs", PRECISION)


def downgrade() -> None:
    op.drop_constraint(op.f("ck_meal_logs_eaten_precision_values"), "meal_logs", type_="check")
    op.drop_constraint(op.f("ck_meal_logs_origin_values"), "meal_logs", type_="check")
    op.drop_column("meal_logs", "eaten_latest")
    op.drop_column("meal_logs", "eaten_precision")
    op.drop_column("meal_logs", "origin")
    op.execute("DELETE FROM meal_facts WHERE fact_type = 'COVERAGE' OR status IN "
               "('COMPLETE', 'HAS_MORE', 'PARTIAL_MEMORY', 'LATER', 'SKIP')")
    op.drop_constraint(op.f("ck_meal_facts_status_values"), "meal_facts", type_="check")
    op.create_check_constraint(op.f("ck_meal_facts_status_values"), "meal_facts", OLD_STATUS)
    op.drop_constraint(op.f("ck_meal_facts_fact_type_values"), "meal_facts", type_="check")
    op.create_check_constraint(op.f("ck_meal_facts_fact_type_values"), "meal_facts", OLD_TYPES)
