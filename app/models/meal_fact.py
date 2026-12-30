"""MealFact — 식사 기록 확인 (M1.1, migration 0023). 기존 기록(user_actions·meal_logs)을 바꾸지 않고 사실만 덧붙인다.

- INTAKE: 실제 섭취 여부·시각. 한 기록에 여러 번 먹었으면 EATEN/PARTIAL 행이 여러 개(한 번 = 한 행).
  상태 EATEN / PARTIAL / NOT_EATEN / UNKNOWN. 시각 정확도 EXACT / RANGE / DATE / UNKNOWN.
- INGREDIENTS: 실제로 들어간 재료(사용자가 고른 이름 목록). LLM·추정 결과는 여기에 저장하지 않는다.
- MISSING: '기록하지 않은 식사가 있었는지' 질문 답(새 식사는 meal_logs 에 저장).
- COVERAGE(M1.2): 기록 범위 확인. eaten_earliest~eaten_latest 구간, question_id 에 범위·종류, status 는
  COMPLETE(그 범위·종류에 다른 식사 없음 확인) / HAS_MORE(더 있음) / PARTIAL_MEMORY(일부만 기억) / DK / SKIP / LATER.
- ASKED: 질문에 '모르겠어요/건너뛰기'로 답한 기록 — 같은 질문을 다시 묻지 않기 위해 남긴다.
고칠 때는 이전 행에 superseded_at 을 찍고 새 행을 넣는다(변경 이력). 냉장고 재고는 건드리지 않는다(중복 차감·복구 없음).
불편감 동의 철회 시 이 사용자의 행을 모두 실제로 지운다(symptoms.withdraw_consent).
record_kind: cook(이 요리 했어요 묶음, ref = 묶음 첫 user_action id) / fridge(원탭 user_action id) / meal(meal_logs id)
"""

from __future__ import annotations

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, uuid_pk

FACT_TYPES = ("INTAKE", "INGREDIENTS", "MISSING", "ASKED", "COVERAGE")
INTAKE_STATUS = ("EATEN", "PARTIAL", "NOT_EATEN", "UNKNOWN")
TIME_PRECISION = ("EXACT", "RANGE", "DATE", "UNKNOWN")
RECORD_KINDS = ("cook", "fridge", "meal", "session")


class MealFact(Base):
    __tablename__ = "meal_facts"
    __table_args__ = (
        sa.CheckConstraint("fact_type IN ('INTAKE', 'INGREDIENTS', 'MISSING', 'ASKED', 'COVERAGE')", name="fact_type_values"),
        sa.CheckConstraint("record_kind IN ('cook', 'fridge', 'meal', 'session')", name="record_kind_values"),
        sa.CheckConstraint("status IS NULL OR status IN ('EATEN', 'PARTIAL', 'NOT_EATEN', 'UNKNOWN', 'YES', 'NO', 'DK', "
                           "'COMPLETE', 'HAS_MORE', 'PARTIAL_MEMORY', 'LATER', 'SKIP', 'NOT_YET')", name="status_values"),
        sa.CheckConstraint("purpose IS NULL OR purpose IN ('GENERAL', 'SYMPTOM')", name="purpose_values"),
        sa.CheckConstraint("time_precision IS NULL OR time_precision IN ('EXACT', 'RANGE', 'DATE', 'UNKNOWN')",
                           name="time_precision_values"),
        sa.CheckConstraint("eaten_earliest IS NULL OR eaten_latest IS NULL OR eaten_earliest <= eaten_latest",
                           name="eaten_order"),
        sa.Index("ix_meal_facts_user_ref", "user_id", "record_kind", "record_ref"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    record_kind: Mapped[str] = mapped_column(sa.Text, nullable=False)
    record_ref: Mapped[str] = mapped_column(sa.Text, nullable=False)
    fact_type: Mapped[str] = mapped_column(sa.Text, nullable=False)
    status: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    time_precision: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    eaten_earliest: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    eaten_latest: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    ingredients: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)
    source: Mapped[str] = mapped_column(sa.Text, nullable=False, server_default="direct")  # direct / question
    question_id: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    seq: Mapped[int] = mapped_column(sa.BigInteger, nullable=False, server_default=sa.FetchedValue())  # QA-04: 시계와 무관한 기록 순서(0036, 시계 역행 대비)
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False, server_default=sa.func.clock_timestamp())  # FINAL-3: 한 요청 안 여러 사건 순서 보존
    # M1.3 (0025): 기록 목적. GENERAL = 평소 식사 기록(요리 뒤 섭취 확인·남은 음식) — 불편감 동의 철회 때 유지.
    # SYMPTOM = 불편감 분석 질문 답 / NULL = 목적 미기록(예전 행) — 동의 철회 때 삭제.
    purpose: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    superseded_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
