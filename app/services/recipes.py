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

import re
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
from app.services.ingredients import is_pantry, normalize, same_ingredient
from app.services.recipe_tags import EASY_STYLE, STYLES

URGENT_DAYS = 3

# --- 쉬운 요리 (2026-10-03) ---
# 개발 DB 1,152개 분포 확인(식약처 COOKRCP01, 재료·단계 수는 app/models/recipe.py 적재값 그대로):
#   조리 단계 수: 0단계 1개 / 3단계 51개 / 4단계 4개 / 5단계 52개 / 6단계 1,044개(90.6%) — 최댓값이 6이라
#     '단계 수 적음'이 거의 변별력이 없다(사실상 상한 없음). 그래도 사용자가 지정한 축이라 조건에는 남기되
#     실질 기준선은 재료 수가 맡는다.
#   재료 수 누적: <=7개 18.0%(207) / <=8개 27.0%(311) / <=9개 36.7%(423) / <=10개 47.2%(544).
#   재료 수<=8 + 단계<=6 으로 311개(27.0%) 선정 — 무작위 15개(국간장 계열 찜·국·볶음 등 단순 조리) 확인,
#     9~10개 경계 10개(샌드위치·죽 등 재료 조합이 더 많은 요리)와 비교해 과대 포함 없음 확인.
EASY_MAX_INGREDIENTS = 8
EASY_MAX_STEPS = 6


def is_easy(recipe: Recipe) -> bool:
    """재료 수·조리 단계 수 기준 '쉬운 요리' 여부 (recipes.tags 에는 저장하지 않고 조회 때 계산)."""
    return len(recipe.ingredients) <= EASY_MAX_INGREDIENTS and len(recipe.steps or []) <= EASY_MAX_STEPS


def _recipe_style_tags(recipe: Recipe) -> list[str]:
    """분류 칩 집계용: 저장된 tags + 계산된 '쉬운 요리'."""
    tags = list(recipe.tags or [])
    if is_easy(recipe):
        tags.append(EASY_STYLE)
    return tags


def _matches_style(recipe: Recipe, style: str | None) -> bool:
    if style is None:
        return True
    if style == EASY_STYLE:
        return is_easy(recipe)
    return style in (recipe.tags or [])


def easy_sort_key(s: "Suggestion") -> tuple:
    """sort=easy: 조리 단계 적은 순 → 재료 수 적은 순 → 더 필요한 재료 적은 순 → 이름."""
    return (len(s.recipe.steps or []), len(s.recipe.ingredients), len(s.missing), s.recipe.name)


# --- 조금 쓰는 양념/고명은 빼도 되는 재료 표시 (2026-10-03) ---
# 메인 재료(단백질·채소 등)는 절대 포함하지 않는다. 소금은 이미 PANTRY 라 '더 필요' 목록에 아예 안 뜨므로
# (app/services/ingredients.py PANTRY) 이 목록에 따로 넣지 않는다. 뒤쪽 일치(same_ingredient) 는 쓰지 않고
# normalize() 결과와 정확히 같을 때만 매칭한다(퍼지 매칭 금지, §2-16 가격 매칭 사고와 같은 이유).
OPTIONAL_SEASONING_KEYS = frozenset({
    "후추", "깨", "계피가루", "파슬리", "바질", "로즈마리", "타임", "오레가노", "딜", "민트",
    "실고추", "월계수잎", "고수", "산초가루", "바닐라향", "바닐라에센스",
})

_SMALL_AMOUNT_WORDS = re.compile(r"약간|조금|적당량|소량")
# 0~5g (정수·소수), 분수/정수 + 작은술(큰술은 포함하지 않음 — 큰술은 소량이라 보기 어렵다)
_SMALL_GRAM = re.compile(r"(?<![0-9])([0-5](?:[.,]\d+)?)\s*(?:g|ml|mL)\b")
_SMALL_TEASPOON = re.compile(r"(?:[½⅓⅔¼¾⅛]|1\s*/\s*[2-8])\s*작은술")


def _is_small_amount(amount: str) -> bool:
    text = amount.strip()
    if not text:
        return False
    return bool(_SMALL_AMOUNT_WORDS.search(text) or _SMALL_GRAM.search(text) or _SMALL_TEASPOON.search(text))


def is_optional_missing(key: str, amount: str) -> bool:
    """'더 필요' 재료 중 조금만 쓰는 양념/고명이라 빼도 되는지 (이름이 정해진 목록에 있고 양이 적을 때만)."""
    return key in OPTIONAL_SEASONING_KEYS and _is_small_amount(amount)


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
    optional: bool = False  # 조금 쓰는 양념/고명이라 빼도 되는 재료 (is_optional_missing)


