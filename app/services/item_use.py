"""M1.5 — 구매 단위(냉장고 재고) 부분 사용. 같은 구매분을 여러 요리에, 여러 구매분을 한 요리에 연결한다.

규칙
- 단위: 개(알 포함) / g·kg / ml·L 만 서로 환산한다. 무게와 부피, 개수와 무게는 합치거나 빼지 않는다(422).
- 남은 양보다 많이 차감하지 않는다(422). 같은 재고를 동시에 차감하면 행 잠금(SELECT … FOR UPDATE)으로 차례로 처리한다.
- 양을 모르면(UNKNOWN) 남은 수량을 '모름'(NULL)으로 바꾼다 — 추정값을 만들지 않는다.
- 레시피 양은 '초안'(draft_amount)일 뿐이다. 사용자가 확인해서 보낸 값만 AMOUNT 로 저장하고 from_recipe 로 표시한다.
- 과거 조리·과거 재고의 사용량은 만들지 않는다(마이그레이션에서 복원하지 않음).
- 남은 음식(leftovers)을 다시 먹는 기록은 여기를 거치지 않는다 → 원재료 재차감 없음.
"""

from __future__ import annotations

import re
import uuid
from decimal import ROUND_HALF_UP, Decimal

import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.core.enums import Actor, InventoryStatus, UserActionType
from app.models import InventoryItem, ItemUse, User, UserAction
from app.services.actions import ActionError, record_action
from app.services.inventory import apply_changes

# 단위 → (차원, 기준 단위, 배수)
UNITS: dict[str, tuple[str, str, Decimal]] = {
    "개": ("count", "개", Decimal(1)), "알": ("count", "개", Decimal(1)),
    "g": ("mass", "g", Decimal(1)), "kg": ("mass", "g", Decimal(1000)),
    "ml": ("vol", "ml", Decimal(1)), "l": ("vol", "ml", Decimal(1000)),
}


def _unit(u: str | None) -> tuple[str, str, Decimal] | None:
    if not u:
        return None
    k = u.strip()
    k = k if k in ("개", "알") else k.lower()
    if k in UNITS:
        return UNITS[k]
    return (f"other:{u.strip()}", u.strip(), Decimal(1))  # 봉·팩 등: 같은 단위 이름끼리만


def convert(amount: Decimal, from_unit: str | None, to_unit: str | None) -> Decimal:
    a, b = _unit(from_unit), _unit(to_unit)
    if a is None or b is None or a[0] != b[0]:
        raise ActionError(422, f"단위가 달라 계산할 수 없어요({from_unit or '단위 없음'} → {to_unit or '단위 없음'}).")
    return amount * a[2] / b[2]


def has_uses(db: Session, item: InventoryItem) -> bool:
    return bool(db.scalar(sa.select(sa.func.count()).select_from(ItemUse).where(ItemUse.inventory_item_id == item.id)))


def remaining_of(db: Session, item: InventoryItem) -> Decimal | None:
    """남은 수량. 기록이 없으면, 처음 등록한 수량 그대로이고(비율 1) 사용 기록이 없을 때만 등록 수량을 쓴다."""
    if item.quantity_remaining is not None:
        return item.quantity_remaining
    if item.quantity is not None and (item.remaining_ratio is None or item.remaining_ratio == 1) and not has_uses(db, item):
        return item.quantity
    return None


_AMT_RE = re.compile(r"(\d+(?:\.\d+)?|\d+/\d+)\s*(개|알|kg|g|ml|mL|L|l)(?![a-zA-Z가-힣])")


def draft_amount(item: InventoryItem, recipe_amount: str | None) -> tuple[Decimal, str] | None:
    """레시피 양 표기('계란 3개', '양파 40g')에서 이 재고 단위로 바꾼 사용량 초안. 바꿀 수 없으면 None."""
    if not recipe_amount or not item.quantity_unit:
        return None
    m = _AMT_RE.search(recipe_amount)
    if not m:
        return None
    raw = m.group(1)
    val = Decimal(raw.split("/")[0]) / Decimal(raw.split("/")[1]) if "/" in raw else Decimal(raw)
    try:
        amt = convert(val, m.group(2), item.quantity_unit)
    except ActionError:
        return None
    return amt.quantize(Decimal("0.001")), item.quantity_unit


def lock_item(db: Session, user: User, item_id: uuid.UUID) -> InventoryItem:
    item = db.scalar(sa.select(InventoryItem).where(InventoryItem.id == item_id, InventoryItem.user_id == user.id,
                                                    InventoryItem.deleted_at.is_(None)).with_for_update())
    if item is None:
        raise ActionError(404, "재고를 찾을 수 없습니다.")
    return item


