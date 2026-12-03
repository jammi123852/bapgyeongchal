"""음식 이름 자동완성 라우트."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models import User
from app.services.food_names import suggest_names

router = APIRouter(prefix="/foods", tags=["foods"])


class FoodNameSuggestion(BaseModel):
    name: str
    source: str  # mine: 내가 전에 등록 / common: 레시피 재료 이름
    last_days: int | None  # 지난번 등록 때 등록일 → 소비기한 일수 (mine 만)


@router.get("/suggest", response_model=list[FoodNameSuggestion])
def suggest(
    q: str = Query(min_length=1, max_length=30),
    limit: int = Query(default=8, ge=1, le=20),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[FoodNameSuggestion]:
    return [FoodNameSuggestion(name=f.name, source=f.source, last_days=f.last_days)
            for f in suggest_names(db, user, q, limit)]
