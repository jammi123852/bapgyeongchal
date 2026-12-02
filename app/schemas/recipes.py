"""임박 재료 요리 추천 응답."""

from __future__ import annotations

import uuid

from pydantic import BaseModel, Field

from app.core.enums import RecipeSource


class RecipeUse(BaseModel):
    item_id: uuid.UUID
    name: str
    days_left: int | None
    urgent: bool
    amount: str  # 이 요리에 쓰는 양 (레시피 표기, 없으면 '')


class PriceInfo(BaseModel):
    unit: str  # 구매 단위 (예: 1모(300~380g))
    low: int  # 원
    high: int
    survey_month: str  # YYYY-MM


class MissingIngredient(BaseModel):
    name: str
    amount: str  # 레시피에 쓰는 양
    price: PriceInfo | None  # 구매 단위 가격 (참가격). 가격표에 없는 재료는 None


class StyleCount(BaseModel):
    style: str
    count: int


class RecipeSuggestion(BaseModel):
    recipe_id: uuid.UUID
    source: RecipeSource
    name: str
    category: str | None
    image_url: str | None
    url: str | None  # 유튜브 영상 주소 (식약처는 None)
    video_id: str | None
    channel_title: str | None
    steps: list[str] | None
    uses: list[RecipeUse]
    missing: list[MissingIngredient]
    # 더 사야 할 재료 중 가격을 아는 것만 더한 범위 (원). 가격 아는 재료가 없으면 None
    missing_price_low: int | None
    missing_price_high: int | None
    missing_unpriced: int  # 가격을 모르는 '더 필요' 재료 수
    tags: list[str]
    attribution: str


class CookedRequest(BaseModel):
    # 이 요리에 쓴 냉장고 음식 (앱은 카드의 '냉장고' 재료를 기본으로 모두 보낸다)
    item_ids: list[uuid.UUID] = Field(min_length=1, max_length=30)


class CookedResponse(BaseModel):
    recipe_id: uuid.UUID
    consumed_item_ids: list[uuid.UUID]