def apply_use(db: Session, user: User, item: InventoryItem, mode: str, amount: Decimal | None, unit: str | None,
              from_recipe: bool, recipe_id: uuid.UUID | None, recipe_recommendation_id: uuid.UUID | None) -> tuple[UserAction, ItemUse]:
    """잠긴 재고 하나에 사용 1건을 적용한다(호출한 쪽이 commit)."""
    if item.status != InventoryStatus.ACTIVE:
        raise ActionError(409, f"'{item.custom_name}'은(는) 이미 다 썼거나 처리된 재고예요.")
    prev = remaining_of(db, item)
    if mode == "ALL":
        action = record_action(db, item, UserActionType.CONSUMED, recipe_id=recipe_id, recipe_recommendation_id=recipe_recommendation_id)
        item.quantity_remaining = Decimal(0) if item.quantity is not None else None
        use = ItemUse(user_id=user.id, inventory_item_id=item.id, user_action_id=action.id, cook_ref="", mode="ALL",
                      prev_remaining=prev)
    elif mode == "AMOUNT":
        if amount is None or amount <= 0:
            raise ActionError(422, "사용한 양을 0보다 크게 적어 주세요.")
        if item.quantity is None or not item.quantity_unit:
            raise ActionError(422, f"'{item.custom_name}'은(는) 처음 수량을 몰라 차감할 수 없어요. '얼마나 썼는지 몰라요'를 골라 주세요.")
        used = convert(amount, unit or item.quantity_unit, item.quantity_unit)
        if prev is None:
            raise ActionError(422, f"'{item.custom_name}'의 남은 양을 몰라 차감할 수 없어요. 냉장고에서 남은 양을 고치거나 '얼마나 썼는지 몰라요'를 골라 주세요.")
        if used > prev:
            raise ActionError(422, f"'{item.custom_name}' 남은 양({_fmt(prev)}{item.quantity_unit})보다 많이 쓸 수 없어요.")
        new = prev - used
        if new == 0:
            action = record_action(db, item, UserActionType.CONSUMED, recipe_id=recipe_id, recipe_recommendation_id=recipe_recommendation_id)
        else:
            ratio = (new / item.quantity).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            ratio = min(max(ratio, Decimal("0.01")), Decimal("1"))
            action = UserAction(user_id=user.id, inventory_item_id=item.id, recipe_id=recipe_id,
                                recipe_recommendation_id=recipe_recommendation_id, action_type=UserActionType.PARTIALLY_CONSUMED,
                                actor=Actor.USER, previous_remaining_ratio=item.remaining_ratio, resulting_remaining_ratio=ratio)
            db.add(action)
            apply_changes(db, item, {"status": InventoryStatus.ACTIVE, "remaining_ratio": ratio})
            db.flush()
        item.quantity_remaining = new
        use = ItemUse(user_id=user.id, inventory_item_id=item.id, user_action_id=action.id, cook_ref="", mode="AMOUNT",
                      amount=used, unit=item.quantity_unit, from_recipe=from_recipe, prev_remaining=prev)
    elif mode == "UNKNOWN":
        action = UserAction(user_id=user.id, inventory_item_id=item.id, recipe_id=recipe_id,
                            recipe_recommendation_id=recipe_recommendation_id, action_type=UserActionType.PARTIALLY_CONSUMED,
                            actor=Actor.USER, previous_remaining_ratio=item.remaining_ratio,
                            resulting_remaining_ratio=item.remaining_ratio)
        db.add(action)
        db.flush()
        item.quantity_remaining = None  # 얼마나 남았는지 모름 — 지어내지 않음
        use = ItemUse(user_id=user.id, inventory_item_id=item.id, user_action_id=action.id, cook_ref="", mode="UNKNOWN",
                      prev_remaining=prev)
    else:
        raise ActionError(422, "사용 방식을 확인해 주세요.")
    db.add(use)
    db.flush()
    return action, use


def _fmt(d: Decimal | None) -> str:
    if d is None:
        return "모름"
    return f"{d.normalize():f}" if d == d.to_integral() else f"{d.quantize(Decimal('0.01')).normalize():f}"


def uses_of_item(db: Session, item_id: uuid.UUID) -> list[ItemUse]:
    return list(db.scalars(sa.select(ItemUse).where(ItemUse.inventory_item_id == item_id).order_by(ItemUse.seq)))
