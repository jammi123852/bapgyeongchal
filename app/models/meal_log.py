"""MealLog — 냉장고 밖에서 먹은 음식 기록 (외식·배달·직접 조리, 2026-10-02 밥경찰 기능).

냉장고 재료는 '다 먹음' 원탭 기록(user_actions)으로 이미 남는다. 여기는 그 밖의 식사.
배 아파요 분석에서 같은 72시간 창으로 함께 본다. 식습관 정보라 본인만 보고, soft delete 없이 실제 삭제.
"""

from __future__ import annotations

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.enums import DiningType
from app.db.base import Base, enum_column, uuid_pk


class MealLog(Base):
    __tablename__ = "meal_logs"
    __table_args__ = (
        sa.Index("ix_meal_logs_user_eaten", "user_id", "eaten_at"),
        sa.CheckConstraint("origin IS NULL OR origin IN ('HOME', 'EAT_OUT', 'DELIVERY', 'SNACK', 'LEFTOVER', 'OTHER')",
                           name="origin_values"),
        sa.CheckConstraint("eaten_precision IS NULL OR eaten_precision IN ('EXACT', 'RANGE', 'DATE', 'UNKNOWN')",
                           name="eaten_precision_values"),
        sa.CheckConstraint("purpose IS NULL OR purpose IN ('GENERAL', 'SYMPTOM')", name="purpose_values"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(sa.Text, nullable=False)
    # 실제로 먹은 시각 (사용자가 고르면 그 값, 아니면 기록한 시각)
    eaten_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)
    dining_type: Mapped[DiningType] = mapped_column(
        enum_column(DiningType, "dining_type"), nullable=False, server_default=DiningType.UNKNOWN.value
    )
    # MealFeature 값 목록 / 주재료 목록 (API 에서 검증)
    features: Mapped[list[str]] = mapped_column(JSONB, nullable=False, server_default=sa.text("'[]'::jsonb"))
    main_ingredients: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)
    # M1.2 (migration 0024): 식사 종류(외식·배달·간식·남은 음식 등)와 먹은 시각 정확도. NULL = 기존 기록(정확한 시각).
    # UNKNOWN 이면 eaten_at 은 기록한 시각일 뿐 먹은 시각이 아니다 / DATE·RANGE 는 eaten_at~eaten_latest 구간
    origin: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    eaten_precision: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    eaten_latest: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    # M1.3 (0025): SYMPTOM = 불편감 분석 중 추가했고 '평소 식사 기록에도 저장'을 고르지 않은 식사 → 동의 철회 때 삭제.
    # GENERAL·NULL(기존 기록) = 평소 식사 기록 → 유지.
    purpose: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
