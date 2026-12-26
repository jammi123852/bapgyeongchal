"""이웃 나눔 (친구 프로젝트 이웃냉장고 NeighborFridge 기능을 밥경찰 서버로 옮김, 2026-11-24).

원작: https://github.com/minu2246/NeighborFridge (NestJS·PostGIS). 여기서는 같은 기능을 FastAPI·SQLAlchemy 로 다시 구현했다.
- 위치는 집 주소 대신 동네 이름 + 약 100m 단위로 반올림한 좌표만 저장하고, 다른 사람에게는 거리(km)만 보여준다.
- 소비기한이 지난 음식은 올릴 수 없고, 지난 게시물은 목록에서 빠진다(안전 원칙: 기한 지난 음식을 권하지 않는다).
- 채팅 메시지 순서는 seq(IDENTITY) 로 고정한다 — 한 트랜잭션 안의 now() 는 같을 수 있다.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.enums import MeetStatus, SharePostStatus, TradeType
from app.db.base import Base, TimestampMixin, enum_column, uuid_pk


class SharePost(TimestampMixin, Base):
    __tablename__ = "share_posts"
    __table_args__ = (
        sa.Index("ix_share_posts_status_expiry", "status", "expiry_date"),
        sa.Index("ix_share_posts_neighborhood", "neighborhood_name"),
        sa.CheckConstraint("weight_grams IS NULL OR weight_grams > 0", name="weight_positive"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    # 냉장고에서 바로 올린 경우 그 재고 (재고를 지워도 게시물은 남는다)
    inventory_item_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("inventory_items.id", ondelete="SET NULL"), nullable=True
    )
    item_name: Mapped[str] = mapped_column(sa.String(60), nullable=False)
    description: Mapped[str | None] = mapped_column(sa.String(500), nullable=True)
    expiry_date: Mapped[date] = mapped_column(sa.Date, nullable=False)
    trade_type: Mapped[TradeType] = mapped_column(enum_column(TradeType, "trade_type"), nullable=False)
    status: Mapped[SharePostStatus] = mapped_column(
        enum_column(SharePostStatus, "share_post_status"), nullable=False, server_default=SharePostStatus.ACTIVE.value
    )
    # 올린 사람 동네 (게시 시점 값 복사). 좌표는 약 100m 단위 반올림, 없으면 같은 동네 이름으로만 찾는다
    neighborhood_name: Mapped[str] = mapped_column(sa.String(40), nullable=False)
    latitude: Mapped[float | None] = mapped_column(sa.Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(sa.Float, nullable=True)
    place_name: Mapped[str | None] = mapped_column(sa.String(80), nullable=True)  # 만날 공공장소 (예: OO역 2번 출구)
    # 나눔 완료 때 올린 사람이 고른 받은 사람 (후기 대상). 채팅 밖에서 나눴으면 비어 있다 (migration 0020)
    completed_with: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # 사진 파일 이름 (무작위 32자 + .jpg/.png). 메타데이터(위치 등)는 저장 전에 지운다
    photo_name: Mapped[str | None] = mapped_column(sa.String(40), nullable=True)
    # 무게(g, 선택) — 나눔 완료한 무게로 탄소 절감을 추정한다. 알레르기 표시(식약처 코드, 포장지에서 읽거나 직접 고름)
    weight_grams: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    allergens: Mapped[list[str]] = mapped_column(JSONB, nullable=False, server_default=sa.text("'[]'::jsonb"))


class SharePostLike(Base):
    """찜 (관심 목록)."""

    __tablename__ = "share_post_likes"

    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    post_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("share_posts.id", ondelete="CASCADE"), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )


class ShareReview(Base):
    """거래 후기: 나눔 완료 뒤 두 사람이 서로 한 번씩. rating 2 최고예요 / 1 좋아요 / -1 별로예요."""

    __tablename__ = "share_reviews"
    __table_args__ = (
        sa.UniqueConstraint("post_id", "reviewer_id", name="uq_share_reviews_post_reviewer"),
        sa.CheckConstraint("rating IN (-1, 1, 2)", name="rating_value"),
        sa.CheckConstraint("reviewer_id <> reviewee_id", name="not_self"),
        sa.Index("ix_share_reviews_reviewee", "reviewee_id"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    post_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("share_posts.id", ondelete="CASCADE"), nullable=False)
    reviewer_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    reviewee_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    rating: Mapped[int] = mapped_column(sa.SmallInteger, nullable=False)
    praises: Mapped[list[str]] = mapped_column(JSONB, nullable=False, server_default=sa.text("'[]'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )


class ChatRoom(Base):
    __tablename__ = "chat_rooms"
    __table_args__ = (
        sa.UniqueConstraint("post_id", "requester_id", name="uq_chat_rooms_post_requester"),
        sa.CheckConstraint("owner_id <> requester_id", name="not_self"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    post_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("share_posts.id", ondelete="CASCADE"), nullable=False)
    owner_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    requester_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    meet_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    meet_place: Mapped[str | None] = mapped_column(sa.String(80), nullable=True)
    meet_status: Mapped[MeetStatus | None] = mapped_column(enum_column(MeetStatus, "meet_status"), nullable=True)
    meet_proposed_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )


class ChatMessage(Base):
    __tablename__ = "chat_messages"
    __table_args__ = (
        sa.CheckConstraint("char_length(body) BETWEEN 1 AND 1000", name="body_length"),
        sa.Index("ix_chat_messages_room_seq", "room_id", "seq"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    room_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("chat_rooms.id", ondelete="CASCADE"), nullable=False)
    sender_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    body: Mapped[str] = mapped_column(sa.Text, nullable=False)
    seq: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(always=False), nullable=False, unique=True)
    sent_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())
    read_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
