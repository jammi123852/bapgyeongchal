"""식후 불편감 → 그 전 3일(72시간) 안에 먹은 음식 중 '확인해 볼 만한 음식' 정리.

원인을 판정하지 않는다. 앱 기록에서 보이는 사실만 근거로 줄 세운다 (진단 아님, 외식·배달은 모름).
문구는 고정 템플릿만 쓰고 '상했다 / 안전하다 / 먹어도 된다' 같은 판정 표현을 쓰지 않는다
(validation-report 9절 #8).

근거 (사실만):
1) 기한: 먹은 날 기준 실질 기한(소비기한과 개봉 후 3일 중 이른 날, Eat-First baseline1 과 같은 정의)이 지났는가
2) 종류: 이름에 유제품·해산물/날것·계란·고기·조리해 둔 음식 단어가 있는가
3) 내 기록 반복: 이 음식을 먹은 뒤 3일 안에 다른 불편감 기록이 있었던 횟수 / 먹은 횟수

단계 (가중치 합산 대신 규칙):
- 높음: 기한 지난 뒤 먹음, 또는 이 음식을 먹은 뒤 불편감이 2번 이상
- 보통: 기한 마지막 날 먹음, 탈 나기 쉬운 종류, 또는 같은 종류를 먹은 뒤 불편감이 2번 이상(먹은 횟수의 절반 이상)
- 낮음: 그 밖 (그 시간에 먹었다는 사실만)
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.core.enums import FoodKind, UserActionType
from app.models import InventoryItem, SymptomLog, User, UserAction
from app.services.eat_first import OPEN_LIFE_DAYS
from app.services.ingredients import normalize

WINDOW = timedelta(hours=72)
EATEN = (UserActionType.CONSUMED, UserActionType.PARTIALLY_CONSUMED)
REPEAT_MIN = 2

# 종류 → (이름에 들어 있으면 해당하는 단어, 고정 안내 문구). 순서 = 화면 표시 순서.
CATEGORIES: dict[str, tuple[tuple[str, ...], str]] = {
    "유제품": (
        ("우유", "치즈", "요거트", "요구르트", "요플레", "크림", "라떼", "아이스크림", "연유"),  # 버터는 땅콩버터 오탐이라 뺌
        "유제품이에요. 유당이 몸에 안 맞는 사람은 복통·설사가 생길 수 있어요",
    ),
    "해산물·날것": (
        ("회", "초밥", "스시", "굴", "조개", "바지락", "홍합", "전복", "새우", "게", "오징어", "낙지", "문어",
         "연어", "참치", "생선", "육회", "젓갈"),
        "해산물이나 날것이에요. 보관·조리 상태에 따라 탈이 나기 쉬운 편이에요",
    ),
    "계란": (
        ("계란", "달걀", "메추리알"),
        "계란이 들어 있어요. 덜 익히면 탈이 날 수 있어요",
    ),
    "고기": (
        ("고기", "닭", "돼지", "삼겹", "목살", "햄", "소시지", "베이컨", "치킨", "족발", "보쌈", "편육"),
        "고기예요. 덜 익혔거나 오래 두면 탈이 날 수 있어요",
    ),
    "조리해 둔 음식": (
        ("반찬", "김밥", "도시락", "샌드위치", "찌개", "카레", "무침", "볶음밥", "남은"),  # 나물은 콩나물(생재료) 오탐
        "조리해 둔 음식이에요. 상온에 오래 두면 탈이 나기 쉬워요",
    ),
}

LEVELS = ("높음", "보통", "낮음")

NOTICE = "의학적 진단이 아니에요. 앱에 '다 먹음·일부 먹음'으로 기록한 음식만 볼 수 있어요 (외식·배달은 몰라요)."
SEEK_CARE = (
    "고열, 피가 섞인 변, 소변이 거의 안 나올 정도의 탈수, 하루 넘게 계속되는 구토, "
    "숨쉬기 어렵거나 입술·얼굴이 붓는 경우에는 바로 병원이나 119 에 연락하세요."
)


def categories_of(name: str) -> list[str]:
    compact = name.replace(" ", "")
    return [cat for cat, (words, _) in CATEGORIES.items() if any(w in compact for w in words)]


# 사용자가 고른 반찬 종류 중 조리해서 두고 먹는 것 (김치·절임·기타는 제외)
COOKED_KINDS = {FoodKind.NAMUL, FoodKind.STIR_FRY, FoodKind.BRAISED, FoodKind.SOUP, FoodKind.FRIED}


def item_categories(item: InventoryItem) -> list[str]:
    """이름 + 사용자가 적은 주재료 + 고른 종류로 판단 ('엄마 반찬' → 주재료 계란이면 계란)."""
    text = " ".join([item.custom_name, *(item.main_ingredients or [])])
    found = categories_of(text)
    if item.food_kind in COOKED_KINDS and "조리해 둔 음식" not in found:
        found.append("조리해 둔 음식")
    return [cat for cat in CATEGORIES if cat in found]


@dataclass
class Reason:
    code: str
    text: str


@dataclass
class Suspect:
    item_id: uuid.UUID
    name: str
    last_eaten_at: datetime
    hours_before: int  # 마지막으로 먹은 때부터 불편감까지 (시간, 내림)
    times_eaten: int  # 3일 창 안에서 먹은 기록 수
    level: str
    reasons: list[Reason] = field(default_factory=list)


@dataclass
class CheckResult:
    symptom_id: uuid.UUID
    occurred_at: datetime
    window_start: datetime
    suspects: list[Suspect]
    notice: str = NOTICE
    seek_care: str = SEEK_CARE


@dataclass(frozen=True)
class _Eat:
    at: datetime
    item: InventoryItem


def _eats(db: Session, user: User, until: datetime) -> list[_Eat]:
    rows = db.execute(
        sa.select(UserAction.created_at, InventoryItem)
        .join(InventoryItem, InventoryItem.id == UserAction.inventory_item_id)
        .where(UserAction.user_id == user.id, UserAction.action_type.in_(EATEN), UserAction.created_at <= until)
        .order_by(UserAction.created_at)
    ).all()
    return [_Eat(at, item) for at, item in rows]


def _expiry_reason(item: InventoryItem, eaten_on: date) -> tuple[Reason | None, int]:
    """(근거, 단계 0 높음 / 1 보통 / 2 없음)."""
    open_limit = None if item.opened_date is None else item.opened_date + timedelta(days=OPEN_LIFE_DAYS)
    candidates = [d for d in (item.expiry_date, open_limit) if d is not None]
    if not candidates:
        return None, 2
    limit = min(candidates)
    over = (eaten_on - limit).days
    by_open = open_limit is not None and limit == open_limit and (item.expiry_date is None or open_limit < item.expiry_date)
    if over >= 1:
        if by_open:
            return Reason("opened_long", f"개봉하고 {(eaten_on - item.opened_date).days}일 뒤에 먹었어요"), 0
        return Reason("expired_when_eaten", f"기한이 {over}일 지난 뒤에 먹었어요"), 0
    if over == 0:
        return Reason("last_day", "기한 마지막 날 먹었어요" if not by_open else "개봉 후 3일째에 먹었어요"), 1
    return None, 2


def _followed_by_symptom(eat_at: datetime, others: Sequence[datetime]) -> bool:
    return any(eat_at < t <= eat_at + WINDOW for t in others)


def check(db: Session, user: User, log: SymptomLog) -> CheckResult:
    zone = ZoneInfo(user.timezone)
    start = log.occurred_at - WINDOW
    all_eats = _eats(db, user, log.occurred_at)
    window = [e for e in all_eats if e.at >= start]
    before = [e for e in all_eats if e.at < start]  # 반복 집계는 이번 창 밖의 과거 기록으로만
    other_logs = list(db.scalars(
        sa.select(SymptomLog.occurred_at).where(SymptomLog.user_id == user.id, SymptomLog.id != log.id)
    ))

    by_item: dict[uuid.UUID, list[_Eat]] = {}
    for e in window:
        by_item.setdefault(e.item.id, []).append(e)

    suspects = []
    for eats in by_item.values():
        item = eats[-1].item
        last = eats[-1].at
        reasons: list[Reason] = []
        level = 2

        # 1) 기한 — 창 안에서 먹은 기록 중 가장 늦은 날 기준 (기한이 더 많이 지난 쪽)
        exp_reason, exp_level = _expiry_reason(item, last.astimezone(zone).date())
        if exp_reason:
            reasons.append(exp_reason)
            level = min(level, exp_level)

        # 2) 내 기록 반복 (같은 음식 이름)
        key = normalize(item.custom_name)
        same = [e for e in before if normalize(e.item.custom_name) == key]
        hit = sum(_followed_by_symptom(e.at, other_logs) for e in same)
        if hit >= REPEAT_MIN:
            reasons.append(Reason("repeat_food", f"이 음식을 {len(same)}번 먹었고, 그중 {hit}번은 3일 안에 불편감 기록이 있었어요"))
            level = min(level, 0)

        # 3) 종류 + 종류 반복
        for cat in item_categories(item):
            reasons.append(Reason(f"category:{cat}", CATEGORIES[cat][1]))
            level = min(level, 1)
            same_cat = [e for e in before if cat in item_categories(e.item)]
            cat_hit = sum(_followed_by_symptom(e.at, other_logs) for e in same_cat)
            if cat_hit >= REPEAT_MIN and cat_hit * 2 >= len(same_cat):
                reasons.append(Reason(f"repeat_category:{cat}",
                                      f"{cat}을 먹은 {len(same_cat)}번 중 {cat_hit}번은 3일 안에 불편감 기록이 있었어요"))

        if item.expiry_date is None and item.opened_date is None:
            reasons.append(Reason("no_expiry", "기한 정보가 없어서 기한은 확인할 수 없어요"))

        suspects.append(Suspect(
            item_id=item.id,
            name=item.custom_name,
            last_eaten_at=last,
            hours_before=int((log.occurred_at - last).total_seconds() // 3600),
            times_eaten=len(eats),
            level=LEVELS[level],
            reasons=reasons,
        ))

    signal_count = lambda s: sum(not r.code == "no_expiry" for r in s.reasons)  # noqa: E731
    suspects.sort(key=lambda s: (LEVELS.index(s.level), -signal_count(s), s.hours_before, s.name))
    return CheckResult(symptom_id=log.id, occurred_at=log.occurred_at, window_start=start, suspects=suspects)
