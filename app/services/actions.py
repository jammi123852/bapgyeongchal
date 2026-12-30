"""One-tap action 기록.

행동(UserActionType)과 결과 상태(InventoryStatus)를 분리해 둘 다 남긴다.

| 행동                | 결과 상태  | remaining_ratio      |
|---------------------|-----------|----------------------|
| CONSUMED            | CONSUMED  | 0                    |
| PARTIALLY_CONSUMED  | ACTIVE    | 사용자가 고른 값      |
| DISCARDED           | DISCARDED | 그대로 (버린 양 보존) |
| MARKED_EXPIRED      | EXPIRED   | 그대로               |
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from decimal import Decimal

import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.core.enums import Actor, InventoryStatus, UserActionType
from app.models import InventoryItem, Recommendation, UserAction
from app.services.inventory import apply_changes

RESULT_STATUS: dict[UserActionType, InventoryStatus] = {
    UserActionType.CONSUMED: InventoryStatus.CONSUMED,
    UserActionType.PARTIALLY_CONSUMED: InventoryStatus.ACTIVE,
    UserActionType.DISCARDED: InventoryStatus.DISCARDED,
    UserActionType.MARKED_EXPIRED: InventoryStatus.EXPIRED,
}

# 원탭 기록을 되돌릴 수 있는 시간 (2026-10-02 "원탭 기록 되돌리기").
UNDO_WINDOW = timedelta(minutes=10)


class ActionError(Exception):
    """요청이 현재 재고 상태와 맞지 않는다. status_code 는 API 응답 코드."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def record_action(
    db: Session,
    item: InventoryItem,
    action_type: UserActionType,
    remaining_ratio: Decimal | None = None,
    recommendation_id: uuid.UUID | None = None,
    recipe_id: uuid.UUID | None = None,
    recipe_recommendation_id: uuid.UUID | None = None,
) -> UserAction:
    if item.status != InventoryStatus.ACTIVE:
        raise ActionError(409, "이미 처리된 재고입니다.")

    if recommendation_id is not None:
        recommendation = db.get(Recommendation, recommendation_id)
        if (
            recommendation is None
            or recommendation.user_id != item.user_id
            or recommendation.inventory_item_id != item.id
        ):
            raise ActionError(422, "이 재고에 대한 추천이 아닙니다.")

    previous_ratio = item.remaining_ratio
    current = previous_ratio if previous_ratio is not None else Decimal("1")

    if action_type == UserActionType.PARTIALLY_CONSUMED:
        if remaining_ratio is None:
            raise ActionError(422, "남은 양을 선택해 주세요.")
        if not Decimal("0") < remaining_ratio < current:
            raise ActionError(422, "남은 양은 0보다 크고 지금 남은 양보다 작아야 합니다.")
        resulting_ratio = remaining_ratio
    elif remaining_ratio is not None:
        raise ActionError(422, "남은 양은 '일부 먹음'에서만 입력합니다.")
    elif action_type == UserActionType.CONSUMED:
        resulting_ratio = Decimal("0")
    else:
        resulting_ratio = previous_ratio

    action = UserAction(
        user_id=item.user_id,
        inventory_item_id=item.id,
        recommendation_id=recommendation_id,
        recipe_id=recipe_id,
        recipe_recommendation_id=recipe_recommendation_id,
        action_type=action_type,
        actor=Actor.USER,
        previous_remaining_ratio=previous_ratio,
        resulting_remaining_ratio=resulting_ratio,
    )
    db.add(action)
    apply_changes(
        db,
        item,
        {"status": RESULT_STATUS[action_type], "remaining_ratio": resulting_ratio},
    )
    db.flush()
    return action


def undo_action(db: Session, item: InventoryItem, action_id: uuid.UUID, now: datetime) -> UserAction:
    """가장 최근 원탭 기록을 10분 안에 되돌린다.

    record_action 은 item.status == ACTIVE 일 때만 기록을 남기므로, 되돌리기 전 상태는
    항상 ACTIVE 였다 — previous_remaining_ratio 와 함께 그대로 복원하면 된다.
    행을 지우지 않고 undone_at 만 남기는 이유: 지우면 '그때 다 먹었다고 기록했었다' 는
    사실 자체가 사라져 성적표·추천 지표가 조용히 바뀐다. 집계 쪽에서 undone_at 이 있는
    행을 빼는 쪽이 감사 추적을 남기면서 지표를 정직하게 유지한다.
    """
    action = db.get(UserAction, action_id)
    if action is None or action.inventory_item_id != item.id or action.user_id != item.user_id:
        raise ActionError(404, "되돌릴 기록을 찾을 수 없습니다.")
    if action.undone_at is not None:
        raise ActionError(409, "이미 되돌린 기록이에요.")

    latest_id = db.scalar(
        sa.select(UserAction.id)
        .where(UserAction.inventory_item_id == item.id, UserAction.undone_at.is_(None))
        .order_by(UserAction.seq.desc())
        .limit(1)
    )
    if latest_id != action.id:
        raise ActionError(409, "가장 최근 기록만 되돌릴 수 있어요.")
    if now - action.created_at > UNDO_WINDOW:
        raise ActionError(409, "되돌릴 수 있는 시간(10분)이 지났어요.")

    apply_changes(
        db,
        item,
        {"status": InventoryStatus.ACTIVE, "remaining_ratio": action.previous_remaining_ratio},
    )
    # M1.5: 요리 사용량 기록이 있으면 남은 수량도 그 전 값으로 되돌린다
    from app.models import ItemUse
    use = db.scalar(sa.select(ItemUse).where(ItemUse.user_action_id == action.id))
    if use is not None:
        item.quantity_remaining = use.prev_remaining
        db.delete(use)
    action.undone_at = now
    db.flush()
    return action
