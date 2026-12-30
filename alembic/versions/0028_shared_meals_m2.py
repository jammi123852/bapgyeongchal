"""M2: 함께 먹은 식사(공동 식사)·초대 코드·참여자·참여자별 실제 섭취·건강정보 공유 동의

- 일반 식사 공유(어떤 음식을 같이 먹었는지)와 건강정보 공유(본인 증상·식후 상태를 다른 참여자에게 보여 줌)를 분리한다.
- 건강정보는 각 참여자가 자기 계정에서 켠 경우(health_share_at)에만 보인다. 다른 사람의 건강정보를 대신 입력하는 표는 없다.
- 초대 코드는 원문을 저장하지 않고(sha256) 한 번만 쓰며 24시간 뒤 만료.
기존 행은 바꾸지 않는다.

Revision ID: 0028_shared_meals_m2
Revises: 0027_item_uses_m15
Create Date: 2026-11-28
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0028_shared_meals_m2"
down_revision: Union[str, None] = "0027_item_uses_m15"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _ts(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def upgrade() -> None:
    op.create_table(
        "shared_meals",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], name=op.f("fk_shared_meals_owner_id_users"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_shared_meals")),
    )
    op.create_table(
        "shared_meal_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("shared_meal_id", sa.Uuid(), nullable=False),
        sa.Column("source_kind", sa.Text(), nullable=False),
        sa.Column("source_ref", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        _ts("made_at"),
        sa.Column("ingredients", JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.CheckConstraint("source_kind IN ('cook', 'meal')", name=op.f("ck_shared_meal_items_source_kind_values")),
        sa.ForeignKeyConstraint(["shared_meal_id"], ["shared_meals.id"], name=op.f("fk_shared_meal_items_shared_meal_id_shared_meals"),
                                ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_shared_meal_items")),
    )
    op.create_table(
        "shared_meal_invites",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("shared_meal_id", sa.Uuid(), nullable=False),
        sa.Column("code_hash", sa.Text(), nullable=False),
        _ts("expires_at", False), _ts("used_at"),
        sa.Column("used_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["shared_meal_id"], ["shared_meals.id"], name=op.f("fk_shared_meal_invites_shared_meal_id_shared_meals"),
                                ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_shared_meal_invites")),
        sa.UniqueConstraint("code_hash", name=op.f("uq_shared_meal_invites_code_hash")),
    )
    op.create_table(
        "shared_meal_members",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("shared_meal_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("joined_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        _ts("health_share_at"),
        sa.CheckConstraint("role IN ('OWNER', 'MEMBER')", name=op.f("ck_shared_meal_members_role_values")),
        sa.ForeignKeyConstraint(["shared_meal_id"], ["shared_meals.id"], name=op.f("fk_shared_meal_members_shared_meal_id_shared_meals"),
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_shared_meal_members_user_id_users"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_shared_meal_members")),
        sa.UniqueConstraint("shared_meal_id", "user_id", name=op.f("uq_shared_meal_members_shared_meal_id")),
    )
    op.create_table(
        "shared_meal_intakes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("member_id", sa.Uuid(), nullable=False),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("precision", sa.Text(), nullable=False, server_default="UNKNOWN"),
        _ts("eaten_earliest"), _ts("eaten_latest"),
        sa.Column("own_meal_log_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        _ts("superseded_at"),
        sa.CheckConstraint("status IN ('EATEN', 'PARTIAL', 'NOT_EATEN', 'UNKNOWN')", name=op.f("ck_shared_meal_intakes_status_values")),
        sa.CheckConstraint("precision IN ('EXACT', 'RANGE', 'DATE', 'UNKNOWN')", name=op.f("ck_shared_meal_intakes_precision_values")),
        sa.ForeignKeyConstraint(["member_id"], ["shared_meal_members.id"], name=op.f("fk_shared_meal_intakes_member_id_shared_meal_members"),
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["item_id"], ["shared_meal_items.id"], name=op.f("fk_shared_meal_intakes_item_id_shared_meal_items"),
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["own_meal_log_id"], ["meal_logs.id"], name=op.f("fk_shared_meal_intakes_own_meal_log_id_meal_logs"),
                                ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_shared_meal_intakes")),
    )


def downgrade() -> None:
    for t in ("shared_meal_intakes", "shared_meal_members", "shared_meal_invites", "shared_meal_items", "shared_meals"):
        op.drop_table(t)
