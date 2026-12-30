"""남은 음식(M1.3, migration 0025) — 조리 기록('이 요리 했어요' 묶음, cook_ref)에서 남은 음식과 그 상태 이력.

- 생재료 재고(inventory_items)와 분리한다. 남은 음식을 먹거나 버려도 생재료를 다시 차감·복구하지 않는다.
- 남은 양(LITTLE/HALF/LOTS)은 사용자의 대략적 표현일 뿐 중량·섭취량으로 바꾸지 않는다. 모르면 UNKNOWN/NULL.
- 다시 먹으면 meal_facts 에 그 조리분의 섭취 1회(INTAKE)를 새로 남기고 intake_fact_id 로 연결한다(M1.2 섭취 단위 그대로).
- 상태: STORED(보관 중) / FINISHED(다 먹음) / DISCARDED(버림) / OTHERS_ATE(다른 사람이 먹음 — 그 사람 정보는 받지 않음) / UNKNOWN
- 일반 식품 관리 기록이라 불편감 동의 철회 때 지우지 않는다(계정 삭제 시 CASCADE).
"""

from __future__ import annotations

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, uuid_pk


class Leftover(Base):
    __tablename__ = "leftovers"
    __table_args__ = (
        sa.CheckConstraint("scope IS NULL OR scope IN ('MY_PORTION', 'WHOLE', 'UNKNOWN')", name="scope_values"),
        sa.CheckConstraint("amount IS NULL OR amount IN ('LITTLE', 'HALF', 'LOTS', 'UNKNOWN')", name="amount_values"),
        sa.CheckConstraint("storage IS NULL OR storage IN ('FRIDGE', 'FREEZER', 'ROOM', 'UNKNOWN')", name="storage_values"),
        sa.CheckConstraint("status IN ('STORED', 'FINISHED', 'DISCARDED', 'OTHERS_ATE', 'UNKNOWN')", name="status_values"),
        sa.Index("ix_leftovers_user_status", "user_id", "status"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    cook_ref: Mapped[str] = mapped_column(sa.Text, nullable=False)
    name: Mapped[str] = mapped_column(sa.Text, nullable=False)
    cooked_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)
    scope: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    amount: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    amount_note: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    storage: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    status: Mapped[str] = mapped_column(sa.Text, nullable=False, server_default="STORED")
    stored_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())
    updated_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())


class LeftoverEvent(Base):
    __tablename__ = "leftover_events"
    __table_args__ = (
        sa.CheckConstraint("event IN ('CREATE', 'STORE', 'EAT', 'EAT_PARTIAL', 'DISCARD', 'OTHERS_ATE', 'EDIT')",
                           name="event_values"),
        sa.CheckConstraint("reheated IS NULL OR reheated IN ('YES', 'NO', 'DK')", name="reheated_values"),
        sa.CheckConstraint("time_basis IS NULL OR time_basis IN ('CONFIRMED_NOW', 'USER_GIVEN', 'PRESSED', 'UNKNOWN')",
                           name="time_basis_values"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    leftover_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("leftovers.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    event: Mapped[str] = mapped_column(sa.Text, nullable=False)
    storage: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    at_earliest: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    at_latest: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    reheated: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    intake_fact_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid, nullable=True)
    # M1.4 (0026): 시각 근거. CONFIRMED_NOW(지금 했다고 확인) / USER_GIVEN(사용자가 고른 때) /
    # PRESSED(버튼 누른 시각 이전이라는 것만 앎 — at_earliest NULL, at_latest = 누른 시각) / UNKNOWN / NULL(이전 행)
    time_basis: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    seq: Mapped[int] = mapped_column(sa.BigInteger, nullable=False, server_default=sa.FetchedValue())  # QA-04: 시계와 무관한 기록 순서(0036, 시계 역행 대비)
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False, server_default=sa.func.clock_timestamp())  # FINAL-3: 한 요청 안 여러 사건 순서 보존
