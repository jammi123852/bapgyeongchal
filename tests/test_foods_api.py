"""음식 이름 자동완성 (GET /foods/suggest).

확인: 내 기록이 먼저 / 앞부분 일치가 먼저 / 지난번 기한 간격 / 다른 사용자 기록은 안 보임 /
레시피에 2번 이상 나온 이름만 / 수식어 붙은 표기('다진 마늘')는 후보에서 제외.
"""

from __future__ import annotations

import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

import app.services.food_names as food_names
from app.core.enums import RecipeSource
from app.models import Recipe
from app.services.recipes import build_ingredients
from tests.conftest import signup_headers


@pytest.fixture(autouse=True)
def fresh_vocabulary() -> Generator[None, None, None]:
    food_names._common_cache = None  # 테스트마다 레시피가 달라서 캐시를 비운다
    yield
    food_names._common_cache = None


def add_recipe(db: Session, ingredients: list[str]) -> None:
    db.add(Recipe(source=RecipeSource.FOODSAFETY, external_id=uuid.uuid4().hex, name="테스트",
                  ingredients=build_ingredients(ingredients), fetched_at=datetime.now(UTC)))
    db.flush()


def add_item(api: TestClient, headers: dict[str, str], name: str, days: int | None) -> None:
    body: dict[str, object] = {"custom_name": name}
    if days is not None:
        today = datetime.now(ZoneInfo("Asia/Seoul")).date()
        body["expiry_date"] = (today + timedelta(days=days)).isoformat()
    assert api.post("/inventory", json=body, headers=headers).status_code == 201


def suggest(api: TestClient, headers: dict[str, str], q: str) -> list[dict]:
    response = api.get("/foods/suggest", params={"q": q}, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_mine_first_with_last_days_then_common(api: TestClient, db: Session) -> None:
    for _ in range(2):
        add_recipe(db, ["두부", "두유", "다진 마늘", "두릅"])
    add_recipe(db, ["두부강된장"])  # 한 번만 나온 이름은 후보 아님
    headers = signup_headers(api)
    add_item(api, headers, "순두부", 5)  # 내 기록 (중간 포함)
    add_item(api, headers, "두부", 7)  # 내 기록 (앞부분 일치)

    result = suggest(api, headers, "두")
    assert [(r["name"], r["source"]) for r in result[:2]] == [("두부", "mine"), ("순두부", "mine")]
    assert result[0]["last_days"] == 7 and result[1]["last_days"] == 5
    common = [r["name"] for r in result if r["source"] == "common"]
    assert common == ["두유", "두릅"]  # '두부' 는 내 기록과 중복이라 제외, '두부강된장' 은 1회
    assert all(r["last_days"] is None for r in result if r["source"] == "common")


def test_modifier_names_excluded(api: TestClient, db: Session) -> None:
    # 한 레시피 안에서는 같은 재료로 합쳐지므로 두 표기를 다른 레시피에 넣는다
    for _ in range(2):
        add_recipe(db, ["다진 마늘"])
        add_recipe(db, ["마늘"])
    headers = signup_headers(api)
    assert [r["name"] for r in suggest(api, headers, "마")] == ["마늘"]
    assert suggest(api, headers, "다진") == []


def test_other_users_names_hidden_and_no_expiry_means_no_last_days(api: TestClient, db: Session) -> None:
    owner = signup_headers(api)
    add_item(api, owner, "엄마 반찬", None)
    assert suggest(api, owner, "엄마")[0] == {"name": "엄마 반찬", "source": "mine", "last_days": None}
    other = signup_headers(api)
    assert suggest(api, other, "엄마") == []


def test_query_validation(api: TestClient) -> None:
    headers = signup_headers(api)
    assert api.get("/foods/suggest", params={"q": ""}, headers=headers).status_code == 422
    assert api.get("/foods/suggest", params={"q": "두"}).status_code == 401
