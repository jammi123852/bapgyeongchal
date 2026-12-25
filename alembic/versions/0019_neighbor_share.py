"""이웃 나눔: users 나눔 프로필, share_posts, chat_rooms, chat_messages

친구 프로젝트 이웃냉장고(https://github.com/minu2246/NeighborFridge)의 핵심 기능(나눔 게시물·동네 거리 조회·
1:1 채팅·거래 약속)을 밥경찰 서버로 옮긴다. PostGIS 대신 좌표 두 칸 + 서버 계산(하버사인)을 쓴다 — 동네 단위
규모라 충분하고, DB 이미지를 바꾸지 않아도 된다.

Revision ID: 0019_neighbor_share
Revises: 0018_user_demo_seeded
Create Date: 2026-11-24
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID as PGUUID

revision: str = "0019_neighbor_share"
down_revision: Union[str, None] = "0018_user_demo_seeded"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _enum(name: str, *values: str) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, create_constraint=True)


def upgrade() -> None:
    op.add_column("users", sa.Column("nickname", sa.String(20), nullable=True))
    op.add_column("users", sa.Column("neighborhood_name", sa.String(40), nullable=True))
    op.add_column("users", sa.Column("home_latitude", sa.Float(), nullable=True))
    op.add_column("users", sa.Column("home_longitude", sa.Float(), nullable=True))
    op.add_column("users", sa.Column("search_radius_km", sa.SmallInteger(), server_default="3", nullable=False))

    op.create_table(
        "share_posts",
        sa.Column("id", PGUUID(as_uuid=True), nullable=False),
        sa.Column("user_id", PGUUID(as_uuid=True), nullable=False),
        sa.Column("inventory_item_id", PGUUID(as_uuid=True), nullable=True),
        sa.Column("item_name", sa.String(60), nullable=False),
        sa.Column("description", sa.String(500), nullable=True),
        sa.Column("expiry_date", sa.Date(), nullable=False),
        sa.Column("trade_type", _enum("trade_type", "SHARE", "TRADE", "FREE_MEAL"), nullable=False),
        sa.Column("status", _enum("share_post_status", "ACTIVE", "RESERVED", "COMPLETED", "EXPIRED", "DELETED"),
                  server_default="ACTIVE", nullable=False),
        sa.Column("neighborhood_name", sa.String(40), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=True),
        sa.Column("longitude", sa.Float(), nullable=True),
        sa.Column("place_name", sa.String(80), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_share_posts_user_id_users"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["inventory_item_id"], ["inventory_items.id"],
                                name=op.f("fk_share_posts_inventory_item_id_inventory_items"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_share_posts")),
    )
    op.create_index("ix_share_posts_status_expiry", "share_posts", ["status", "expiry_date"])
    op.create_index("ix_share_posts_neighborhood", "share_posts", ["neighborhood_name"])

    op.create_table(
        "chat_rooms",
        sa.Column("id", PGUUID(as_uuid=True), nullable=False),
        sa.Column("post_id", PGUUID(as_uuid=True), nullable=False),
        sa.Column("owner_id", PGUUID(as_uuid=True), nullable=False),
        sa.Column("requester_id", PGUUID(as_uuid=True), nullable=False),
        sa.Column("meet_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("meet_place", sa.String(80), nullable=True),
        sa.Column("meet_status", _enum("meet_status", "PROPOSED", "ACCEPTED"), nullable=True),
        sa.Column("meet_proposed_by", PGUUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("owner_id <> requester_id", name=op.f("ck_chat_rooms_not_self")),
        sa.ForeignKeyConstraint(["post_id"], ["share_posts.id"], name=op.f("fk_chat_rooms_post_id_share_posts"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], name=op.f("fk_chat_rooms_owner_id_users"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["requester_id"], ["users.id"], name=op.f("fk_chat_rooms_requester_id_users"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["meet_proposed_by"], ["users.id"], name=op.f("fk_chat_rooms_meet_proposed_by_users"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chat_rooms")),
        sa.UniqueConstraint("post_id", "requester_id", name=op.f("uq_chat_rooms_post_requester")),
    )

    op.create_table(
        "chat_messages",
        sa.Column("id", PGUUID(as_uuid=True), nullable=False),
        sa.Column("room_id", PGUUID(as_uuid=True), nullable=False),
        sa.Column("sender_id", PGUUID(as_uuid=True), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("seq", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("char_length(body) BETWEEN 1 AND 1000", name=op.f("ck_chat_messages_body_length")),
        sa.ForeignKeyConstraint(["room_id"], ["chat_rooms.id"], name=op.f("fk_chat_messages_room_id_chat_rooms"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["sender_id"], ["users.id"], name=op.f("fk_chat_messages_sender_id_users"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chat_messages")),
        sa.UniqueConstraint("seq", name=op.f("uq_chat_messages_seq")),
    )
    op.create_index("ix_chat_messages_room_seq", "chat_messages", ["room_id", "seq"])


def downgrade() -> None:
    op.drop_index("ix_chat_messages_room_seq", table_name="chat_messages")
    op.drop_table("chat_messages")
    op.drop_table("chat_rooms")
    op.drop_index("ix_share_posts_neighborhood", table_name="share_posts")
    op.drop_index("ix_share_posts_status_expiry", table_name="share_posts")
    op.drop_table("share_posts")
    for column in ("search_radius_km", "home_longitude", "home_latitude", "neighborhood_name", "nickname"):
        op.drop_column("users", column)
