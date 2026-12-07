"""recipe_recommendations, recipe_recommendation_events, user_actions.recipe_recommendation_id

요리 추천도 Eat-First 와 같은 로깅 계약(docs/mvp-v0_1-freeze.md 8)을 따른다:
순위 + feature_snapshot 을 계산 시점에 저장, 화면에 보인 시각은 shown_at,
펼침·유튜브 클릭은 events, '이 요리 했어요' 는 user_actions.recipe_recommendation_id.

Revision ID: 0010_recipe_recommendations
Revises: 0009_ingredient_prices
Create Date: 2026-09-30
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID

revision: str = "0010_recipe_recommendations"
down_revision: Union[str, None] = "0009_ingredient_prices"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "recipe_recommendations",
        sa.Column("id", PGUUID(as_uuid=True), nullable=False),
        sa.Column("recommendation_batch_id", PGUUID(as_uuid=True), nullable=False),
        sa.Column("user_id", PGUUID(as_uuid=True), nullable=False),
        sa.Column("recipe_id", PGUUID(as_uuid=True), nullable=False),
        sa.Column("rank", sa.Integer(), nullable=False),
        sa.Column("style", sa.Text(), nullable=True),
        sa.Column("algorithm_version", sa.Text(), nullable=False),
        sa.Column("feature_snapshot", JSONB(), nullable=False),
        sa.Column("snapshot_schema_version", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("shown_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("rank >= 1", name=op.f("ck_recipe_recommendations_rank_positive")),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_recipe_recommendations_user_id_users"),
                                ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["recipe_id"], ["recipes.id"], name=op.f("fk_recipe_recommendations_recipe_id_recipes"),
                                ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_recipe_recommendations")),
        sa.UniqueConstraint("recommendation_batch_id", "recipe_id", name=op.f("uq_batch_recipe")),
    )
    op.create_index(op.f("ix_recipe_recommendations_recommendation_batch_id"), "recipe_recommendations",
                    ["recommendation_batch_id"])
    op.create_index(op.f("ix_recipe_recommendations_recipe_id"), "recipe_recommendations", ["recipe_id"])
    op.create_index("ix_recipe_recommendations_user_created", "recipe_recommendations", ["user_id", "created_at"])

    op.create_table(
        "recipe_recommendation_events",
        sa.Column("id", PGUUID(as_uuid=True), nullable=False),
        sa.Column("recipe_recommendation_id", PGUUID(as_uuid=True), nullable=False),
        sa.Column("user_id", PGUUID(as_uuid=True), nullable=False),
        sa.Column(
            "event_type",
            sa.Enum("EXPANDED", "YOUTUBE_OPENED", name="recipe_event_type", native_enum=False, create_constraint=True),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["recipe_recommendation_id"], ["recipe_recommendations.id"],
            name=op.f("fk_recipe_rec_events_recipe_rec_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_recipe_recommendation_events_user_id_users"),
                                ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_recipe_recommendation_events")),
    )
    op.create_index(op.f("ix_recipe_recommendation_events_recipe_recommendation_id"), "recipe_recommendation_events",
                    ["recipe_recommendation_id"])
    op.create_index("ix_recipe_recommendation_events_user_created", "recipe_recommendation_events",
                    ["user_id", "created_at"])

    op.add_column("user_actions", sa.Column("recipe_recommendation_id", PGUUID(as_uuid=True), nullable=True))
    op.create_foreign_key(
        op.f("fk_user_actions_recipe_rec_id"), "user_actions",
        "recipe_recommendations", ["recipe_recommendation_id"], ["id"], ondelete="SET NULL",
    )
    op.create_index(op.f("ix_user_actions_recipe_recommendation_id"), "user_actions", ["recipe_recommendation_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_user_actions_recipe_recommendation_id"), table_name="user_actions")
    op.drop_constraint(op.f("fk_user_actions_recipe_rec_id"), "user_actions",
                       type_="foreignkey")
    op.drop_column("user_actions", "recipe_recommendation_id")
    op.drop_index("ix_recipe_recommendation_events_user_created", table_name="recipe_recommendation_events")
    op.drop_index(op.f("ix_recipe_recommendation_events_recipe_recommendation_id"),
                  table_name="recipe_recommendation_events")
    op.drop_table("recipe_recommendation_events")
    op.drop_index("ix_recipe_recommendations_user_created", table_name="recipe_recommendations")
    op.drop_index(op.f("ix_recipe_recommendations_recipe_id"), table_name="recipe_recommendations")
    op.drop_index(op.f("ix_recipe_recommendations_recommendation_batch_id"), table_name="recipe_recommendations")
    op.drop_table("recipe_recommendations")
