"""냉장고 성적표 라우트."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models import User
from app.services.stats import MonthStats, current_month, month_stats, previous_month

router = APIRouter(prefix="/stats", tags=["stats"])


class WastedFood(BaseModel):
    name: str
    count: int


class MonthSummary(BaseModel):
    month: str
    eaten: int
    discarded: int
    expired: int
    partial: int
    eat_rate: float | None  # 다 먹음 / (다 먹음 + 버림 + 기한 지남). 기록이 없으면 None
    via_eat_first: int
    via_recipe: int
    waste_value_low: int | None  # 버린 음식 구매 단위 가격 합 (추정, 원). 가격 아는 음식이 없으면 None
    waste_value_high: int | None
    waste_unpriced: int
    wasted_top: list[WastedFood]


class StatsResponse(BaseModel):
    current: MonthSummary
    previous: MonthSummary


def _summary(s: MonthStats) -> MonthSummary:
    return MonthSummary(
        month=s.month, eaten=s.eaten, discarded=s.discarded, expired=s.expired, partial=s.partial,
        eat_rate=s.eat_rate, via_eat_first=s.via_eat_first, via_recipe=s.via_recipe,
        waste_value_low=s.waste_value_low, waste_value_high=s.waste_value_high, waste_unpriced=s.waste_unpriced,
        wasted_top=[WastedFood(name=n, count=c) for n, c in s.wasted_top],
    )


@router.get("/month", response_model=StatsResponse)
def month(
    month: str | None = Query(default=None, description="YYYY-MM, 없으면 이번 달"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StatsResponse:
    target = month or current_month(user)
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", target):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="월은 YYYY-MM 형식이어야 합니다.")
    return StatsResponse(
        current=_summary(month_stats(db, user, target)),
        previous=_summary(month_stats(db, user, previous_month(target))),
    )
