"""재고(InventoryItem) 요청/응답 스키마.

등록 마찰을 줄이기 위해 필수 입력은 이름 하나다. 소비기한은 입력을 권장하지만
모르는 식품(반찬 등)도 저장할 수 있게 비워둘 수 있다. 이 경우 Eat-First 에서
'소비기한이 등록되지 않았어요' 이유와 함께 맨 뒤로 간다.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.enums import ExpirySource, FoodKind, InventoryStatus, StorageType, UserActionType

NAME_MAX_LENGTH = 100


def _clean_ingredient_list(value: list[str] | None) -> list[str] | None:
    """주재료: 앞뒤 공백 제거, 빈 값·중복 제거, 한 개 20자까지. 다 비면 None."""
    if value is None:
        return None
    out: list[str] = []
    for raw in value:
        name = raw.strip()
        if len(name) > 20:
            raise ValueError("주재료 이름은 20자까지예요.")
        if name and name not in out:
            out.append(name)
    return out or None


class InventoryItemCreate(BaseModel):
    custom_name: str = Field(min_length=1, max_length=NAME_MAX_LENGTH)
    expiry_date: date | None = None
    # 앱이 OCR 후보를 사용자 확인 뒤 그대로 저장하면 OCR, 손으로 입력·수정하면 MANUAL
    expiry_source: ExpirySource = ExpirySource.MANUAL
    # 아래는 접힌 영역의 선택 입력
    purchase_date: date | None = None
    opened_date: date | None = None
    storage_type: StorageType | None = None
    quantity: Decimal | None = Field(default=None, gt=0)
    quantity_unit: str | None = Field(default=None, max_length=20)
    # M1.5/M4: 제품 식별 정보(선택) — 회수 정보 대조용. 모르면 비워 둔다
    barcode: str | None = Field(default=None, max_length=32)
    manufacturer: str | None = Field(default=None, max_length=60)
    lot_no: str | None = Field(default=None, max_length=40)
    # 이름이 애매한 음식('엄마 반찬')의 종류·주재료 (선택)
    food_kind: FoodKind | None = None
    main_ingredients: list[str] | None = Field(default=None, max_length=8)

    @field_validator("main_ingredients")
    @classmethod
    def _clean_ingredients(cls, value: list[str] | None) -> list[str] | None:
        return _clean_ingredient_list(value)

    @field_validator("custom_name")
    @classmethod
    def _strip_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("이름을 입력해 주세요.")
        return value


class InventoryItemUpdate(BaseModel):
    """부분 수정. 보낸 필드만 바꾼다 (null 을 보내면 값을 지운다)."""

    custom_name: str | None = Field(default=None, min_length=1, max_length=NAME_MAX_LENGTH)
    expiry_date: date | None = None
    purchase_date: date | None = None
    opened_date: date | None = None
    storage_type: StorageType | None = None
    quantity: Decimal | None = Field(default=None, gt=0)
    quantity_unit: str | None = Field(default=None, max_length=20)
    # M1.5: 남은 양을 직접 고치기(사용량을 모를 때)
    quantity_remaining: Decimal | None = Field(default=None, ge=0)
    # M1.5/M4: 제품 식별 정보(선택) — 회수 정보 대조용. 모르면 비워 둔다
    barcode: str | None = Field(default=None, max_length=32)
    manufacturer: str | None = Field(default=None, max_length=60)
    lot_no: str | None = Field(default=None, max_length=40)
    food_kind: FoodKind | None = None
    main_ingredients: list[str] | None = Field(default=None, max_length=8)

    @field_validator("main_ingredients")
    @classmethod
    def _clean_ingredients(cls, value: list[str] | None) -> list[str] | None:
        return _clean_ingredient_list(value)

    @field_validator("custom_name")
    @classmethod
    def _strip_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("이름을 입력해 주세요.")
        return value


class InventoryItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    custom_name: str
    expiry_date: date | None
    expiry_source: ExpirySource
    purchase_date: date | None
    opened_date: date | None
    storage_type: StorageType | None
    quantity: Decimal | None
    quantity_unit: str | None
    food_kind: FoodKind | None
    main_ingredients: list[str] | None
    remaining_ratio: Decimal | None
    quantity_remaining: Decimal | None = None  # M1.5: None = 모름
    barcode: str | None = None
    manufacturer: str | None = None
    lot_no: str | None = None
    status: InventoryStatus
    created_at: datetime
    updated_at: datetime


class ActionRequest(BaseModel):
    """one-tap action. remaining_ratio 는 PARTIALLY_CONSUMED 에서만 쓴다.

    앱은 0.75 / 0.5 / 0.25 프리셋 버튼을 권장한다 (슬라이더는 마찰).
    """

    action_type: UserActionType
    remaining_ratio: Decimal | None = Field(default=None, max_digits=3, decimal_places=2)
    recommendation_id: uuid.UUID | None = None


class ActionResponse(BaseModel):
    action_id: uuid.UUID
    item: InventoryItemResponse
