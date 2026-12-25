"""시연용 예시 냉장고: 빈 계정에 예시 재료를 한 번에 넣는다.

발표·심사 때 빈 냉장고에서 시작하지 않기 위한 것. 실제 사용 기록과 섞이지 않게
users.demo_seeded_at 을 남기고, 재고가 하나라도 있던 계정에는 넣지 않는다.
기한은 '오늘 기준 며칠 뒤' 로 넣어 먼저 먹을 것(임박)·여유 있는 것·기한 없는 것이 고루 보이게 한다.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.core.enums import ExpirySource, StorageType
from app.models import InventoryItem, User
from app.services.inventory import create_item

# (이름, 오늘부터 며칠 뒤가 기한인지 / None = 기한 모름, 보관 위치)
DEMO_ITEMS: tuple[tuple[str, int | None, StorageType], ...] = (
    ("두부", 1, StorageType.FRIDGE),
    ("우유", 2, StorageType.FRIDGE),
    ("계란", 12, StorageType.FRIDGE),
    ("김치", 30, StorageType.FRIDGE),
    ("애호박", 4, StorageType.FRIDGE),
    ("대파", 6, StorageType.FRIDGE),
    ("돼지고기", 2, StorageType.FRIDGE),
    ("어묵", 5, StorageType.FRIDGE),
    ("만두", 90, StorageType.FREEZER),
    ("식빵", 3, StorageType.PANTRY),
    ("감자", None, StorageType.PANTRY),
    ("참치캔", 400, StorageType.PANTRY),
)


class DemoNotAllowed(Exception):
    """이미 재고 기록이 있는 계정."""


def seed_demo(db: Session, user: User, now: datetime | None = None) -> list[InventoryItem]:
    existing = db.scalar(sa.select(sa.func.count()).select_from(InventoryItem).where(InventoryItem.user_id == user.id))
    if existing:
        raise DemoNotAllowed
    moment = now or datetime.now(UTC)
    today: date = moment.astimezone(ZoneInfo(user.timezone)).date()
    items = [
        create_item(db, user, {
            "custom_name": name,
            "expiry_date": None if days is None else today + timedelta(days=days),
            "expiry_source": ExpirySource.MANUAL,
            "storage_type": storage,
        })
        for name, days, storage in DEMO_ITEMS
    ]
    user.demo_seeded_at = moment
    db.flush()
    return items
