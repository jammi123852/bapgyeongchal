"""ingredient_prices (더 사야 할 재료의 구매 단위 가격)

출처: 한국소비자원 생필품 가격 정보(참가격, 공공데이터포털 파일데이터, 이용허락범위 제한 없음).
재료 키마다 app/services/price_map.py 에 적힌 상품별 전국 매장 가격 중간값을 구하고,
그중 가장 싼 상품(price_low) ~ 가장 비싼 상품(price_high) 범위를 저장한다.
(매장 수로 가중한 전체 중간값은 매장이 많은 고가 상품 쪽으로 쏠린다: 계란 7,500 vs 9,990)

Revision ID: 0009_ingredient_prices
Revises: 0008_recipe_tags
Create Date: 2026-09-30
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0009_ingredient_prices"
down_revision: Union[str, None] = "0008_recipe_tags"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "ingredient_prices",
        sa.Column("key", sa.Text(), primary_key=True),
        sa.Column("unit", sa.Text(), nullable=False),
        sa.Column("price_low", sa.Integer(), nullable=False),
        sa.Column("price_high", sa.Integer(), nullable=False),
        sa.Column("products", JSONB(), nullable=False),
        sa.Column("observations", sa.Integer(), nullable=False),
        sa.Column("survey_month", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("price_low > 0 AND price_high >= price_low", name=op.f("ck_ingredient_prices_price_range")),
    )


def downgrade() -> None:
    op.drop_table("ingredient_prices")
