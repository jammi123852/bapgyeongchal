"""재고 라우트: 등록 / 목록 / 상세 / 수정 / 삭제(soft)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.enums import ExpirySource, InventoryStatus, StorageType
from app.db.session import get_db
from app.models import InventoryItem, User
from app.schemas.inventory import (
    ActionRequest,
    ActionResponse,
    InventoryItemCreate,
    InventoryItemResponse,
    InventoryItemUpdate,
)
from app.services import inventory as inventory_service
from app.services.actions import ActionError, record_action, undo_action
from app.services.demo import DemoNotAllowed, seed_demo

router = APIRouter(prefix="/inventory", tags=["inventory"])


def get_owned_item(
    item_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> InventoryItem:
    """내 재고만 찾는다. 다른 사용자의 재고와 삭제된 재고는 404."""
    item = inventory_service.get_item(db, user, item_id)
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="재고를 찾을 수 없습니다.")
    return item


@router.post("", response_model=InventoryItemResponse, status_code=status.HTTP_201_CREATED)
def create_item(
    body: InventoryItemCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> InventoryItem:
    item = inventory_service.create_item(db, user, body.model_dump())
    db.commit()
    return item


@router.post("/demo", response_model=list[InventoryItemResponse], status_code=status.HTTP_201_CREATED)
def create_demo_items(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[InventoryItem]:
    """시연용 예시 냉장고. 재고 기록이 한 번도 없던 계정에만 넣는다 (실사용 기록과 섞이지 않게)."""
    try:
        items = seed_demo(db, user)
    except DemoNotAllowed:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail="이미 음식을 넣은 적이 있는 냉장고에는 예시를 채울 수 없어요.") from None
    db.commit()
    return items


@router.get("", response_model=list[InventoryItemResponse])
def list_items(
    status_filter: InventoryStatus | None = Query(default=InventoryStatus.ACTIVE, alias="status"),
    include_all: bool = Query(default=False, description="true 면 상태와 무관하게 전부"),
    storage: StorageType | Literal["NONE"] | None = Query(
        default=None, description="보관위치 필터: FRIDGE / FREEZER / PANTRY / NONE(안 고름). 없으면 전부"
    ),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[InventoryItem]:
    return inventory_service.list_items(db, user, None if include_all else status_filter, storage)


@router.get("/{item_id}", response_model=InventoryItemResponse)
def get_item(item: InventoryItem = Depends(get_owned_item)) -> InventoryItem:
    return item


@router.patch("/{item_id}", response_model=InventoryItemResponse)
def update_item(
    body: InventoryItemUpdate,
    item: InventoryItem = Depends(get_owned_item),
    db: Session = Depends(get_db),
) -> InventoryItem:
    changes = body.model_dump(exclude_unset=True)
    if "custom_name" in changes and changes["custom_name"] is None:
        raise HTTPException(status_code=422, detail="이름은 비울 수 없습니다.")
    if "expiry_date" in changes:
        # 수정 화면에서 날짜를 바꾸면 사람이 정한 값이다 (OCR 정확도 측정용 구분).
        changes["expiry_source"] = ExpirySource.MANUAL
    # M1.5: 처음 수량을 고쳤고 아직 요리에 쓴 기록이 없으면 남은 수량도 같이 맞춘다(쓴 기록이 있으면 그대로 — 지어내지 않음)
    if "quantity" in changes and "quantity_remaining" not in changes:
        from app.services.item_use import has_uses
        if not has_uses(db, item) and (item.remaining_ratio is None or item.remaining_ratio == 1):
            changes["quantity_remaining"] = changes["quantity"]
    if changes.get("quantity_remaining") is not None and (changes.get("quantity", item.quantity) is None
                                                          or changes["quantity_remaining"] > changes.get("quantity", item.quantity)):
        raise HTTPException(status_code=422, detail="남은 양은 처음 수량보다 클 수 없어요.")
    inventory_service.apply_changes(db, item, changes)
    db.commit()
    db.refresh(item)
    return item


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_item(
    item: InventoryItem = Depends(get_owned_item),
    db: Session = Depends(get_db),
) -> Response:
    inventory_service.soft_delete_item(db, item)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{item_id}/actions", response_model=ActionResponse, status_code=status.HTTP_201_CREATED)
def create_action(
    body: ActionRequest,
    item: InventoryItem = Depends(get_owned_item),
    db: Session = Depends(get_db),
) -> ActionResponse:
    """먹음 / 일부 먹음 / 버림 / 기한 지남 을 한 번에 기록한다."""
    try:
        action = record_action(
            db,
            item,
            body.action_type,
            remaining_ratio=body.remaining_ratio,
            recommendation_id=body.recommendation_id,
        )
    except ActionError as exc:
        db.rollback()
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from None
    db.commit()
    db.refresh(item)
    return ActionResponse(action_id=action.id, item=InventoryItemResponse.model_validate(item))


@router.post("/{item_id}/actions/{action_id}/undo", response_model=InventoryItemResponse)
def undo_item_action(
    action_id: uuid.UUID,
    item: InventoryItem = Depends(get_owned_item),
    db: Session = Depends(get_db),
) -> InventoryItem:
    """방금 한 원탭 기록을 되돌린다. 이 재고의 가장 최근 기록이고, 10분 안일 때만 된다.

    상태와 남은 양을 그 기록 이전 값으로 되돌린다 (기록 자체는 지우지 않고 undone_at 만 남겨
    성적표·추천 지표 집계에서 뺀다).
    """
    try:
        undo_action(db, item, action_id, datetime.now(UTC))
    except ActionError as exc:
        db.rollback()
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from None
    db.commit()
    db.refresh(item)
    return item
