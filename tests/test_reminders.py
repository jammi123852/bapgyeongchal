"""매일 아침 알림 문구 (app/services/reminders.py, GET /reminders/upcoming)."""

from __future__ import annotations

import uuid
from datetime import date, timedelta

from fastapi.testclient import TestClient

from app.models import InventoryItem
from app.services.eat_first import FORBIDDEN_WORDS
from app.services.reminders import build_reminders
from tests.conftest import signup_headers

TODAY = date(2026, 9, 30)


def item(name: str, days: int | None = None, opened_days_ago: int | None = None) -> InventoryItem:
    return InventoryItem(
        id=uuid.uuid4(), user_id=uuid.uuid4(), custom_name=name,
        expiry_date=TODAY + timedelta(days=days) if days is not None else None,
        opened_date=TODAY - timedelta(days=opened_days_ago) if opened_days_ago is not None else None,
    )


def test_groups_today_and_tomorrow_per_day() -> None:
    reminders = build_reminders([item("두부", 0), item("우유", 1), item("계란", 3), item("김치", None)], TODAY, 7)
    assert [r.date for r in reminders] == [TODAY, TODAY + timedelta(days=1), TODAY + timedelta(days=2),
                                           TODAY + timedelta(days=3)]
    first = reminders[0]
    assert first.title == "오늘 먼저 먹을 것 2개"
    assert first.body == "오늘까지: 두부\n내일까지: 우유"
    assert reminders[1].body == "오늘까지: 우유"
    assert reminders[2].body == "내일까지: 계란"


def test_opened_item_uses_open_limit_and_expired_excluded() -> None:
    # 소비기한은 10일 뒤지만 2일 전에 개봉 → 실질 기한 = 개봉 + 3일 = 내일
    reminders = build_reminders([item("우유", 10, opened_days_ago=2), item("상한우유", -1)], TODAY, 3)
    assert reminders[0].body == "내일까지: 우유"
    assert all("상한우유" not in r.body for r in reminders)


def test_many_names_are_truncated_and_no_forbidden_words() -> None:
    reminders = build_reminders([item(f"음식{i}", 0) for i in range(5)], TODAY, 1)
    assert reminders[0].body == "오늘까지: 음식0, 음식1, 음식2 외 2개"
    text = reminders[0].title + reminders[0].body
    assert not any(word in text for word in FORBIDDEN_WORDS)


def test_no_due_items_no_reminders() -> None:
    assert build_reminders([item("쌀", 30)], TODAY, 7) == []


def test_api(api: TestClient) -> None:
    headers = signup_headers(api)
    assert api.get("/reminders/upcoming", headers=headers).json() == []
    assert api.get("/reminders/upcoming").status_code == 401
    assert api.get("/reminders/upcoming?days=30", headers=headers).status_code == 422
