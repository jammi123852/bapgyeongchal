"""실사용 기록 요약 (보고서·중간 점검용 집계, 읽기 전용).

대상: 재고를 한 번이라도 넣은 계정 중 시연용 예시 냉장고를 채우지 않은 계정
(users.demo_seeded_at IS NULL). 되돌린 원탭 행동(undone_at)과 화면에 보이지 않은 추천
(shown_at IS NULL)은 세지 않는다 — 성적표(stats.py)·추천 지표와 같은 기준.
개인을 알아볼 값(이름·기기 키·음식 이름)은 내보내지 않고 건수와 비율만 낸다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.core.enums import ExpirySource, RecipeEventType, UserActionType
from app.models import (
    InventoryItem,
    MealLog,
    RecipeRecommendation,
    RecipeRecommendationEvent,
    User,
    UserAction,
)


@dataclass
class UsageSummary:
    accounts_total: int = 0
    accounts_demo: int = 0  # 예시 냉장고를 채운 계정 (집계 제외)
    accounts_active: int = 0  # 집계 대상: 재고를 넣은 적 있는 실사용 계정
    items: int = 0
    items_with_expiry: int = 0
    items_expiry_ocr: int = 0
    active_days_total: int = 0  # 계정별 '등록·행동이 있었던 날' 수의 합
    active_days_max: int = 0
    eaten: int = 0
    discarded: int = 0
    expired: int = 0
    partial: int = 0
    undone: int = 0
    recipes_shown: int = 0
    recipes_expanded: int = 0
    recipes_youtube: int = 0
    recipes_cooked: int = 0
    meals: int = 0

    @property
    def eat_rate(self) -> float | None:
        total = self.eaten + self.discarded + self.expired
        return self.eaten / total if total else None

    @property
    def active_days_mean(self) -> float | None:
        return self.active_days_total / self.accounts_active if self.accounts_active else None


def summarize(db: Session, since: datetime | None = None, until: datetime | None = None) -> UsageSummary:
    out = UsageSummary()
    out.accounts_total = db.scalar(sa.select(sa.func.count()).select_from(User)) or 0
    out.accounts_demo = db.scalar(
        sa.select(sa.func.count()).select_from(User).where(User.demo_seeded_at.is_not(None))) or 0

    def within(column):  # noqa: ANN001, ANN202
        conds = []
        if since is not None:
            conds.append(column >= since)
        if until is not None:
            conds.append(column < until)
        return conds

    real_users = sa.select(User.id).where(User.demo_seeded_at.is_(None))
    items = list(db.execute(
        sa.select(InventoryItem.user_id, InventoryItem.created_at, InventoryItem.expiry_date,
                  InventoryItem.expiry_source)
        .where(InventoryItem.user_id.in_(real_users), *within(InventoryItem.created_at))
    ))
    users = {row.user_id for row in items}
    out.accounts_active = len(users)
    out.items = len(items)
    out.items_with_expiry = sum(1 for row in items if row.expiry_date is not None)
    out.items_expiry_ocr = sum(1 for row in items if row.expiry_date is not None and row.expiry_source == ExpirySource.OCR)

    zones = {u.id: ZoneInfo(u.timezone) for u in db.scalars(sa.select(User).where(User.id.in_(users)))} if users else {}
    days: dict[object, set] = {uid: set() for uid in users}
    for row in items:
        days[row.user_id].add(row.created_at.astimezone(zones[row.user_id]).date())

    if users:
        actions = list(db.execute(
            sa.select(UserAction.user_id, UserAction.action_type, UserAction.created_at, UserAction.undone_at,
                      UserAction.recipe_recommendation_id)
            .where(UserAction.user_id.in_(users), *within(UserAction.created_at))
        ))
        cooked: set = set()
        for row in actions:
            if row.undone_at is not None:
                out.undone += 1
                continue
            days[row.user_id].add(row.created_at.astimezone(zones[row.user_id]).date())
            if row.action_type == UserActionType.CONSUMED:
                out.eaten += 1
            elif row.action_type == UserActionType.DISCARDED:
                out.discarded += 1
            elif row.action_type == UserActionType.MARKED_EXPIRED:
                out.expired += 1
            elif row.action_type == UserActionType.PARTIALLY_CONSUMED:
                out.partial += 1
            if row.recipe_recommendation_id is not None:
                cooked.add(row.recipe_recommendation_id)
        out.recipes_cooked = len(cooked)

        shown = sa.select(RecipeRecommendation.id).where(
            RecipeRecommendation.user_id.in_(users), RecipeRecommendation.shown_at.is_not(None),
            *within(RecipeRecommendation.shown_at))
        out.recipes_shown = db.scalar(sa.select(sa.func.count()).select_from(shown.subquery())) or 0
        for event_type, attr in ((RecipeEventType.EXPANDED, "recipes_expanded"),
                                 (RecipeEventType.YOUTUBE_OPENED, "recipes_youtube")):
            count = db.scalar(
                sa.select(sa.func.count(sa.distinct(RecipeRecommendationEvent.recipe_recommendation_id)))
                .where(RecipeRecommendationEvent.recipe_recommendation_id.in_(shown),
                       RecipeRecommendationEvent.event_type == event_type))
            setattr(out, attr, count or 0)
        out.meals = db.scalar(
            sa.select(sa.func.count()).select_from(MealLog)
            .where(MealLog.user_id.in_(users), *within(MealLog.created_at))) or 0

    counts = [len(v) for v in days.values()]
    out.active_days_total = sum(counts)
    out.active_days_max = max(counts, default=0)
    return out


def _pct(part: int, whole: int) -> str:
    return f"{part / whole:.1%}" if whole else "해당 없음"


def to_markdown(s: UsageSummary, period: str) -> str:
    finals = s.eaten + s.discarded + s.expired
    mean_days = "해당 없음" if s.active_days_mean is None else f"{s.active_days_mean:.1f}일"
    rows = [
        ("집계 기간", period),
        ("전체 계정", f"{s.accounts_total}개"),
        ("예시 냉장고 계정 (집계 제외)", f"{s.accounts_demo}개"),
        ("실사용 계정 (음식을 넣은 적 있음)", f"{s.accounts_active}개"),
        ("등록한 음식", f"{s.items}개"),
        ("그중 기한을 넣은 음식", f"{s.items_with_expiry}개 ({_pct(s.items_with_expiry, s.items)})"),
        ("그중 사진 인식으로 넣은 기한", f"{s.items_expiry_ocr}개 ({_pct(s.items_expiry_ocr, s.items_with_expiry)})"),
        ("계정당 사용한 날 (평균 / 최대)", f"{mean_days} / {s.active_days_max}일"),
        ("다 먹음 / 버림 / 기한 지남", f"{s.eaten} / {s.discarded} / {s.expired}건"),
        ("다 먹은 비율", _pct(s.eaten, finals)),
        ("일부 먹음 / 되돌린 기록", f"{s.partial} / {s.undone}건"),
        ("화면에 보인 요리 추천 카드", f"{s.recipes_shown}장"),
        ("펼쳐 본 카드", f"{s.recipes_expanded}장 ({_pct(s.recipes_expanded, s.recipes_shown)})"),
        ("유튜브를 연 카드", f"{s.recipes_youtube}장 ({_pct(s.recipes_youtube, s.recipes_shown)})"),
        ("'이 요리 했어요' 카드", f"{s.recipes_cooked}장 ({_pct(s.recipes_cooked, s.recipes_shown)})"),
        ("식사 기록", f"{s.meals}건"),
    ]
    lines = ["| 항목 | 값 |", "|---|---|"] + [f"| {name} | {value} |" for name, value in rows]
    return "\n".join(lines) + "\n"