@dataclass(frozen=True)
class Suggestion:
    recipe: Recipe
    uses: list[FridgeUse]
    missing: list[Missing]  # 더 필요한 재료 (기본 양념 제외, 원래 표기 + 양)

    @property
    def urgent_count(self) -> int:
        return sum(u.urgent for u in self.uses)


def _fridge(items: Sequence[InventoryItem], today: date) -> list[tuple[InventoryItem, str, int | None]]:
    """FINAL-3: 재료의 '쓰면 좋은 날' = 공통 식품 정책(food_policy)이 붙인 날(표시 소비기한·식품별 공식 권장 기간 중 이른 날).
    정책 값이 없으면(순수 함수 시험 등) 표시 소비기한만 쓴다. 개봉 후 3일 일괄 규칙은 쓰지 않는다."""
    out = []
    for item in items:
        effective = getattr(item, "_policy_deadline", item.expiry_date)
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
            amount = ingredient.get("amount", "")
            missing.append(Missing(ingredient["name"], amount, ingredient["key"],
                                   optional=is_optional_missing(ingredient["key"], amount)))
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
    found = [s for s in candidates(recipes, items, today) if _matches_style(s.recipe, style)]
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
    return list(db.scalars(sa.select(Recipe))), usable_items(db, user, items, now), today


def usable_items(db: Session, user: User, items: list[InventoryItem], now: datetime | None = None) -> list[InventoryItem]:
    """FINAL-3: 레시피 재료로 쓸 수 있는 구매분만. 회수 확인 필요·소비기한 지남·공식 권장 기간 지남·보관 권고 위반·보관 정보 부족은 빼고,
    같은 이름이라도 구매분마다 따로 판단한다(문제 있는 구매분을 대신 고르지 않음)."""
    from app.services.food_policy import assess_many

    A = assess_many(db, user, items, now)
    out = []
    for it in items:
        a = A[it.id]
        if a.blocked or a.needs_check:
            continue
        it._policy_deadline = a.deadline  # 정렬·임박 판단용(저장하지 않는 값)
        out.append(it)
    return out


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
        for tag in _recipe_style_tags(s.recipe):
            if tag in counts:
                counts[tag] += 1
    return counts


def suggest_with_context(
    db: Session, user: User, limit: int, style: str | None = None, now: datetime | None = None
) -> tuple[list[Suggestion], dict[str, int]]:
    """suggest() + 추천 기록용 문맥 수치 (추천 당시 냉장고·후보 규모)."""
    recipes, items, today = _load(db, user, now)
    fridge = _fridge(items, today)
    found = [s for s in candidates(recipes, items, today) if _matches_style(s.recipe, style)]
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
    db: Session, user: User, mode: str, style: str | None = None, sort: str | None = None,
    now: datetime | None = None,
) -> tuple[list[Suggestion], dict[str, int]]:
    """모드별 후보 전부(분류 필터 후, 순위 전) + 기록용 문맥 수치.

    urgent·fridge 는 정렬까지 한다. sort='easy' 는 모드와 무관하게 조리 단계·재료 적은 순으로
    덮어쓴다 (shop 의 count/price 정렬은 가격표가 필요해 라우트에서 그대로 처리).
    """
    recipes, items, today = _load(db, user, now)
    fridge = _fridge(items, today)
    found = [s for s in candidates_by_mode(recipes, items, today, mode) if _matches_style(s.recipe, style)]
    if sort == "easy":
        found.sort(key=easy_sort_key)
    elif mode == "urgent":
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


def leftover_map(db: Session, user: User, now: datetime | None = None) -> dict[str, list[str]]:
    """재료 키 → '그 재료 하나만 더 있으면 되는 요리' 이름들 (이름순).

    묶음으로 산 재료가 남을 때 이어서 만들 수 있는 요리 안내용. 냉장고 재료(기한 지난 것 제외)를
    하나 이상 쓰고, 빼도 되는 양념을 뺀 '더 필요' 재료가 딱 그 하나인 요리만 센다.
    """
    recipes, items, today = _load(db, user, now)
    out: dict[str, list[str]] = {}
    for s in candidates_by_mode(recipes, items, today, "shop"):
        keys = {m.key for m in s.missing if not m.optional}
        if len(keys) == 1:
            out.setdefault(next(iter(keys)), []).append(s.recipe.name)
    for names in out.values():
        names.sort()
    return out


def style_counts_mode(db: Session, user: User, mode: str, now: datetime | None = None) -> dict[str, int]:
    recipes, items, today = _load(db, user, now)
    counts = {style: 0 for style in STYLES}
    for s in candidates_by_mode(recipes, items, today, mode):
        for tag in _recipe_style_tags(s.recipe):
            if tag in counts:
                counts[tag] += 1
    return counts
