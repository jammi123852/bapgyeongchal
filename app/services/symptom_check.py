"""식후 불편감 → 그 전 3일(72시간) 안에 먹은 음식 중 '확인해 볼 만한 음식' 정리 (밥경찰 원인 후보 TOP3).

원인을 판정하지 않는다. 앱 기록에서 보이는 사실만 근거로 줄 세운다 (진단 아님).
먹은 음식 = 냉장고 재료 '다 먹음·일부 먹음'(user_actions) + 냉장고 밖 식사 기록(meal_logs, 외식·배달 포함).
문구는 고정 템플릿만 쓰고 '상했다 / 안전하다 / 먹어도 된다' 같은 판정 표현을 쓰지 않는다
(validation-report 9절 #8). Eat-First 점수와 섞지 않는다 (9절 #2).

근거 (사실만):
1) 기한: 먹은 날 기준 실질 기한(소비기한과 개봉 후 3일 중 이른 날)이 지났는가 (냉장고 재료)
2) 종류: 이름·주재료에 유제품·해산물/날것·계란·고기·조리해 둔 음식 단어 / 고른 반찬 종류
3) 사용자가 체크한 특징: 덜 익음·오래 보관·상태 애매·날것 / 매움·기름짐 (식사 기록)
4) 증상과 겹치는 특징 (예: 속쓰림 ↔ 매운 음식)
5) 알레르기: 사용자가 고른 알레르기 재료가 들어 있는가
6) 내 기록 반복: 이 음식을 먹은 뒤 3일 안에 다른 불편감 기록이 있었던 횟수 / 먹은 횟수

단계 (가중치 합산 대신 규칙):
- 높음: 기한 지난 뒤 먹음 · 덜 익음/상태 애매/오래 보관 체크 · 알레르기 재료 · 같은 음식 반복 2번 이상
- 보통: 기한 마지막 날 · 탈 나기 쉬운 종류 · 날것 · 매움/기름짐 · 증상과 겹침 · 같은 종류 반복
- 낮음: 그 밖 (그 시간에 먹었다는 사실만)
정렬: 단계 → 근거 수 → 증상과 가까운 순 → 이름. 앞의 3개를 원인 후보 TOP3 로 표시한다.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.core.enums import DiningType, FoodKind, InventoryStatus, MealFeature, SymptomType, UserActionType
from app.db.base import not_deleted
from app.models import InventoryItem, MealLog, SymptomLog, User, UserAction
from app.services.food_knowledge import (
    ALLERGENS,
    FOOD_SAFETY_NOTES,
    IRRITANTS,
    SYMPTOM_LABEL,
    SYMPTOM_MATCH,
    allergens_in,
    care_plan,
    irritants_in,
)
from app.services.ingredients import normalize

WINDOW = timedelta(hours=72)
EATEN = (UserActionType.CONSUMED, UserActionType.PARTIALLY_CONSUMED)
REPEAT_MIN = 2
TOP_N = 3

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

NOTICE = ("의학적 진단이 아니에요. 앱에 기록한 음식만 볼 수 있어요 "
          "(냉장고 재료 '다 먹음·일부 먹음'과 '먹은 것 기록'). 원인 후보는 가능성 순서일 뿐이에요.")
SEEK_CARE = (
    "고열, 피가 섞인 변, 소변이 거의 안 나올 정도의 탈수, 하루 넘게 계속되는 구토, "
    "숨쉬기 어렵거나 입술·얼굴이 붓는 경우에는 바로 병원이나 119 에 연락하세요."
)

FEATURE_REASON = {
    MealFeature.UNDERCOOKED.value: ("feature:undercooked", "덜 익은 것 같았다고 기록했어요", 0),
    MealFeature.DOUBTFUL.value: ("feature:doubtful", "상태가 애매했다고 기록했어요", 0),
    MealFeature.LONG_STORED.value: ("feature:long_stored", "오래 보관했던 음식이라고 기록했어요", 0),
    MealFeature.RAW.value: ("feature:raw", "날것이라고 기록했어요", 1),
}

# 사용자가 고른 반찬 종류 중 조리해서 두고 먹는 것 (김치·절임·기타는 제외)
COOKED_KINDS = {FoodKind.NAMUL, FoodKind.STIR_FRY, FoodKind.BRAISED, FoodKind.SOUP, FoodKind.FRIED}


def categories_of(name: str) -> list[str]:
    compact = name.replace(" ", "")
    return [cat for cat, (words, _) in CATEGORIES.items() if any(w in compact for w in words)]


def item_categories(item: InventoryItem) -> list[str]:
    """이름 + 사용자가 적은 주재료 + 고른 종류로 판단 ('엄마 반찬' → 주재료 계란이면 계란)."""
    return _categories(item.custom_name, item.main_ingredients, item.food_kind)


def _categories(name: str, ingredients: Sequence[str] | None, kind: FoodKind | None) -> list[str]:
    found = categories_of(" ".join([name, *(ingredients or [])]))
    if kind in COOKED_KINDS and "조리해 둔 음식" not in found:
        found.append("조리해 둔 음식")
    return [cat for cat in CATEGORIES if cat in found]


@dataclass(frozen=True)
class FoodEvent:
    """먹은 기록 하나 (냉장고 재료 또는 식사 기록)."""

    at: datetime
    key: str  # 같은 음식 묶음 키 (냉장고 재료 = 재고 id, 식사 = 'meal:' + id)
    food_id: uuid.UUID
    source: str  # fridge / meal
    name: str
    expiry_date: date | None = None
    opened_date: date | None = None
    food_kind: FoodKind | None = None
    main_ingredients: tuple[str, ...] = ()
    dining_type: DiningType | None = None
    features: tuple[str, ...] = ()

    @property
    def text(self) -> str:
        return " ".join([self.name, *self.main_ingredients])

    def categories(self) -> list[str]:
        return _categories(self.name, self.main_ingredients, self.food_kind)

    def irritants(self) -> list[str]:
        found = set(irritants_in(self.text))
        found |= {f for f in self.features if f in IRRITANTS}
        return [code for code in IRRITANTS if code in found]


@dataclass
class Reason:
    code: str
    text: str


@dataclass
class Suspect:
    item_id: uuid.UUID  # 냉장고 재료 id 또는 식사 기록 id
    source: str  # fridge / meal
    name: str
    last_eaten_at: datetime
    hours_before: int  # 마지막으로 먹은 때부터 불편감까지 (시간, 내림)
    times_eaten: int  # 3일 창 안에서 먹은 기록 수
    level: str
    reasons: list[Reason] = field(default_factory=list)
    rank: int = 0  # 1부터. TOP_N 이하 = 원인 후보
    dining_type: str | None = None
    advice: str | None = None  # 직접 조리(남은 재료 확인) / 외식(가게 조리·보관) 안내
    notes: list[str] = field(default_factory=list)  # 식중독 관련 알아두기 (가능성)


@dataclass
class CheckResult:
    symptom_id: uuid.UUID
    occurred_at: datetime
    window_start: datetime
    suspects: list[Suspect]
    care_day: int = 1
    care: list[str] = field(default_factory=list)
    notice: str = NOTICE
    seek_care: str = SEEK_CARE


def _fridge_events(db: Session, user: User, until: datetime) -> list[FoodEvent]:
    rows = db.execute(
        sa.select(UserAction.created_at, InventoryItem)
        .join(InventoryItem, InventoryItem.id == UserAction.inventory_item_id)
        .where(
            UserAction.user_id == user.id,
            UserAction.action_type.in_(EATEN),
            UserAction.created_at <= until,
            UserAction.undone_at.is_(None),  # 되돌린 기록(실제로는 안 먹음)은 제외
        )
    ).all()
    return [FoodEvent(at=at, key=str(item.id), food_id=item.id, source="fridge", name=item.custom_name,
                      expiry_date=item.expiry_date, opened_date=item.opened_date, food_kind=item.food_kind,
                      main_ingredients=tuple(item.main_ingredients or ()), dining_type=DiningType.DIRECT_COOK)
            for at, item in rows]


def _meal_events(db: Session, user: User, until: datetime) -> list[FoodEvent]:
    meals = db.scalars(sa.select(MealLog).where(MealLog.user_id == user.id, MealLog.eaten_at <= until))
    return [FoodEvent(at=m.eaten_at, key=f"meal:{m.id}", food_id=m.id, source="meal", name=m.name,
                      main_ingredients=tuple(m.main_ingredients or ()), dining_type=m.dining_type,
                      features=tuple(m.features or ()))
            for m in meals]


def eaten_events(db: Session, user: User, until: datetime) -> list[FoodEvent]:
    return sorted(_fridge_events(db, user, until) + _meal_events(db, user, until), key=lambda e: e.at)


def _expiry_reason(event: FoodEvent, eaten_on: date) -> tuple[Reason | None, int]:
    """(근거, 단계 0 높음 / 1 보통 / 2 없음)."""
    # FINAL-3: 모든 식품에 '개봉 후 3일'을 적용하던 규칙을 뺐다(식품별 공식 보관 기간은 M6 보관 비교에서 따로 본다)
    open_limit = None
    candidates = [d for d in (event.expiry_date, open_limit) if d is not None]
    if not candidates:
        return None, 2
    limit = min(candidates)
    over = (eaten_on - limit).days
    by_open = open_limit is not None and limit == open_limit and (event.expiry_date is None or open_limit < event.expiry_date)
    if over >= 1:
        if by_open:
            assert event.opened_date is not None
            return Reason("opened_long", f"개봉하고 {(eaten_on - event.opened_date).days}일 뒤에 먹었어요"), 0
        return Reason("expired_when_eaten", f"기한이 {over}일 지난 뒤에 먹었어요"), 0
    if over == 0:
        return Reason("last_day", "기한 마지막 날 먹었어요" if not by_open else "개봉 후 3일째에 먹었어요"), 1
    return None, 2


def _followed_by_symptom(eat_at: datetime, others: Sequence[datetime]) -> bool:
    return any(eat_at < t <= eat_at + WINDOW for t in others)


def _advice(event: FoodEvent, remaining_same: list[str]) -> str | None:
    if event.dining_type == DiningType.DINING_OUT:
        return "외식·배달 음식은 가게의 보관·조리 과정(충분히 익혔는지, 날재료 관리, 교차오염)에서 생길 수 있는 문제예요."
    if remaining_same:
        names = ", ".join(sorted(set(remaining_same)))
        return f"냉장고에 같은 재료({names})가 남아 있어요. 상태가 의심되면 먹지 말고 버리세요."
    if event.dining_type == DiningType.DIRECT_COOK and event.source == "meal":
        return "직접 만든 음식이면 쓴 재료의 보관 상태와 충분히 익혔는지 떠올려 보세요."
    return None


def care_severity(log: SymptomLog) -> int:
    """행동 안내(care_plan)는 옛 1~3단계 기준이다. 1~5단계 기록은 1·2→1, 3→2, 4·5→3 으로 바꿔 넘긴다
    (공식 기준이 아니라 기존 안내 문구 단계에 맞춘 것. 원인 분석에는 강도를 쓰지 않는다)."""
    if getattr(log, "severity_scale", 3) == 5:
        return {1: 1, 2: 1, 3: 2, 4: 3, 5: 3}[log.severity]
    return log.severity


def check(db: Session, user: User, log: SymptomLog, now: datetime | None = None,
          window: timedelta = WINDOW) -> CheckResult:
    """M0. window 는 비교 실험(M0-extended)에서만 바꾼다 — 앱은 항상 기본값(72시간)을 쓴다."""
    zone = ZoneInfo(user.timezone)
    start = log.occurred_at - window
    symptoms = [SymptomType(s) for s in log.symptoms]
    all_eats = eaten_events(db, user, log.occurred_at)
    window = [e for e in all_eats if e.at >= start]
    before = [e for e in all_eats if e.at < start]  # 반복 집계는 이번 창 밖의 과거 기록으로만
    other_logs = list(db.scalars(
        sa.select(SymptomLog.occurred_at).where(SymptomLog.user_id == user.id, SymptomLog.id != log.id)
    ))
    allergy_codes = set(user.allergens or [])
    # 직접 조리 안내용: 지금 냉장고에 남은 재료 이름 (정규화 키 → 원래 이름)
    remaining = {normalize(i.custom_name): i.custom_name for i in db.scalars(sa.select(InventoryItem).where(
        InventoryItem.user_id == user.id, InventoryItem.status == InventoryStatus.ACTIVE, not_deleted(InventoryItem)))}

    by_food: dict[str, list[FoodEvent]] = {}
    for e in window:
        by_food.setdefault(e.key, []).append(e)

    suspects = []
    for eats in by_food.values():
        event = eats[-1]
        last = event.at
        reasons: list[Reason] = []
        level = 2

        # 1) 기한 (냉장고 재료)
        exp_reason, exp_level = _expiry_reason(event, last.astimezone(zone).date())
        if exp_reason:
            reasons.append(exp_reason)
            level = min(level, exp_level)

        # 3) 사용자가 체크한 특징 (식사 기록)
        for feature in event.features:
            if feature in FEATURE_REASON:
                code, text, lv = FEATURE_REASON[feature]
                reasons.append(Reason(code, text))
                level = min(level, lv)

        # 5) 알레르기
        for code in allergens_in(event.text):
            if code in allergy_codes:
                reasons.append(Reason(f"allergy:{code}", f"알레르기로 고른 재료({ALLERGENS[code][0]})가 들어 있을 수 있어요"))
                level = 0

        # 6) 내 기록 반복 (같은 음식 이름)
        key = normalize(event.name)
        same = [e for e in before if normalize(e.name) == key]
        hit = sum(_followed_by_symptom(e.at, other_logs) for e in same)
        if hit >= REPEAT_MIN:
            reasons.append(Reason("repeat_food", f"이 음식을 {len(same)}번 먹었고, 그중 {hit}번은 3일 안에 불편감 기록이 있었어요"))
            level = min(level, 0)

        # 2) 종류 + 종류 반복
        cats = event.categories()
        for cat in cats:
            reasons.append(Reason(f"category:{cat}", CATEGORIES[cat][1]))
            level = min(level, 1)
            same_cat = [e for e in before if cat in e.categories()]
            cat_hit = sum(_followed_by_symptom(e.at, other_logs) for e in same_cat)
            if cat_hit >= REPEAT_MIN and cat_hit * 2 >= len(same_cat):
                reasons.append(Reason(f"repeat_category:{cat}",
                                      f"{cat}을 먹은 {len(same_cat)}번 중 {cat_hit}번은 3일 안에 불편감 기록이 있었어요"))

        # 위장 자극 (매움·기름짐)
        irritant_labels = []
        for code in event.irritants():
            label, _, text = IRRITANTS[code]
            irritant_labels.append(label)
            reasons.append(Reason(f"irritant:{code}", text))
            level = min(level, 1)

        # 4) 증상과 겹치는 특징
        features_here = set(cats) | set(irritant_labels)
        matched = [SYMPTOM_LABEL[s] for s in symptoms if features_here & set(SYMPTOM_MATCH.get(s, ()))]
        if matched:
            overlap = sorted(features_here & {f for s in symptoms for f in SYMPTOM_MATCH.get(s, ())})
            reasons.append(Reason("symptom_match", f"{'·'.join(matched)} 증상과 겹치는 특징({', '.join(overlap)})이 있어요"))
            level = min(level, 1)

        if event.source == "fridge" and event.expiry_date is None and event.opened_date is None:
            reasons.append(Reason("no_expiry", "기한 정보가 없어서 기한은 확인할 수 없어요"))

        remaining_same = [name for k, name in remaining.items() if k == key or (len(key) >= 2 and k.endswith(key))]
        suspects.append(Suspect(
            item_id=event.food_id,
            source=event.source,
            name=event.name,
            last_eaten_at=last,
            hours_before=int((log.occurred_at - last).total_seconds() // 3600),
            times_eaten=len(eats),
            level=LEVELS[level],
            reasons=reasons,
            dining_type=event.dining_type.value if event.dining_type else None,
            advice=_advice(event, remaining_same),
            notes=[FOOD_SAFETY_NOTES[c] for c in cats if c in FOOD_SAFETY_NOTES],
        ))

    def signal_count(s: Suspect) -> int:
        return sum(r.code != "no_expiry" for r in s.reasons)

    suspects.sort(key=lambda s: (LEVELS.index(s.level), -signal_count(s), s.hours_before, s.name))
    for i, s in enumerate(suspects, start=1):
        s.rank = i

    local_now = (now or datetime.now(log.occurred_at.tzinfo)).astimezone(zone).date()
    day = max(1, (local_now - log.occurred_at.astimezone(zone).date()).days + 1)
    return CheckResult(symptom_id=log.id, occurred_at=log.occurred_at, window_start=start, suspects=suspects,
                       care_day=day, care=care_plan(day, care_severity(log)))
