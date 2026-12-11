"""SymptomLog — 식후 불편감 기록 (민감정보, 2026-10-02 사용자 결정으로 도입).

원래 docs/mvp-v0_1-freeze.md 는 "V2 이후, privacy·legal review 통과 후에만, 스키마에도 만들지 않는다" 였다.
사용자 지시로 착수하면서 최소 수집 원칙을 지킨다:
- 별도 동의(users.symptom_consent_at)가 있어야만 저장한다. 동의를 끄면 이 사용자의 기록을 전부 지운다.
- 증상은 고정 목록 코드와 정도(1~3)만. 자유 입력 메모는 받지 않는다.
- soft delete 가 아니라 실제 삭제(DELETE)한다.
- Eat-First 점수와 섞지 않는다 (validation-report 9절 #2: 섞으면 인과 주장이 된다).
"""

from __future__ import annotations

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, uuid_pk


class SymptomLog(Base):
    __tablename__ = "symptom_logs"
    __table_args__ = (
        sa.CheckConstraint("severity BETWEEN 1 AND 3", name="severity_range"),
        sa.Index("ix_symptom_logs_user_occurred", "user_id", "occurred_at"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    # 불편감이 시작된 시각 (사용자가 '지금 / N시간 전' 으로 고른 값)
    occurred_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)
    # SymptomType 값 목록 (API 에서 검증)
    symptoms: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    severity: Mapped[int] = mapped_column(sa.SmallInteger, nullable=False)  # 1 약함 · 2 보통 · 3 심함
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
