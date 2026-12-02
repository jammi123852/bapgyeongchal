"""임박 재료 요리 추천 라우트."""

from __future__ import annotations

import uuid

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.enums import RecipeSource, UserActionType
from app.db.session import get_db
from app.models import IngredientPrice, Recipe, User
from app.schemas.recipes import (
    CookedRequest,
    CookedResponse,
    MissingIngredient,
    PriceInfo,
    RecipeSuggestion,
    RecipeUse,
    StyleCount,
)
from app.services.actions import ActionError, record_action
from app.services.inventory import get_item
from app.services.price_map import price_key
from app.services.recipe_tags import STYLES
from app.services.recipes import style_counts, suggest

router = APIRouter(prefix="/recipes", tags=["recipes"])

ATTRIBUTION = {
    RecipeSource.FOODSAFETY: "식품의약품안전처 식품안전나라 조리식품 레시피",
    RecipeSource.YOUTUBE: "YouTube",
}


@router.get("/suggest", response_model=list[RecipeSuggestion])
def suggest_recipes(
    limit: int = Query(default=5, ge=1, le=20),
    style: str | None = Query(default=None, description="분류 칩 (예: 조림). 없으면 전체"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[RecipeSuggestion]:
    """곧 기한이 끝나는 냉장고 음식이 들어가는 요리. 임박 음식이 없으면 빈 목록."""
    if style is not None and style not in STYLES:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="알 수 없는 분류입니다.")
    prices = {p.key: p for p in db.scalars(sa.select(IngredientPrice))}

    def price_of(key: str) -> PriceInfo | None:
        mapped = price_key(key)
        row = prices.get(mapped) if mapped else None
        if row is None:
            return None
        return PriceInfo(unit=row.unit, low=row.price_low, high=row.price_high, survey_month=row.survey_month)

    out = []
    for s in suggest(db, user, limit, style):
        recipe = s.recipe
        is_youtube = recipe.source == RecipeSource.YOUTUBE
        missing = [MissingIngredient(name=m.name, amount=m.amount, price=price_of(m.key)) for m in s.missing]
        priced = [m.price for m in missing if m.price is not None]
        out.append(RecipeSuggestion(
            recipe_id=recipe.id,
            source=recipe.source,
            name=recipe.name,
            category=recipe.category,
            image_url=recipe.image_url,
            url=f"https://www.youtube.com/watch?v={recipe.external_id}" if is_youtube else None,
            video_id=recipe.external_id if is_youtube else None,
            channel_title=recipe.channel_title,
            steps=recipe.steps,
            uses=[RecipeUse(item_id=u.item.id, name=u.item.custom_name, days_left=u.days_left, urgent=u.urgent,
                            amount=u.amount)
                  for u in s.uses],
            missing=missing,
            missing_price_low=sum(p.low for p in priced) if priced else None,
            missing_price_high=sum(p.high for p in priced) if priced else None,
            missing_unpriced=len(missing) - len(priced),
            tags=recipe.tags or [],
            attribution=ATTRIBUTION[recipe.source],
        ))
    return out


@router.get("/styles", response_model=list[StyleCount])
def styles(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[StyleCount]:
    """분류 칩 목록과 칩마다 지금 만들 수 있는 요리 수 (앱에 보이는 순서)."""
    return [StyleCount(style=style, count=count) for style, count in style_counts(db, user).items()]


@router.post("/{recipe_id}/cooked", response_model=CookedResponse, status_code=status.HTTP_201_CREATED)
def cooked(
    recipe_id: uuid.UUID,
    body: CookedRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CookedResponse:
    """'이 요리 했어요': 고른 냉장고 음식을 한 번에 '다 먹음' 으로 기록한다.

    하나라도 실패하면(남의 음식·없는 음식·이미 처리된 음식) 전부 취소한다.
    """
    if db.get(Recipe, recipe_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="레시피를 찾을 수 없습니다.")
    item_ids = list(dict.fromkeys(body.item_ids))  # 중복 제거, 순서 유지
    try:
        for item_id in item_ids:
            item = get_item(db, user, item_id)
            if item is None:
                raise ActionError(404, "재고를 찾을 수 없습니다.")
            record_action(db, item, UserActionType.CONSUMED, recipe_id=recipe_id)
    except ActionError as exc:
        db.rollback()
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from None
    db.commit()
    return CookedResponse(recipe_id=recipe_id, consumed_item_ids=item_ids)
