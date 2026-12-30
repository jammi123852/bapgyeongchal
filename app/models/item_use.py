"""M1.5 (migration 0027) — 구매 단위(냉장고 재고) 부분 사용량과 실제 조리 완료 시각.

ItemUse: '이 요리 했어요' 한 번에 재고 하나를 얼마나 썼는지. 한 구매분(재고 id)이 여러 요리에 연결될 수 있다.
- mode ALL(남은 것 모두) / AMOUNT(사용자가 확인한 양, amount·unit 필수) / UNKNOWN(썼지만 양 모름 — 남은 수량을 '모름'으로 바꾼다).
- from_recipe: 레시피 양 초안을 사용자가 그대로 확인한 경우 True(확인 없이 저장하지 않는다).
- prev_remaining: 이 사용 전 남은 수량(되돌리기용). 과거 조리에는 행을 만들지 않는다.
CookTime: 실제 요리를 마친 때. 버튼 누른 시각(user_actions.created_at)과 다르다. 기록이 없으면 '모름'으로 보고 보관 시간을 계산하지 않는다.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, uuid_pk


class ItemUse(Base):
    __tablename__ = "item_uses"
    __table_args__ = (
        sa.CheckConstraint("mode IN ('ALL', 'AMOUNT', 'UNKNOWN')", name="mode_values"),
        sa.CheckConstraint("amount IS NULL OR amount > 0", name="amount_pos"),
        sa.CheckConstraint("(mode = 'AMOUNT') = (amount IS NOT NULL)", name="amount_mode"),
        sa.Index("ix_item_uses_item", "inventory_item_id"),
        sa.Index("ix_item_uses_cook", "user_id", "cook_ref"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    inventory_item_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("inventory_items.id", ondelete="CASCADE"), nullable=False)
    user_action_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("user_actions.id", ondelete="CASCADE"), nullable=False)
    cook_ref: Mapped[str] = mapped_column(sa.Text, nullable=False)
    mode: Mapped[str] = mapped_column(sa.Text, nullable=False)
    amount: Mapped[Decimal | None] = mapped_column(sa.Numeric(10, 3), nullable=True)
    unit: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    from_recipe: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, server_default=sa.false())
    prev_remaining: Mapped[Decimal | None] = mapped_column(sa.Numeric(10, 3), nullable=True)
    seq: Mapped[int] = mapped_column(sa.BigInteger, nullable=False, server_default=sa.FetchedValue())  # QA-04: 시계와 무관한 기록 순서(0036, 시계 역행 대비)
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False, server_default=sa.func.clock_timestamp())  # FINAL-3: 한 요청 안 여러 사건 순서 보존


class CookTime(Base):
    __tablename__ = "cook_times"
    __table_args__ = (
        sa.CheckConstraint("precision IN ('EXACT', 'RANGE', 'DATE', 'UNKNOWN')", name="precision_values"),
        sa.Index("ix_cook_times_ref", "user_id", "cook_ref"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    cook_ref: Mapped[str] = mapped_column(sa.Text, nullable=False)
    precision: Mapped[str] = mapped_column(sa.Text, nullable=False)
    done_earliest: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    done_latest: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())
    superseded_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
