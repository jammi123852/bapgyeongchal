"""임박 재료 요리 추천.

임박 = Eat-First 실질 기한(baseline1: 소비기한과 개봉 후 3일 중 이른 날)이 오늘 ~ URGENT_DAYS 일 뒤.
기한이 이미 지난 음식은 요리 재료로 추천하지 않는다 (안전 표현 원칙: 먹어도 된다는 신호를 주지 않는다).

순위 (근거 없는 가중치 합산 대신 사전식 비교):
    1) 더 사야 하는 재료(기본 양념 제외) 적은 것  2) 들어가는 임박 재료 수 많은 것
    3) 냉장고 재료 수 많은 것  4) 가장 급한 재료의 남은 일수 적은 것
    (2026-09-30 전체 1,152개로 확인: 임박 재료 수를 1순위로 두면 냉장고 재료 4개를 쓰는 대신
     7~16개를 더 사야 하는 요리가 1위가 됐다 → 1인 가구 '냉장고 파먹기' 목적에 맞지 않아 순서를 바꿈)
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.core.enums import InventoryStatus
from app.db.base import not_deleted
from app.models import InventoryItem, Recipe, User
from app.services.eat_first import effective_date_baseline1
from app.services.ingredients import is_pantry, normalize, same_ingredient
from app.services.recipe_tags import STYLES

URGENT_DAYS = 3


def build_ingredients(entries: Sequence[str | tuple[str, str]]) -> list[dict[str, Any]]:
    """레시피 저장용 재료 목록 (정규화 키가 같은 재료는 한 번만). 항목은 이름 또는 (이름, 양 표기)."""
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for entry in entries:
        name, amount = (entry, "") if isinstance(entry, str) else entry
        key = normalize(name)
        if not key or key in seen:
            continue
        seen.add(key)
        out.append({"name": name, "key": key, "pantry": is_pantry(key), "amount": amount})
    return out


@dataclass(frozen=True)
class FridgeUse:
    item: InventoryItem
    days_left: int | None  # None = 기한 정보 없음
    urgent: bool
    amount: str = ""  # 이 요리에 쓰는 양 (레시피 표기)


@dataclass(frozen=True)
class Missing:
    name: str
    amount: str
    key: str = ""  # 정규화 키 (가격표 조회용)


@dataclass(frozen=True)
class Suggestion:
    recipe: Recipe
    uses: list[FridgeUse]
    missing: list[Missing]  # 더 필요한 재료 (기본 양념 제외, 원래 표기 + 양)

    @property
    def urgent_count(self) -> int:
        return sum(u.urgent for u in self.uses)


def _fridge(items: Sequence[InventoryItem], today: date) -> list[tuple[InventoryItem, str, int | None]]:
    out = []
    for item in items:
        effective = effective_date_baseline1(item)
        days = None if effective is None else (effective - today).days
        if days is not None and days < 0:
            continue  # 기한 지난 것은 재료로 쓰지 않는다
        out.append((item, normalize(item.custom_name), days))
    return out


def match_recipe(recipe: Recipe, fridge: list[tuple[InventoryItem, str, int | None]]) -> Suggestion:
    uses: list[FridgeUse] = []
    used_items: set[Any] = set()
    missing: list[Missing] = []
    for ingredient in recipe.ingredients:
        hit = next(
            ((item, days) for item, key, days in fridge
             if item.id not in used_items and same_ingredient(key, ingredient["key"])),
            None,
        )
        if hit is not None:
            item, days = hit
            used_items.add(item.id)
            uses.append(FridgeUse(item, days, days is not None and days <= URGENT_DAYS, ingredient.get("amount", "")))
        elif not ingredient.get("pantry"):
            missing.append(Missing(ingredient["name"], ingredient.get("amount", ""), ingredient["key"]))
    return Suggestion(recipe, uses, missing)


def candidates(recipes: Sequence[Recipe], items: Sequence[InventoryItem], today: date) -> list[Suggestion]:
    """임박 재료가 하나라도 들어가는 요리 전부 (분류 필터 전)."""
    fridge = _fridge(items, today)
    if not any(days is not None and days <= URGENT_DAYS for _, _, days in fridge):
        return []
    return [s for s in (match_recipe(r, fridge) for r in recipes) if s.urgent_count > 0]


def rank(
    recipes: Sequence[Recipe], items: Sequence[InventoryItem], today: date, limit: int, style: str | None = None
) -> list[Suggestion]:
    found = [s for s in candidates(recipes, items, today) if style is None or style in (s.recipe.tags or [])]
    found.sort(key=lambda s: (
        len(s.missing),
        -s.urgent_count,
        -len(s.uses),
        min(u.days_left for u in s.uses if u.urgent),
        s.recipe.name,
    ))
    return found[:limit]


def _load(db: Session, user: User, now: datetime | None) -> tuple[list[Recipe], list[InventoryItem], date]:
    today = (now or datetime.now(UTC)).astimezone(ZoneInfo(user.timezone)).date()
    items = list(db.scalars(sa.select(InventoryItem).where(
        InventoryItem.user_id == user.id,
        InventoryItem.status == InventoryStatus.ACTIVE,
        not_deleted(InventoryItem),
    )))
    return list(db.scalars(sa.select(Recipe))), items, today


def suggest(
    db: Session, user: User, limit: int, style: str | None = None, now: datetime | None = None
) -> list[Suggestion]:
    recipes, items, today = _load(db, user, now)
    return rank(recipes, items, today, limit, style)


def style_counts(db: Session, user: User, now: datetime | None = None) -> dict[str, int]:
    """분류 칩마다 지금 냉장고로 만들 수 있는 요리 수 (0 인 칩은 앱에서 흐리게)."""
    recipes, items, today = _load(db, user, now)
    counts = {style: 0 for style in STYLES}
    for s in candidates(recipes, items, today):
        for tag in s.recipe.tags or []:
            if tag in counts:
                counts[tag] += 1
    return counts


def suggest_with_context(
    db: Session, user: User, limit: int, style: str | None = None, now: datetime | None = None
) -> tuple[list[Suggestion], dict[str, int]]:
    """suggest() + 추천 기록용 문맥 수치 (추천 당시 냉장고·후보 규모)."""
    recipes, items, today = _load(db, user, now)
    fridge = _fridge(items, today)
    found = [s for s in candidates(recipes, items, today) if style is None or style in (s.recipe.tags or [])]
    context = {
        "inventory_active_count": len(items),
        "inventory_urgent_count": sum(1 for _, _, days in fridge if days is not None and days <= URGENT_DAYS),
        "candidate_count": len(found),
    }
    return rank(recipes, items, today, limit, style), context


# --- 요리 화면 모드 (2026-10-02) ---
# urgent: 임박 재료가 들어가는 요리 (위 rank 그대로)
# fridge: 냉장고 재료(기한 지난 것 제외)가 하나라도 들어가는 요리, 더 살 재료 적은 순
# shop:   냉장고 재료를 쓰고 몇 가지만 더 사면 되는 요리 (더 살 재료 1개 이상). 정렬은 가격을 아는 라우트에서
MODES = ("urgent", "fridge", "shop")
ALGORITHM_BY_MODE = {"urgent": "recipe_rank_v1", "fridge": "recipe_fridge_v1", "shop": "recipe_shop_v1"}


def candidates_by_mode(
    recipes: Sequence[Recipe], items: Sequence[InventoryItem], today: date, mode: str
) -> list[Suggestion]:
    if mode == "urgent":
        return candidates(recipes, items, today)
    fridge = _fridge(items, today)
    if not fridge:
        return []
    found = [s for s in (match_recipe(r, fridge) for r in recipes) if s.uses]
    if mode == "shop":
        found = [s for s in found if s.missing]
    return found


def suggest_mode(
    db: Session, user: User, mode: str, style: str | None = None, now: datetime | None = None
) -> tuple[list[Suggestion], dict[str, int]]:
    """모드별 후보 전부(분류 필터 후, 순위 전) + 기록용 문맥 수치. urgent·fridge 는 정렬까지 한다."""
    recipes, items, today = _load(db, user, now)
    fridge = _fridge(items, today)
    found = [s for s in candidates_by_mode(recipes, items, today, mode)
             if style is None or style in (s.recipe.tags or [])]
    if mode == "urgent":
        found.sort(key=lambda s: (len(s.missing), -s.urgent_count, -len(s.uses),
                                  min(u.days_left for u in s.uses if u.urgent), s.recipe.name))
    elif mode == "fridge":
        found.sort(key=lambda s: (len(s.missing), -len(s.uses), -s.urgent_count, s.recipe.name))
    context = {
        "inventory_active_count": len(items),
        "inventory_urgent_count": sum(1 for _, _, days in fridge if days is not None and days <= URGENT_DAYS),
        "candidate_count": len(found),
    }
    return found, context


def style_counts_mode(db: Session, user: User, mode: str, now: datetime | None = None) -> dict[str, int]:
    recipes, items, today = _load(db, user, now)
    counts = {style: 0 for style in STYLES}
    for s in candidates_by_mode(recipes, items, today, mode):
        for tag in s.recipe.tags or []:
            if tag in counts:
                counts[tag] += 1
    return counts
