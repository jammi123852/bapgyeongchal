"""요리 추천 기록 (docs/mvp-v0_1-freeze.md 8 LOGGING_CONTRACT 의 레시피판).

원칙: 로깅 없는 추천은 내보내지 않는다.
1. POST /recipes/suggest → 순위 계산, 카드마다 recipe_recommendations 1행 (shown_at = null)
2. 앱이 화면에 그린 뒤 POST /recipes/batches/{batch_id}/shown → shown_at
3. 카드 펼침·유튜브 클릭 → recipe_recommendation_events
4. '이 요리 했어요' → user_actions.recipe_recommendation_id

feature_snapshot 은 계산 시점에 한 번 저장하고 고치지 않는다 (냉장고·가격표는 나중에 바뀌므로 소급 불가).
추천 시스템 자신의 출력(과거 노출·무시 횟수)은 넣지 않는다 (feedback loop 방지, 8-2).
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.core.enums import RecipeEventType
from app.models import RecipeRecommendation, RecipeRecommendationEvent, User
from app.services.recipes import URGENT_DAYS, Suggestion, is_easy

ALGORITHM_VERSION = "recipe_rank_v1"  # app/services/recipes.py rank() 의 사전식 순위
# v2 (2026-10-03): recipe.easy 필드 추가 ('쉬운 요리' 칩·sort=easy, app/services/recipes.py is_easy)
SNAPSHOT_SCHEMA_VERSION = "2"


@dataclass(frozen=True)
class PricedCount:
    """카드의 '더 필요' 재료 중 가격을 아는 것 (라우트가 가격표로 계산해 넘긴다)."""

    priced: int
    low: int | None
    high: int | None


def build_snapshot(
    suggestion: Suggestion,
    rank: int,
    price: PricedCount,
    context: dict[str, Any],
    captured_at: datetime,
    local_now: datetime,
    algorithm_version: str = ALGORITHM_VERSION,
) -> dict[str, Any]:
    recipe = suggestion.recipe
    return {
        "snapshot_version": SNAPSHOT_SCHEMA_VERSION,
        "captured_at": captured_at.isoformat(),
        "local_date": local_now.date().isoformat(),
        "recipe": {
            "recipe_id": str(recipe.id),
            "source": recipe.source.value,
            "tags": list(recipe.tags or []),
            "easy": is_easy(recipe),
            "ingredient_count": len(recipe.ingredients),
            "uses": [
                {"inventory_item_id": str(u.item.id), "days_left": u.days_left, "urgent": u.urgent}
                for u in suggestion.uses
            ],
            "fridge_count": len(suggestion.uses),
            "urgent_count": suggestion.urgent_count,
            "missing_count": len(suggestion.missing),
            "missing_keys": [m.key for m in suggestion.missing],
            "missing_priced_count": price.priced,
            "missing_price_low": price.low,
            "missing_price_high": price.high,
        },
        "context": context,
        "algorithm": {"version": algorithm_version, "rank": rank},
    }


def create_batch(
    db: Session,
    user: User,
    suggestions: Sequence[Suggestion],
    prices: Sequence[PricedCount],
    style: str | None,
    context_counts: dict[str, Any],
    now: datetime | None = None,
    algorithm_version: str = ALGORITHM_VERSION,
) -> tuple[uuid.UUID, list[RecipeRecommendation]]:
    """카드마다 1행 저장. 추천이 없으면 아무것도 저장하지 않는다(빈 batch)."""
    captured_at = now or datetime.now(UTC)
    local_now = captured_at.astimezone(ZoneInfo(user.timezone))
    context = {
        "style_filter": style,
        **context_counts,
        "urgent_days": URGENT_DAYS,
        "weekday": local_now.weekday(),
        "hour_local": local_now.hour,
    }
    batch_id = uuid.uuid4()
    rows = []
    for rank, (suggestion, price) in enumerate(zip(suggestions, prices, strict=True), start=1):
        row = RecipeRecommendation(
            recommendation_batch_id=batch_id,
            user_id=user.id,
            recipe_id=suggestion.recipe.id,
            rank=rank,
            style=style,
            algorithm_version=algorithm_version,
            feature_snapshot=build_snapshot(suggestion, rank, price, context, captured_at, local_now,
                                            algorithm_version),
            snapshot_schema_version=SNAPSHOT_SCHEMA_VERSION,
        )
        db.add(row)
        rows.append(row)
    db.flush()
    return batch_id, rows


def mark_shown(db: Session, user: User, batch_id: uuid.UUID) -> int:
    """batch 의 노출 시각을 처음 한 번만 기록한다. 반환: 해당 batch 행 수 (0 이면 없는 batch)."""
    rows = list(db.scalars(sa.select(RecipeRecommendation).where(
        RecipeRecommendation.recommendation_batch_id == batch_id,
        RecipeRecommendation.user_id == user.id,
    )))
    shown_at = datetime.now(UTC)
    for row in rows:
        if row.shown_at is None:
            row.shown_at = shown_at
    db.flush()
    return len(rows)


def get_own(db: Session, user: User, recommendation_id: uuid.UUID) -> RecipeRecommendation | None:
    row = db.get(RecipeRecommendation, recommendation_id)
    return row if row is not None and row.user_id == user.id else None


def record_event(
    db: Session, user: User, row: RecipeRecommendation, event_type: RecipeEventType
) -> RecipeRecommendationEvent:
    event = RecipeRecommendationEvent(recipe_recommendation_id=row.id, user_id=user.id, event_type=event_type)
    db.add(event)
    db.flush()
    return event
