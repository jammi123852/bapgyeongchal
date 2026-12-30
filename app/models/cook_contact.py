"""M3 (migration 0029) — 조리 과정 접촉 기록. 날재료 → 도구 → 다른 재료(→ 그 재료가 들어간 음식 → 실제 섭취).

칸마다 확인 상태를 따로 둔다: contact(같은 도구 사용 확인/따로/모름), washed(씻음/안 씻음/모름), use_order(날재료 먼저/나중/모름).
같은 도구를 썼다는 사실만으로 오염됐다고 보지 않고, 씻었다는 답만으로 안전하다고 보지 않는다. 사용자가 답한 것만 저장.
불편감 분석 중 답한 건강 관련 기록(purpose SYMPTOM) — 동의 철회 시 삭제.
"""

from __future__ import annotations

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, uuid_pk


class CookContact(Base):
    __tablename__ = "cook_contacts"
    __table_args__ = (
        sa.CheckConstraint("tool IN ('KNIFE', 'BOARD', 'TONGS', 'COOK_CONTAINER', 'STORE_CONTAINER', 'HAND', 'OTHER')", name="tool_values"),
        sa.CheckConstraint("contact IN ('CONFIRMED', 'SEPARATE', 'DK')", name="contact_values"),
        sa.CheckConstraint("washed IS NULL OR washed IN ('WASHED', 'NOT_WASHED', 'DK')", name="washed_values"),
        sa.CheckConstraint("use_order IS NULL OR use_order IN ('SOURCE_FIRST', 'TARGET_FIRST', 'DK')", name="order_values"),
        sa.CheckConstraint("purpose = 'SYMPTOM'", name="purpose_values"),
        sa.Index("ix_cook_contacts_user", "user_id", "symptom_id"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    symptom_id: Mapped[uuid.UUID | None] = mapped_column(sa.ForeignKey("symptom_logs.id", ondelete="SET NULL"), nullable=True)
    source_name: Mapped[str] = mapped_column(sa.Text, nullable=False)
    source_unit_id: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    source_cook_ref: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    tool: Mapped[str] = mapped_column(sa.Text, nullable=False)
    target_name: Mapped[str] = mapped_column(sa.Text, nullable=False)
    target_cook_ref: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    contact: Mapped[str] = mapped_column(sa.Text, nullable=False)
    washed: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    use_order: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    purpose: Mapped[str] = mapped_column(sa.Text, nullable=False, server_default="SYMPTOM")
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())
    superseded_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
