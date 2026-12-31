"""먹은 것 기록 (냉장고 밖 식사: 외식·배달·직접 조리) + 먹기 전 경고 + 알레르기 설정 (밥경찰 기능, 2026-10-02)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.enums import DiningType, MealFeature
from app.db.session import get_db
from app.models import MealLog, User
from app.services.food_knowledge import ALLERGENS
from app.services.risk_profile import warnings_for

router = APIRouter(tags=["meals"])


def _clean(values: list[str] | None) -> list[str] | None:
    if values is None:
        return None
    out: list[str] = []
    for raw in values:
        v = raw.strip()
        if len(v) > 20:
            raise ValueError("재료 이름은 20자까지예요.")
        if v and v not in out:
            out.append(v)
    return out or None


class MealCreate(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    hours_ago: int = Field(default=0, ge=0, le=72)  # 먹은 때 (지금부터 몇 시간 전)
    dining_type: DiningType = DiningType.UNKNOWN
    features: list[MealFeature] = Field(default_factory=list, max_length=6)
    main_ingredients: list[str] | None = Field(default=None, max_length=8)

    _ing = field_validator("main_ingredients")(lambda cls, v: _clean(v))  # noqa: E731

    @field_validator("name")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("음식 이름을 입력해 주세요.")
        return v


class WarningOut(BaseModel):
    code: str
    text: str


class MealOut(BaseModel):
    id: uuid.UUID
    name: str
    eaten_at: datetime
    dining_type: DiningType
    features: list[MealFeature]
    main_ingredients: list[str] | None
    # FINAL-2: 먹은 시각 정확도(EXACT/RANGE/DATE/UNKNOWN). UNKNOWN 이면 eaten_at 은 '기록한 시각'일 뿐 실제로 먹은 때가 아니다
    eaten_precision: str | None = None
    eaten_latest: datetime | None = None
    recorded_at: datetime | None = None


class MealCreated(BaseModel):
    meal: MealOut
    warnings: list[WarningOut]


def _out(m: MealLog) -> MealOut:
    return MealOut(id=m.id, name=m.name, eaten_at=m.eaten_at, dining_type=m.dining_type,
                   features=[MealFeature(f) for f in m.features], main_ingredients=m.main_ingredients,
                   eaten_precision=getattr(m, "eaten_precision", None), eaten_latest=getattr(m, "eaten_latest", None),
                   recorded_at=getattr(m, "created_at", None))


@router.post("/meals", response_model=MealCreated, status_code=status.HTTP_201_CREATED)
def create_meal(body: MealCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> MealCreated:
    meal = MealLog(user_id=user.id, name=body.name, eaten_at=datetime.now(UTC) - timedelta(hours=body.hours_ago),
                   dining_type=body.dining_type, features=list(dict.fromkeys(f.value for f in body.features)),
                   main_ingredients=body.main_ingredients)
    db.add(meal)
    db.commit()
    warnings = warnings_for(db, user, meal.name, meal.main_ingredients, meal.features)
    return MealCreated(meal=_out(meal), warnings=[WarningOut(**w) for w in warnings])


@router.get("/meals", response_model=list[MealOut])
def list_meals(days: int = Query(default=7, ge=1, le=60), user: User = Depends(get_current_user),
               db: Session = Depends(get_db)) -> list[MealOut]:
    since = datetime.now(UTC) - timedelta(days=days)
    meals = db.scalars(sa.select(MealLog).where(MealLog.user_id == user.id, MealLog.eaten_at >= since)
                       .order_by(MealLog.eaten_at.desc()))
    return [_out(m) for m in meals]


@router.delete("/meals/{meal_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_meal(meal_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> Response:
    meal = db.get(MealLog, meal_id)
    if meal is None or meal.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="기록을 찾을 수 없습니다.")
    db.delete(meal)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/foods/warnings", response_model=list[WarningOut])
def food_warnings(
    name: str = Query(min_length=1, max_length=60),
    ingredients: str = Query(default="", max_length=200, description="쉼표로 구분"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[WarningOut]:
    """먹기 전 경고: 알레르기 재료 / 반복된 특징 / 회복 중 자극적인 음식. 진단이 아니다."""
    parts = [p.strip() for p in ingredients.split(",") if p.strip()]
    return [WarningOut(**w) for w in warnings_for(db, user, name, parts)]


class AllergenOption(BaseModel):
    code: str
    label: str


class AllergensBody(BaseModel):
    allergens: list[str] = Field(max_length=len(ALLERGENS))

    @field_validator("allergens")
    @classmethod
    def _known(cls, v: list[str]) -> list[str]:
        unknown = [c for c in v if c not in ALLERGENS]
        if unknown:
            raise ValueError(f"알 수 없는 알레르기 항목: {', '.join(unknown)}")
        return list(dict.fromkeys(v))


@router.get("/allergens/options", response_model=list[AllergenOption])
def allergen_options() -> list[AllergenOption]:
    """식약처 알레르기 유발물질 표시 대상 목록."""
    return [AllergenOption(code=c, label=label) for c, (label, _) in ALLERGENS.items()]


@router.get("/me/allergens", response_model=AllergensBody)
def my_allergens(user: User = Depends(get_current_user)) -> AllergensBody:
    return AllergensBody(allergens=user.allergens or [])


@router.put("/me/allergens", response_model=AllergensBody)
def set_allergens(body: AllergensBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> AllergensBody:
    user.allergens = body.allergens or None
    db.commit()
    return AllergensBody(allergens=user.allergens or [])
