"""M2 (migration 0028) — 함께 먹은 식사. 일반 식사 공유와 건강정보 공유를 분리한다.

- SharedMeal: 만든 사람(owner)의 조리·식사 기록에서 만든 공동 식사.
- SharedMealItem: 그 식사의 음식. 만든 때의 재료 사본(ingredients: 이름·근거 ACTUAL/RECORDED/PLANNED·구매 단위 id·제조번호).
- SharedMealInvite: 초대 코드(sha256 만 저장, 1회용, 24시간 만료).
- SharedMealMember: 참여자. label 은 본인이 정한 표시 이름(실명 요구 안 함). health_share_at 이 있을 때만
  다른 참여자에게 본인 증상·식후 상태가 보인다(본인 계정·본인 동의 기록만, 대신 입력 없음).
- SharedMealIntake: 참여자 본인이 확인한 실제 섭취. 확인하지 않은 음식은 '모름'(행 없음).
"""

from __future__ import annotations

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, uuid_pk


class SharedMeal(Base):
    __tablename__ = "shared_meals"
    id: Mapped[uuid.UUID] = uuid_pk()
    owner_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    title: Mapped[str] = mapped_column(sa.Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())


class SharedMealItem(Base):
    __tablename__ = "shared_meal_items"
    __table_args__ = (sa.CheckConstraint("source_kind IN ('cook', 'meal')", name="source_kind_values"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    shared_meal_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("shared_meals.id", ondelete="CASCADE"), nullable=False)
    source_kind: Mapped[str] = mapped_column(sa.Text, nullable=False)
    source_ref: Mapped[str] = mapped_column(sa.Text, nullable=False)
    name: Mapped[str] = mapped_column(sa.Text, nullable=False)
    made_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    ingredients: Mapped[list[dict]] = mapped_column(JSONB, nullable=False, server_default=sa.text("'[]'::jsonb"))


class SharedMealInvite(Base):
    __tablename__ = "shared_meal_invites"
    __table_args__ = (sa.UniqueConstraint("code_hash", name="code_hash"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    shared_meal_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("shared_meals.id", ondelete="CASCADE"), nullable=False)
    code_hash: Mapped[str] = mapped_column(sa.Text, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    used_by: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid, nullable=True)
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())


class SharedMealMember(Base):
    __tablename__ = "shared_meal_members"
    __table_args__ = (sa.CheckConstraint("role IN ('OWNER', 'MEMBER')", name="role_values"),
                      sa.UniqueConstraint("shared_meal_id", "user_id", name="shared_meal_id"))
    id: Mapped[uuid.UUID] = uuid_pk()
    shared_meal_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("shared_meals.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    role: Mapped[str] = mapped_column(sa.Text, nullable=False)
    label: Mapped[str] = mapped_column(sa.Text, nullable=False)
    joined_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())
    health_share_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)


class SharedMealIntake(Base):
    __tablename__ = "shared_meal_intakes"
    __table_args__ = (
        sa.CheckConstraint("status IN ('EATEN', 'PARTIAL', 'NOT_EATEN', 'UNKNOWN')", name="status_values"),
        sa.CheckConstraint("precision IN ('EXACT', 'RANGE', 'DATE', 'UNKNOWN')", name="precision_values"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    member_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("shared_meal_members.id", ondelete="CASCADE"), nullable=False)
    item_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("shared_meal_items.id", ondelete="CASCADE"), nullable=False)
    status: Mapped[str] = mapped_column(sa.Text, nullable=False)
    precision: Mapped[str] = mapped_column(sa.Text, nullable=False, server_default="UNKNOWN")
    eaten_earliest: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    eaten_latest: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    own_meal_log_id: Mapped[uuid.UUID | None] = mapped_column(sa.ForeignKey("meal_logs.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())
    superseded_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)


class SharedMealGuestLink(Base):
    """M5 (0031): 앱 설치 없이 웹에서 참여하는 확인 링크. 토큰 원문은 저장하지 않는다(sha256). 1회 응답, 만료·취소."""
    __tablename__ = "shared_meal_guest_links"
    __table_args__ = (sa.UniqueConstraint("token_hash", name="token_hash"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    shared_meal_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("shared_meals.id", ondelete="CASCADE"), nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    token_hash: Mapped[str] = mapped_column(sa.Text, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    used_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())


class SharedMealGuestResponse(Base):
    """M5 (0031): 웹 링크로 받은 본인 응답. 일반 식사 동의(general_consent_at)와 건강정보 동의(health_consent_at)를 따로 둔다.
    건강정보(wellbeing·symptoms·onset_at)는 건강정보 동의가 있을 때만(DB 제약). health_share_at 이 있을 때만 만든 사람에게 보인다.
    관리 토큰(sha256)으로 본인이 고치기·지우기(실제 삭제)·건강정보 철회."""
    __tablename__ = "shared_meal_guest_responses"
    __table_args__ = (
        sa.UniqueConstraint("manage_hash", name="manage_hash"),
        sa.UniqueConstraint("link_id", name="link_id"),
        sa.CheckConstraint("wellbeing IS NULL OR wellbeing IN ('OK', 'UNCOMFORTABLE', 'DK', 'DECLINE')", name="wellbeing_values"),
        sa.CheckConstraint("(health_consent_at IS NOT NULL) OR (wellbeing IS NULL AND symptoms IS NULL AND onset_at IS NULL AND health_share_at IS NULL)",
                           name="health_needs_consent"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    link_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("shared_meal_guest_links.id", ondelete="CASCADE"), nullable=False)
    shared_meal_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("shared_meals.id", ondelete="CASCADE"), nullable=False)
    manage_hash: Mapped[str] = mapped_column(sa.Text, nullable=False)
    label: Mapped[str] = mapped_column(sa.Text, nullable=False)
    general_consent_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)
    # [{"item_id": str, "status": EATEN|PARTIAL|NOT_EATEN|DK, "eaten_at": iso|None}] — 응답 안 한 음식은 행 없음(미확인)
    intakes: Mapped[list[dict]] = mapped_column(JSONB, nullable=False, server_default=sa.text("'[]'::jsonb"))
    health_consent_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    health_share_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    wellbeing: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    symptoms: Mapped[list[str] | None] = mapped_column(JSONB(none_as_null=True), nullable=True)
    onset_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    observed_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())
    updated_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)
