"""M1.4 (migration 0026) — 식후 상태 기록과 같은 요청 중복 방지 키.

MealCheck: '식사 후 몸은 어땠나요' 답. 건강 관련 기록(purpose=SYMPTOM 고정) — 불편감 동의가 있어야 저장, 동의 철회 시 실제 삭제.
- intake_key = 개별 섭취 단위 키(M1.2 섭취 단위: 'cook:<ref>#<intake fact id>' / 'meal:<id>' / 'fridge:<id>').
- observed_at = 사용자가 그 상태를 확인한 시각(관찰 시점). 관찰이 언제까지 이어졌는지는 모른다(임의 관찰 기간 없음).
- 한 섭취에 여러 번 남길 수 있고 이전 기록을 덮어쓰지 않는다. '나중에 기록할게요'는 행을 만들지 않는다(미기록).
- OK('괜찮았어요')는 안전 판정이 아니고 UNCOMFORTABLE('불편했어요')은 원인 판정이 아니다.
RequestKey: 앱이 저장 버튼마다 만든 키. 같은 키는 한 번만 처리한다.
"""

from __future__ import annotations

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, uuid_pk


class MealCheck(Base):
    __tablename__ = "meal_checks"
    __table_args__ = (
        sa.CheckConstraint("state IN ('OK', 'UNCOMFORTABLE', 'DK')", name="state_values"),
        sa.CheckConstraint("purpose = 'SYMPTOM'", name="purpose_values"),
        sa.Index("ix_meal_checks_user_intake", "user_id", "intake_key"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    intake_key: Mapped[str] = mapped_column(sa.Text, nullable=False)
    intake_name: Mapped[str] = mapped_column(sa.Text, nullable=False)
    eaten_earliest: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    eaten_latest: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    observed_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)
    state: Mapped[str] = mapped_column(sa.Text, nullable=False)
    symptom_id: Mapped[uuid.UUID | None] = mapped_column(sa.ForeignKey("symptom_logs.id", ondelete="SET NULL"), nullable=True)
    purpose: Mapped[str] = mapped_column(sa.Text, nullable=False, server_default="SYMPTOM")
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())


class RequestKey(Base):
    __tablename__ = "request_keys"
    __table_args__ = (sa.UniqueConstraint("user_id", "key", name="user_id"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    key: Mapped[str] = mapped_column(sa.Text, nullable=False)
    route: Mapped[str] = mapped_column(sa.Text, nullable=False)
    response: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())
