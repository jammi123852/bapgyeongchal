"""매일 아침 알림 문구 (폰이 로컬 알림으로 예약한다. 서버 푸시는 쓰지 않는다).

앞으로 N 일 동안, 날마다 '그날까지' · '다음 날까지' 인 음식을 묶어 알림 1개를 만든다 (1일 1회 묶음).
날짜는 Eat-First 실질 기한(baseline1: 소비기한과 개봉 후 3일 중 이른 날)을 쓴다.
이미 기한이 지난 음식은 넣지 않는다. 문구는 템플릿으로만 만들고 금지어 검사를 거친다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.core.enums import InventoryStatus
from app.db.base import not_deleted
from app.models import InventoryItem, User
from app.services.eat_first import FORBIDDEN_WORDS

MAX_NAMES = 3  # 알림 한 줄에 이름은 3개까지, 나머지는 '외 N개'


@dataclass(frozen=True)
class Reminder:
    date: date
    title: str
    body: str
    today_count: int
    tomorrow_count: int


def _names(names: list[str]) -> str:
    shown = ", ".join(names[:MAX_NAMES])
    return shown + (f" 외 {len(names) - MAX_NAMES}개" if len(names) > MAX_NAMES else "")


def build_reminders(items: list[InventoryItem], today: date, days: int) -> list[Reminder]:
    due: dict[date, list[str]] = {}
    for item in items:
        effective = getattr(item, "_policy_deadline", item.expiry_date)  # FINAL-3: 공통 식품 정책의 날(개봉 후 3일 일괄 규칙 없음)
        if effective is not None and effective >= today:
            due.setdefault(effective, []).append(item.custom_name.strip())
    out: list[Reminder] = []
    for offset in range(days):
        day = today + timedelta(days=offset)
        same, next_day = sorted(due.get(day, [])), sorted(due.get(day + timedelta(days=1), []))
        if not same and not next_day:
            continue
        lines = []
        if same:
            lines.append(f"오늘까지: {_names(same)}")
        if next_day:
            lines.append(f"내일까지: {_names(next_day)}")
        reminder = Reminder(day, f"오늘 먼저 먹을 것 {len(same) + len(next_day)}개", "\n".join(lines),
                            len(same), len(next_day))
        text = reminder.title + reminder.body
        # 음식 이름은 사용자가 쓴 것이라 검사에서 뺀다 (예: '안전한 우유' 라는 이름)
        template_only = text
        for name in same + next_day:
            template_only = template_only.replace(name, "")
        assert not any(word in template_only for word in FORBIDDEN_WORDS), template_only
        out.append(reminder)
    return out


def upcoming(db: Session, user: User, days: int, now: datetime | None = None) -> list[Reminder]:
    today = (now or datetime.now(UTC)).astimezone(ZoneInfo(user.timezone)).date()
    items = list(db.scalars(sa.select(InventoryItem).where(
        InventoryItem.user_id == user.id,
        InventoryItem.status == InventoryStatus.ACTIVE,
        not_deleted(InventoryItem),
    )))
    from app.services.recipes import usable_items

    return build_reminders(usable_items(db, user, items, now), today, days)  # 먹지 않기를 권하는 식품은 '먼저 먹을 것' 알림에서 뺀다
