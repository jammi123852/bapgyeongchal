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


class MissingIngredient(BaseModel):
    name: str
    amount: str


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
    tags: list[str]
    attribution: str


class CookedRequest(BaseModel):
    # 이 요리에 쓴 냉장고 음식 (앱은 카드의 '냉장고' 재료를 기본으로 모두 보낸다)
    item_ids: list[uuid.UUID] = Field(min_length=1, max_length=30)


class CookedResponse(BaseModel):
    recipe_id: uuid.UUID
    consumed_item_ids: list[uuid.UUID]
