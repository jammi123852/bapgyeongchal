"""매일 아침 알림 문구 라우트 (앱이 받아서 폰 로컬 알림으로 예약)."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models import User
from app.services.reminders import upcoming

router = APIRouter(prefix="/reminders", tags=["reminders"])


class ReminderResponse(BaseModel):
    date: date  # 사용자 현지 날짜. 앱이 이 날 아침 시각에 예약한다
    title: str
    body: str
    today_count: int
    tomorrow_count: int


@router.get("/upcoming", response_model=list[ReminderResponse])
def upcoming_reminders(
    days: int = Query(default=7, ge=1, le=14),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ReminderResponse]:
    """오늘부터 days 일 동안 알림이 필요한 날만 (그날·다음 날까지인 음식이 있는 날)."""
    return [ReminderResponse(date=r.date, title=r.title, body=r.body, today_count=r.today_count,
                             tomorrow_count=r.tomorrow_count) for r in upcoming(db, user, days)]
