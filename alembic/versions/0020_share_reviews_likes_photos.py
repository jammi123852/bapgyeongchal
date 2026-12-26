"""이웃 나눔 2단계: 후기·매너 온도, 찜, 사진, 새 후기 배지

share_posts.completed_with(받은 사람)·photo_name, share_post_likes, share_reviews, users.share_reviews_seen_at.
원작 이웃냉장고(https://github.com/minu2246/NeighborFridge) migrations 005~008 을 옮긴 것.

Revision ID: 0020_share_reviews_likes_photos
Revises: 0019_neighbor_share
Create Date: 2026-11-24
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID

revision: str = "0020_share_reviews_likes_photos"
down_revision: Union[str, None] = "0019_neighbor_share"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("share_posts", sa.Column("completed_with", PGUUID(as_uuid=True), nullable=True))
    op.create_foreign_key(op.f("fk_share_posts_completed_with_users"), "share_posts", "users",
                          ["completed_with"], ["id"], ondelete="SET NULL")
    op.add_column("share_posts", sa.Column("photo_name", sa.String(40), nullable=True))
    op.add_column("users", sa.Column("share_reviews_seen_at", sa.DateTime(timezone=True), nullable=True))

    op.create_table(
        "share_post_likes",
        sa.Column("user_id", PGUUID(as_uuid=True), nullable=False),
        sa.Column("post_id", PGUUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_share_post_likes_user_id_users"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["post_id"], ["share_posts.id"], name=op.f("fk_share_post_likes_post_id_share_posts"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id", "post_id", name=op.f("pk_share_post_likes")),
    )
    op.create_table(
        "share_reviews",
        sa.Column("id", PGUUID(as_uuid=True), nullable=False),
        sa.Column("post_id", PGUUID(as_uuid=True), nullable=False),
        sa.Column("reviewer_id", PGUUID(as_uuid=True), nullable=False),
        sa.Column("reviewee_id", PGUUID(as_uuid=True), nullable=False),
        sa.Column("rating", sa.SmallInteger(), nullable=False),
        sa.Column("praises", JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("rating IN (-1, 1, 2)", name=op.f("ck_share_reviews_rating_value")),
        sa.CheckConstraint("reviewer_id <> reviewee_id", name=op.f("ck_share_reviews_not_self")),
        sa.ForeignKeyConstraint(["post_id"], ["share_posts.id"], name=op.f("fk_share_reviews_post_id_share_posts"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reviewer_id"], ["users.id"], name=op.f("fk_share_reviews_reviewer_id_users"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reviewee_id"], ["users.id"], name=op.f("fk_share_reviews_reviewee_id_users"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_share_reviews")),
        sa.UniqueConstraint("post_id", "reviewer_id", name=op.f("uq_share_reviews_post_reviewer")),
    )
    op.create_index("ix_share_reviews_reviewee", "share_reviews", ["reviewee_id"])


def downgrade() -> None:
    op.drop_index("ix_share_reviews_reviewee", table_name="share_reviews")
    op.drop_table("share_reviews")
    op.drop_table("share_post_likes")
    op.drop_column("users", "share_reviews_seen_at")
    op.drop_column("share_posts", "photo_name")
    op.drop_constraint(op.f("fk_share_posts_completed_with_users"), "share_posts", type_="foreignkey")
    op.drop_column("share_posts", "completed_with")
