"""RecipeRecommendation — 요리 추천 카드 1장의 노출 기록 (Recommendation 의 레시피판).

docs/mvp-v0_1-freeze.md 8 LOGGING_CONTRACT 를 요리 추천에도 적용한다.
- 추천을 계산한 시점에 순위와 feature_snapshot 을 한 번 저장하고 수정하지 않는다.
- 앱 화면에 실제로 보인 시각은 shown_at 에 따로 남긴다 (계산만 되고 안 보였으면 노출 아님).
- 펼침·유튜브 클릭은 RecipeRecommendationEvent, '이 요리 했어요' 는
  user_actions.recipe_recommendation_id 로 남긴다.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.enums import RecipeEventType
from app.db.base import Base, enum_column, uuid_pk


class RecipeRecommendation(Base):
    __tablename__ = "recipe_recommendations"
    __table_args__ = (
        sa.CheckConstraint("rank >= 1", name="rank_positive"),
        # 같은 batch 안에서 같은 레시피가 두 번 나올 수 없다.
        sa.UniqueConstraint("recommendation_batch_id", "recipe_id", name="uq_batch_recipe"),
        sa.Index("ix_recipe_recommendations_user_created", "user_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    recommendation_batch_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    recipe_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("recipes.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    rank: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    # 사용자가 고른 분류 칩 (없으면 전체)
    style: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    algorithm_version: Mapped[str] = mapped_column(sa.Text, nullable=False)
    feature_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    snapshot_schema_version: Mapped[str] = mapped_column(sa.Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    shown_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)


class RecipeRecommendationEvent(Base):
    __tablename__ = "recipe_recommendation_events"
    __table_args__ = (sa.Index("ix_recipe_recommendation_events_user_created", "user_id", "created_at"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    recipe_recommendation_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("recipe_recommendations.id", ondelete="CASCADE", name="fk_recipe_rec_events_recipe_rec_id"), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    event_type: Mapped[RecipeEventType] = mapped_column(
        enum_column(RecipeEventType, "recipe_event_type"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
