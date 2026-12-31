"""임박 재료 요리 추천 응답."""

from __future__ import annotations

import uuid
from typing import Literal
from decimal import Decimal

from pydantic import model_validator, BaseModel, Field

from app.core.enums import RecipeEventType, RecipeSource


class RecipeUse(BaseModel):
    item_id: uuid.UUID
    name: str
    days_left: int | None
    urgent: bool
    amount: str  # 이 요리에 쓰는 양 (레시피 표기, 없으면 '')
    # M1.5: 남은 수량(모르면 None)·단위, 레시피 양을 이 재료 단위로 바꾼 '초안'(확인 전에는 저장하지 않음)
    remaining: Decimal | None = None
    unit: str | None = None
    draft_amount: Decimal | None = None


class PriceInfo(BaseModel):
    unit: str  # 구매 단위 (예: 1모(300~380g))
    low: int  # 원
    high: int
    survey_month: str  # YYYY-MM


class MissingIngredient(BaseModel):
    name: str
    amount: str  # 레시피에 쓰는 양
    price: PriceInfo | None  # 구매 단위 가격 (참가격). 가격표에 없는 재료는 None
    optional: bool  # 조금만 쓰는 양념/고명이라 안 사고 빼도 되는 재료
    # 사는 개수 안내 (예: '약 3개 (1개 약 70g)', app/services/buy_units.py). 가정 추정치 — 모르면 None
    buy_hint: str | None
    # 이 레시피에 필요한 만큼 살 때 예상 금액(원). 참가격 단위가 '100g' 처럼 무게당 가격이면 필요한 g 에 비례해
    # 계산하고(올림, 10원 단위), 봉지·팩 단위 가격이면 한 단위 가격 그대로. 가격 모르면 None
    cost_low: int | None = None
    cost_high: int | None = None
    # 사는 값(cost) 중 이 레시피에 실제로 쓰는 양만큼의 금액(원, 10원 올림). 묶음 단위('1망(1.5kg)', '4kg', '10개')도
    # 쓰는 비율로 나눈 근사치. 비율을 모르면 cost 와 같다. 가격 모르면 None
    use_low: int | None = None
    use_high: int | None = None
    # 사면 남는 재료일 때: 이 재료 하나만 더 있으면 되는 다른 요리 수와 이름(최대 3개). 남지 않거나 모르면 0 / []
    leftover_count: int = 0
    leftover_names: list[str] = Field(default_factory=list)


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
    # 위 금액 중 이 요리에 실제로 쓰는 양만큼 (MissingIngredient.use_low/high 합). 가격 아는 재료가 없으면 None
    missing_use_low: int | None = None
    missing_use_high: int | None = None
    missing_unpriced: int  # 가격을 모르는 '더 필요' 재료 수 (빼도 되는 양념은 세지 않음)
    tags: list[str]
    easy: bool  # 재료 수·조리 단계 적은 '쉬운 요리' (app/services/recipes.py is_easy)
    attribution: str
    # POST /recipes/suggest 로 받았을 때만: 이 카드의 노출 기록 id (펼침·유튜브·요리했어요에 같이 보낸다)
    recommendation_id: uuid.UUID | None = None


class RecipeBatch(BaseModel):
    """POST /recipes/suggest 응답. 화면에 그린 뒤 /recipes/batches/{batch_id}/shown 을 불러야 노출로 집계."""

    batch_id: uuid.UUID
    algorithm_version: str
    suggestions: list[RecipeSuggestion]


class RecipeEventRequest(BaseModel):
    event_type: RecipeEventType


class ItemUseIn(BaseModel):
    """M1.5: 재고 하나를 얼마나 썼는지. ALL(남은 것 모두) / AMOUNT(확인한 양) / UNKNOWN(양 모름)."""

    item_id: uuid.UUID
    mode: Literal["ALL", "AMOUNT", "UNKNOWN"] = "ALL"
    amount: Decimal | None = Field(default=None, gt=0, le=100000)
    unit: str | None = Field(default=None, max_length=20)
    from_recipe: bool = False  # 레시피 양 초안을 사용자가 그대로 확인함


class CookedRequest(BaseModel):
    # 이 요리에 쓴 냉장고 음식 (앱은 카드의 '냉장고' 재료를 기본으로 모두 보낸다) — 모두 '다 씀'
    item_ids: list[uuid.UUID] = Field(default_factory=list, max_length=30)
    # M1.5: 재료별 사용량(있으면 item_ids 대신). 같은 재고를 두 번 넣을 수 없다
    uses: list[ItemUseIn] = Field(default_factory=list, max_length=30)
    # 추천 카드를 거쳐 왔으면 그 카드의 노출 기록 id (귀속 집계용). 없으면 비귀속
    recommendation_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _one_of(self) -> "CookedRequest":
        if not self.item_ids and not self.uses:
            raise ValueError("쓴 재료를 하나 이상 골라 주세요.")
        ids = [u.item_id for u in self.uses] + list(self.item_ids)
        if len(ids) != len(set(ids)):
            raise ValueError("같은 재료를 두 번 넣을 수 없어요.")
        return self


class UseOut(BaseModel):
    item_id: uuid.UUID
    name: str
    mode: str
    amount: Decimal | None
    unit: str | None
    remaining: Decimal | None  # None = 남은 양 모름
    status: str
    cost_low: int | None = None  # 쓴 양만큼 가격(참가격 범위, 추정) — 모르면 None
    cost_high: int | None = None


class CookedResponse(BaseModel):
    recipe_id: uuid.UUID
    consumed_item_ids: list[uuid.UUID]
    cook_ref: str | None = None  # M1.1 섭취 확인용 조리 기록 묶음 id (첫 user_action id)
    uses: list[UseOut] = []  # M1.5
