"""냉장고 성적표 (한 달 단위, 사용자 현지 날짜 기준).

집계 대상은 그 달에 기록한 원탭 행동(user_actions)이다.
    다 먹음(CONSUMED) / 버림(DISCARDED) / 기한 지남(MARKED_EXPIRED) = 음식 하나의 마지막 결과
    일부 먹음(PARTIALLY_CONSUMED) = 결과가 아니라 과정이라 비율 계산에서 뺀다
다 먹은 비율 = 다 먹음 / (다 먹음 + 버림 + 기한 지남). 셋 다 0 이면 None (0% 로 보이지 않게).

버린 음식 값은 '구매 단위 가격'(참가격, app/services/price_map.py) 을 더한 추정 범위다.
버린 양(절반 남은 두부 등)은 반영하지 않으므로 화면에서 '추정' 으로만 표시한다.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.core.enums import UserActionType
from app.models import IngredientPrice, InventoryItem, User, UserAction
from app.services.ingredients import normalize
from app.services.price_map import price_key

FINAL = (UserActionType.CONSUMED, UserActionType.DISCARDED, UserActionType.MARKED_EXPIRED)


@dataclass
class MonthStats:
    month: str  # YYYY-MM
    eaten: int = 0
    discarded: int = 0
    expired: int = 0
    partial: int = 0
    via_eat_first: int = 0  # '오늘 먼저 먹을 것' 카드에서 다 먹음
    via_recipe: int = 0  # '이 요리 했어요' 로 다 먹음
    waste_value_low: int | None = None
    waste_value_high: int | None = None
    waste_unpriced: int = 0
    wasted_top: list[tuple[str, int]] = field(default_factory=list)

    @property
    def eat_rate(self) -> float | None:
        total = self.eaten + self.discarded + self.expired
        return round(self.eaten / total, 3) if total else None


def month_range(month: str, zone: ZoneInfo) -> tuple[datetime, datetime]:
    year, mon = (int(x) for x in month.split("-"))
    start = date(year, mon, 1)
    end = date(year + (mon == 12), mon % 12 + 1, 1)
    return (datetime.combine(start, time.min, zone), datetime.combine(end, time.min, zone))


def previous_month(month: str) -> str:
    year, mon = (int(x) for x in month.split("-"))
    return f"{year - (mon == 1)}-{(mon - 2) % 12 + 1:02d}"


def current_month(user: User, now: datetime | None = None) -> str:
    return (now or datetime.now(UTC)).astimezone(ZoneInfo(user.timezone)).strftime("%Y-%m")


def month_stats(db: Session, user: User, month: str) -> MonthStats:
    start, end = month_range(month, ZoneInfo(user.timezone))
    rows = db.execute(
        sa.select(UserAction.action_type, UserAction.recommendation_id, UserAction.recipe_id, InventoryItem.custom_name)
        .join(InventoryItem, InventoryItem.id == UserAction.inventory_item_id)
        .where(
            UserAction.user_id == user.id,
            UserAction.created_at >= start,
            UserAction.created_at < end,
            UserAction.undone_at.is_(None),  # 되돌린 기록은 성적표에 안 넣는다
        )
    ).all()

    stats = MonthStats(month=month)
    wasted: Counter[str] = Counter()
    for action_type, recommendation_id, recipe_id, name in rows:
        if action_type == UserActionType.CONSUMED:
            stats.eaten += 1
            stats.via_eat_first += recommendation_id is not None
            stats.via_recipe += recipe_id is not None
        elif action_type == UserActionType.PARTIALLY_CONSUMED:
            stats.partial += 1
        else:
            if action_type == UserActionType.DISCARDED:
                stats.discarded += 1
            else:
                stats.expired += 1
            wasted[name.strip()] += 1

    if wasted:
        prices = {p.key: p for p in db.scalars(sa.select(IngredientPrice))}
        low = high = 0
        priced = False
        for name, count in wasted.items():
            key = price_key(normalize(name))
            row = prices.get(key) if key else None
            if row is None:
                stats.waste_unpriced += count
                continue
            priced = True
            low += row.price_low * count
            high += row.price_high * count
        if priced:
            stats.waste_value_low, stats.waste_value_high = low, high
        stats.wasted_top = wasted.most_common(3)
    return stats
