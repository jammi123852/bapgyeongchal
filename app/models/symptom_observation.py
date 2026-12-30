"""EXP-RECOVERY-02: 증상 경과 기록(빠른 상태 버튼 + 선택 세부). 기록 안 한 항목은 NULL = 모름('없음' 아님). 사진 저장 열 없음.
observed_at = 실제로 그 상태였던 때(사용자 지정 가능), created_at = 입력한 때 — 둘을 섞지 않는다."""
from __future__ import annotations

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, uuid_pk


class SymptomObservation(Base):
    __tablename__ = "symptom_observations"
    __table_args__ = (sa.Index("ix_symptom_observations_log", "symptom_log_id", "observed_at"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    symptom_log_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, sa.ForeignKey("symptom_logs.id", ondelete="CASCADE"), nullable=False)
    observed_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)
    quick: Mapped[str | None] = mapped_column(sa.Text, nullable=True)  # WORSE / SAME / BETTER / RECOVERED / AGAIN
    pain: Mapped[bool | None] = mapped_column(sa.Boolean, nullable=True)
    diarrhea: Mapped[bool | None] = mapped_column(sa.Boolean, nullable=True)
    vomiting: Mapped[bool | None] = mapped_column(sa.Boolean, nullable=True)
    loose_today: Mapped[int | None] = mapped_column(sa.SmallInteger, nullable=True)
    appetite: Mapped[bool | None] = mapped_column(sa.Boolean, nullable=True)
    can_drink: Mapped[bool | None] = mapped_column(sa.Boolean, nullable=True)
    can_cook: Mapped[bool | None] = mapped_column(sa.Boolean, nullable=True)
    red_check: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)  # NULL = 이번에 위험 신호를 다시 확인하지 않음
    medical_checked: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, server_default=sa.false())
    seq: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(), nullable=False)  # 시계 무관 기록 순서(QA-04 와 같은 이유)
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False, server_default=sa.func.clock_timestamp())
