"""음식 이름 자동완성.

후보 두 가지 (앞이 먼저):
    mine   : 내가 전에 등록한 음식 이름 (자주·최근 순). 기한을 적었던 음식은 '지난번 기한 간격' 도 준다.
    common : 식약처 레시피 재료에 나오는 음식 이름 (자주 나오는 순, '다진'·'저염' 같은 수식어가 붙은 표기는 뺀다)

일반적인 '보통 소비기한' 은 채우지 않는다: 식약처 소비기한 참고값은 제조사가 기한을 정할 때의 참고값이라
실제 제품 라벨보다 길 수 있다. 기한은 라벨(사진 읽기)이나 사용자 본인 기록으로만 제안한다.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.db.base import not_deleted
from app.models import InventoryItem, Recipe, User
from app.services.ingredients import MODIFIERS

_common_cache: tuple[int, list[str]] | None = None  # (레시피 수, 이름 목록)
MIN_RECIPES = 2
NOT_FOOD = frozenset({"물", "뜨거운물", "찬물", "얼음물", "육수"})


@dataclass(frozen=True)
class FoodName:
    name: str
    source: str  # "mine" | "common"
    last_days: int | None = None  # 지난번 등록 때 '등록일 → 소비기한' 일수 (mine 만)


def _is_plain(name: str) -> bool:
    return (
        1 <= len(name) <= 10
        and re.fullmatch(r"[가-힣]+", name) is not None
        and not any(name.startswith(m) for m in MODIFIERS)
    )


def common_names(db: Session) -> list[str]:
    """레시피 재료 이름 (자주 나오는 순). 레시피 수가 바뀔 때만 다시 만든다."""
    global _common_cache
    count = db.scalar(sa.select(sa.func.count()).select_from(Recipe)) or 0
    if _common_cache is not None and _common_cache[0] == count:
        return _common_cache[1]
    counter: Counter[str] = Counter()
    for (ingredients,) in db.execute(sa.select(Recipe.ingredients)):
        for ingredient in ingredients:
            name = re.sub(r"\s+", "", ingredient["name"])
            if _is_plain(name):
                counter[name] += 1
    # 한 레시피에만 나온 이름은 파싱 잔여물이 많다 ('두부강된장참기름', '두부작은것') → 2개 이상만
    names = [n for n, c in counter.most_common() if c >= MIN_RECIPES and n not in NOT_FOOD]
    _common_cache = (count, names)
    return names


def _matches(name: str, query: str) -> int | None:
    """0 = 앞부분 일치, 1 = 중간 포함, None = 불일치 (공백 무시)."""
    compact, q = re.sub(r"\s+", "", name), re.sub(r"\s+", "", query)
    if compact.startswith(q):
        return 0
    return 1 if q in compact else None


def suggest_names(db: Session, user: User, query: str, limit: int = 8, now: datetime | None = None) -> list[FoodName]:
    query = query.strip()
    if not query:
        return []
    zone = ZoneInfo(user.timezone)
    rows = db.execute(
        sa.select(InventoryItem.custom_name, InventoryItem.expiry_date, InventoryItem.created_at)
        .where(InventoryItem.user_id == user.id, not_deleted(InventoryItem))
        .order_by(InventoryItem.created_at.desc())
    ).all()

    counts: Counter[str] = Counter()
    last_days: dict[str, int] = {}
    order: list[str] = []
    for name, expiry, created in rows:
        name = name.strip()
        counts[name] += 1
        if name not in order:
            order.append(name)
        if name not in last_days and expiry is not None:
            days = (expiry - created.astimezone(zone).date()).days
            if days >= 0:
                last_days[name] = days

    mine = [n for n in order if _matches(n, query) is not None]
    mine.sort(key=lambda n: (_matches(n, query), -counts[n], order.index(n)))
    out = [FoodName(n, "mine", last_days.get(n)) for n in mine[:limit]]

    seen = {re.sub(r"\s+", "", n) for n in mine}
    common = [n for n in common_names(db) if n not in seen and _matches(n, query) is not None]
    common.sort(key=lambda n: _matches(n, query))  # 정렬은 안정적이라 같은 등급 안에서는 빈도순 유지
    out += [FoodName(n, "common") for n in common[: max(0, limit - len(out))]]
    return out
