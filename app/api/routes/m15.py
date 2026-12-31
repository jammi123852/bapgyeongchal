"""M1.5 — 구매 단위 사용 이력. 한 구매분(냉장고 재고)이 어떤 요리에 얼마나 쓰였는지(다 써도 이력은 남는다)."""

from __future__ import annotations

import uuid
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models import InventoryItem, ItemUse, Recipe, User, UserAction
from app.services.item_use import _fmt, remaining_of

router = APIRouter(tags=["m15"])
MODE_KO = {"ALL": "남은 것 모두", "AMOUNT": "쓴 양", "UNKNOWN": "쓴 양 모름"}


@router.get("/inventory/{item_id}/uses")
def item_uses(item_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    item = db.get(InventoryItem, item_id)
    if item is None or item.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="재고를 찾을 수 없습니다.")
    tz = ZoneInfo(user.timezone or "Asia/Seoul")
    rows = db.execute(sa.select(ItemUse, UserAction, Recipe).join(UserAction, UserAction.id == ItemUse.user_action_id)
                      .outerjoin(Recipe, Recipe.id == UserAction.recipe_id)
                      .where(ItemUse.inventory_item_id == item.id, UserAction.undone_at.is_(None))
                      .order_by(ItemUse.seq)).all()
    rem = remaining_of(db, item)
    return {"item_id": str(item.id), "name": item.custom_name, "unit": item.quantity_unit,
            "quantity": _fmt(item.quantity) if item.quantity is not None else None,
            "remaining": _fmt(rem) if rem is not None else None,
            "remaining_note": None if rem is not None else ("처음 수량을 적지 않았어요" if item.quantity is None
                                                            else "쓴 양을 모르는 요리가 있어 남은 양을 알 수 없어요"),
            "uses": [{"cook_ref": u.cook_ref, "recipe": r.name if r else "요리", "at": a.created_at.astimezone(tz).strftime("%m/%d %H:%M"),
                      "mode": MODE_KO[u.mode], "amount": _fmt(u.amount) if u.amount is not None else None, "from_recipe": u.from_recipe}
                     for u, a, r in rows]}
