"""M6 (migration 0032) — 구매분 보관 이력·원인 구분 질문 답. 설명은 alembic/versions/0032_storage_mechanism_m6.py."""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, uuid_pk

EVENTS = ("PURCHASE", "OPEN", "STORE", "MOVE", "THAW_START", "THAW_DONE", "USE_PART", "COOK", "DISCARD")
LOCATIONS = ("ROOM", "FRIDGE", "FREEZER", "FRIDGE_THAW", "OTHER", "UNKNOWN")


class StorageEvent(Base):
    __tablename__ = "storage_events"
    __table_args__ = (
        sa.CheckConstraint("event IN ('PURCHASE', 'OPEN', 'STORE', 'MOVE', 'THAW_START', 'THAW_DONE', 'USE_PART', 'COOK', 'DISCARD')",
                           name="event_values"),
        sa.CheckConstraint("location IS NULL OR location IN ('ROOM', 'FRIDGE', 'FREEZER', 'FRIDGE_THAW', 'OTHER', 'UNKNOWN')", name="location_values"),
        sa.CheckConstraint("time_basis IN ('CONFIRMED_NOW', 'USER_GIVEN', 'PRESSED', 'UNKNOWN')", name="time_basis_values"),
        sa.CheckConstraint("at_earliest IS NULL OR at_latest IS NULL OR at_earliest <= at_latest", name="at_order"),
        sa.CheckConstraint("measured_temp_c IS NULL OR (measured_temp_c >= -40 AND measured_temp_c <= 100)", name="temp_range"),
        sa.Index("ix_storage_events_item", "inventory_item_id", "created_at"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    inventory_item_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("inventory_items.id", ondelete="CASCADE"), nullable=False)
    event: Mapped[str] = mapped_column(sa.Text, nullable=False)
    location: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    at_earliest: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    at_latest: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    time_basis: Mapped[str] = mapped_column(sa.Text, nullable=False)
    measured_temp_c: Mapped[Decimal | None] = mapped_column(sa.Numeric(5, 1), nullable=True)
    seq: Mapped[int] = mapped_column(sa.BigInteger, nullable=False, server_default=sa.FetchedValue())  # QA-04: 시계와 무관한 기록 순서(0036, 시계 역행 대비)
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False, server_default=sa.func.clock_timestamp())  # FINAL-3: 한 요청 안 여러 사건 순서 보존


class MechanismAnswer(Base):
    __tablename__ = "mechanism_answers"
    __table_args__ = (sa.CheckConstraint("answer IN ('YES', 'NO', 'DK', 'SKIP')", name="answer_values"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    symptom_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("symptom_logs.id", ondelete="CASCADE"), nullable=False)
    question_id: Mapped[str] = mapped_column(sa.Text, nullable=False)
    target_key: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    answer: Mapped[str] = mapped_column(sa.Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())
    superseded_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)


class StorageHotAnswer(Base):
    """M6.1 (migration 0033) — '특별히 더운 곳이었나요' 선택 답. 온도 값이 아니다. 구간(segment_key) 하나에만 붙는다."""
    __tablename__ = "storage_hot_answers"
    __table_args__ = (
        sa.CheckConstraint("answer IN ('YES', 'NO', 'DK')", name="answer_values"),
        sa.CheckConstraint("(inventory_item_id IS NULL) <> (leftover_id IS NULL)", name="one_target"),
        sa.Index("ix_storage_hot_answers_item", "inventory_item_id"),
        sa.Index("ix_storage_hot_answers_leftover", "leftover_id"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    inventory_item_id: Mapped[uuid.UUID | None] = mapped_column(sa.ForeignKey("inventory_items.id", ondelete="CASCADE"), nullable=True)
    leftover_id: Mapped[uuid.UUID | None] = mapped_column(sa.ForeignKey("leftovers.id", ondelete="CASCADE"), nullable=True)
    segment_key: Mapped[str] = mapped_column(sa.Text, nullable=False)
    answer: Mapped[str] = mapped_column(sa.Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())
    superseded_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
