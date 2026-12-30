"""M4: 식품 회수·판매중지 공고 사본(recall_notices)과 조회 기록(recall_fetches)

출처: 식품안전나라 오픈API I0490(식품의약품안전처, 갱신 상시) — 필드는 공식 안내의 출력 필드 그대로 저장, 없는 값은 비움.
source: I0490(공식) / MOCK(시연용 모의 공고, 시연 계정에만 보임 — 실제 공고처럼 보여 주지 않음).
조회 실패·미신청은 recall_fetches 에 상태로 남겨 '회수 없음'으로 보이지 않게 한다.

Revision ID: 0030_recalls_m4
Revises: 0029_cook_contacts_m3
Create Date: 2026-11-28
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0030_recalls_m4"
down_revision: Union[str, None] = "0029_cook_contacts_m3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "recall_notices",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("seq", sa.Text(), nullable=False),
        sa.Column("product_name", sa.Text(), nullable=False),
        sa.Column("maker", sa.Text(), nullable=True),
        sa.Column("barcode", sa.Text(), nullable=True),
        sa.Column("mnf_date", sa.Text(), nullable=True),
        sa.Column("expiry", sa.Text(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("food_type", sa.Text(), nullable=True),
        sa.Column("grade", sa.Text(), nullable=True),
        sa.Column("unit", sa.Text(), nullable=True),
        sa.Column("method", sa.Text(), nullable=True),
        sa.Column("registered", sa.Text(), nullable=True),
        sa.Column("raw", JSONB(), nullable=True),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("source IN ('I0490', 'MOCK')", name=op.f("ck_recall_notices_source_values")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_recall_notices")),
        sa.UniqueConstraint("source", "seq", name=op.f("uq_recall_notices_source")),
    )
    op.create_table(
        "recall_fetches",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("message", sa.Text(), nullable=True),
        sa.Column("count", sa.Integer(), nullable=True),
        sa.Column("at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("status IN ('OK', 'ERROR', 'NOT_ENABLED', 'NO_KEY')", name=op.f("ck_recall_fetches_status_values")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_recall_fetches")),
    )


def downgrade() -> None:
    op.drop_table("recall_fetches")
    op.drop_table("recall_notices")
