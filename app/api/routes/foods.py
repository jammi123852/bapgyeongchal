"""음식 이름 자동완성 + 말로 한 등록 문장 해석 라우트."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models import User
from app.core.enums import StorageType
from app.services.food_names import suggest_names
from app.services.speech_parse import parse_spoken_foods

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


class SpeechRequest(BaseModel):
    # 폰·브라우저 음성 인식이 만든 글자 (소리는 서버로 오지 않는다)
    text: str = Field(min_length=1, max_length=300)


class SpokenFoodOut(BaseModel):
    name: str
    expiry_date: date | None
    storage_type: StorageType | None


@router.post("/parse-speech", response_model=list[SpokenFoodOut])
def parse_speech(body: SpeechRequest, user: User = Depends(get_current_user)) -> list[SpokenFoodOut]:
    """'두부 내일까지, 우유 냉장 일주일' → 음식 후보 목록. 저장하지 않는다 (앱이 보여준 뒤 사용자가 저장)."""
    today = datetime.now(UTC).astimezone(ZoneInfo(user.timezone)).date()
    return [SpokenFoodOut(name=f.name, expiry_date=f.expiry_date, storage_type=f.storage_type)
            for f in parse_spoken_foods(body.text, today)]
