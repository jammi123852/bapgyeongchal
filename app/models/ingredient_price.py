"""IngredientPrice — 재료 구매 단위 가격 (참가격, scripts/import_prices_kca.py 가 채운다)."""

from __future__ import annotations

from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class IngredientPrice(Base):
    __tablename__ = "ingredient_prices"
    __table_args__ = (sa.CheckConstraint("price_low > 0 AND price_high >= price_low", name="price_range"),)

    # app.services.price_map.PRICE_MAP 의 키
    key: Mapped[str] = mapped_column(sa.Text, primary_key=True)
    unit: Mapped[str] = mapped_column(sa.Text, nullable=False)  # 구매 단위 (예: 1모(300~380g))
    # 원. 상품별 전국 매장 가격 중간값 중 가장 싼 것 ~ 가장 비싼 것 (상품이 하나면 같다)
    price_low: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    price_high: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    products: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    observations: Mapped[int] = mapped_column(sa.Integer, nullable=False)  # 쓴 가격 행(매장) 수 합계
    survey_month: Mapped[str] = mapped_column(sa.Text, nullable=False)  # 조사월 YYYY-MM
    source: Mapped[str] = mapped_column(sa.Text, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now(), onupdate=sa.func.now()
    )
