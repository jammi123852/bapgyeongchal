"""SymptomLog — 식후 불편감 기록 (민감정보, 2026-10-02 사용자 결정으로 도입).

원래 docs/mvp-v0_1-freeze.md 는 "V2 이후, privacy·legal review 통과 후에만, 스키마에도 만들지 않는다" 였다.
사용자 지시로 착수하면서 최소 수집 원칙을 지킨다:
- 별도 동의(users.symptom_consent_at)가 있어야만 저장한다. 동의를 끄면 이 사용자의 기록을 전부 지운다.
- 증상은 고정 목록 코드와 정도(옛 1~3, 2026-11-27 이후 1~5)만. 자유 입력 메모는 받지 않는다.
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
        sa.CheckConstraint("severity_scale IN (3, 5) AND severity >= 1 AND severity <= severity_scale",
                           name="severity_range"),
        sa.CheckConstraint("onset_precision IS NULL OR onset_precision IN ('EXACT', 'APPROX', 'UNKNOWN')",
                           name="onset_precision_values"),
        sa.CheckConstraint("onset_earliest IS NULL OR onset_latest IS NULL OR onset_earliest <= onset_latest",
                           name="onset_order"),
        sa.CheckConstraint("contact_with_sick IS NULL OR contact_with_sick IN ('YES', 'NO', 'UNKNOWN')",
                           name="contact_values"),
        sa.CheckConstraint("gi_duration_hours IS NULL OR (gi_duration_hours >= 0 AND gi_duration_hours <= 720)",
                           name="gi_duration_range"),
        sa.CheckConstraint("episode_relation IS NULL OR episode_relation IN ('NEW', 'CONTINUING', 'WORSENED', 'IMPROVED', 'RECURRED', 'UNKNOWN')",
                           name="episode_relation_values"),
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
    severity: Mapped[int] = mapped_column(sa.SmallInteger, nullable=False)  # 옛 기록 1 약함·2 보통·3 심함 / 새 기록 1~5
    # 강도 단계 수 (migration 0022). 3 = 옛 기록, 5 = M1 이후. 강도는 기록용이며 원인 가능성 가중치로 쓰지 않는다.
    severity_scale: Mapped[int] = mapped_column(sa.SmallInteger, nullable=False, server_default="3")
    # 증상 시작 시각 정확도 (0022): EXACT / APPROX(onset_earliest~onset_latest 구간) / UNKNOWN. NULL = 옛 기록(미기록)
    onset_precision: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    onset_earliest: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    onset_latest: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    # 없었다고 명시한 증상 (입력하지 않은 증상과 구별). SymptomType 값 목록
    absent_symptoms: Mapped[list[str]] = mapped_column(JSONB, nullable=False, server_default=sa.text("'[]'::jsonb"))
    # 음식 외 요인·경과 (선택). 본인 기록만 — 다른 사람의 건강정보는 받지 않는다
    contact_with_sick: Mapped[str | None] = mapped_column(sa.Text, nullable=True)  # YES / NO / UNKNOWN
    ongoing: Mapped[bool | None] = mapped_column(sa.Boolean, nullable=True)
    gi_duration_hours: Mapped[int | None] = mapped_column(sa.SmallInteger, nullable=True)  # 구토·설사가 이어진 시간
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    # M5 (0031): 앞 증상 기록과의 관계(사용자가 답한 것만). NULL = 묻지 않음(기존 기록) — 추정해 채우지 않는다.
    # NEW / CONTINUING / WORSENED / IMPROVED / RECURRED(괜찮아졌다가 다시) / UNKNOWN
    episode_relation: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    episode_prev_id: Mapped[uuid.UUID | None] = mapped_column(sa.ForeignKey("symptom_logs.id", ondelete="SET NULL"), nullable=True)
    episode_answered_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    # M6 (0032): 사용자가 검사로 확인된 원인을 직접 적은 경우만(앱이 추정하지 않음). NULL = 원인 미확인
    lab_cause: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    lab_recorded_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
