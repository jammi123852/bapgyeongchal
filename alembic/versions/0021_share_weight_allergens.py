"""이웃 나눔 3단계: 무게(탄소 절감 추정)·알레르기 표시, 후기 배지 끄기

원작 이웃냉장고(https://github.com/minu2246/NeighborFridge) migrations 006(weight), 009(notify_reviews) 와
포장지 알레르기 표시를 옮긴 것.

Revision ID: 0021_share_weight_allergens
Revises: 0020_share_reviews_likes_photos
Create Date: 2026-11-24
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0021_share_weight_allergens"
down_revision: Union[str, None] = "0020_share_reviews_likes_photos"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("share_posts", sa.Column("weight_grams", sa.Integer(), nullable=True))
    op.create_check_constraint(op.f("ck_share_posts_weight_positive"), "share_posts", "weight_grams IS NULL OR weight_grams > 0")
    op.add_column("share_posts", sa.Column("allergens", JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False))
    op.add_column("users", sa.Column("share_notify_reviews", sa.Boolean(), server_default=sa.true(), nullable=False))


def downgrade() -> None:
    op.drop_column("users", "share_notify_reviews")
    op.drop_column("share_posts", "allergens")
    op.drop_constraint(op.f("ck_share_posts_weight_positive"), "share_posts", type_="check")
    op.drop_column("share_posts", "weight_grams")
