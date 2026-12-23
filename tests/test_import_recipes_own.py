"""scripts/import_recipes_own.py — 밥경찰 자체 레시피(data/own_recipes/*.json) 적재.

확인: 같은 입력을 두 번 돌려도 행 수가 늘지 않음(idempotent) / 자체 레시피도 냉장고
매칭·기본 양념 제외가 다른 출처와 동일하게 동작 / '쉬운 요리' 플래그.

주의: scripts/import_recipes_own.py 의 main() 은 app.db.session.SessionLocal (DATABASE_URL,
개발 DB) 을 그대로 쓴다 — pytest 는 TEST_DATABASE_URL 의 test_engine 을 쓰므로, 테스트는
main() 을 부르지 않고 import_items(items, db) 에 테스트 세션을 직접 넘겨 검증한다
(개발 DB 를 건드리지 않기 위함).
"""

from __future__ import annotations

from datetime import timedelta
from zoneinfo import ZoneInfo
from datetime import datetime

import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from scripts.import_recipes_own import import_items
from app.core.enums import RecipeSource
from app.models import Recipe
from tests.conftest import signup_headers


def local_today():
    return datetime.now(ZoneInfo("Asia/Seoul")).date()


SAMPLE = [
    {
        "id": "own-test-001",
        "name": "계란볶음밥",
        "servings": 1,
        "minutes": 10,
        "ingredients": [
            {"name": "밥", "amount": "1공기"},
            {"name": "계란", "amount": "2개"},
            {"name": "대파", "amount": "1/3대"},
            {"name": "간장", "amount": "1작은술"},
            {"name": "식용유", "amount": "1큰술"},
            {"name": "소금", "amount": "약간"},
        ],
        "steps": [
            "대파를 송송 썬다.",
            "팬에 식용유를 두르고 대파를 볶아 향을 낸다.",
            "계란을 깨 넣고 저어 가며 완전히 익힌다.",
            "밥을 넣고 고루 볶은 뒤 간장을 팬 가장자리에 둘러 섞는다.",
        ],
        "tip": "식은 밥을 쓰면 덜 질척해요.",
    },
]


def test_import_is_idempotent(db: Session) -> None:
    result1 = import_items(SAMPLE, db)
    db.flush()
    assert result1 == {"upserted": 1, "skipped_no_ingredients": 0, "ingredients_mean": 6.0}

    result2 = import_items(SAMPLE, db)
    db.flush()
    assert result2["upserted"] == 1

    rows = db.scalars(sa.select(Recipe).where(Recipe.source == RecipeSource.OWN,
                                              Recipe.external_id == "own-test-001")).all()
    assert len(rows) == 1  # 두 번 돌려도 upsert, 늘지 않음


def test_recipe_fields_and_tags(db: Session) -> None:
    import_items(SAMPLE, db)
    db.flush()
    recipe = db.scalar(sa.select(Recipe).where(Recipe.external_id == "own-test-001"))
    assert recipe.source == RecipeSource.OWN
    assert recipe.image_url is None
    assert recipe.category is None
    # 밥·볶음밥 류라 '밥·죽'(이름 규칙 '밥') 태그가 붙는다
    assert "밥·죽" in recipe.tags


def test_own_recipe_matches_fridge_like_other_sources(db: Session, api: TestClient) -> None:
    import_items(SAMPLE, db)
    db.flush()
    headers = signup_headers(api)
    body = {"custom_name": "계란", "expiry_date": (local_today() + timedelta(days=1)).isoformat()}
    assert api.post("/inventory", json=body, headers=headers).status_code == 201

    suggestions = api.get("/recipes/suggest", headers=headers).json()
    [s] = [r for r in suggestions if r["name"] == "계란볶음밥"]
    assert s["source"] == "OWN"
    assert s["url"] is None
    assert s["image_url"] is None
    assert s["uses"][0]["name"] == "계란"
    # 간장·식용유·소금은 기본 양념(PANTRY) 이라 '더 필요' 에서 빠진다. 밥·대파만 남는다
    missing_names = {m["name"] for m in s["missing"]}
    assert missing_names == {"밥", "대파"}


def test_own_recipe_easy_flag(db: Session) -> None:
    # 재료 6개(<=8)·단계 4개(<=6) → is_easy() 기준을 만족해야 한다
    import_items(SAMPLE, db)
    db.flush()
    recipe = db.scalar(sa.select(Recipe).where(Recipe.external_id == "own-test-001"))
    from app.services.recipes import is_easy

    assert len(recipe.ingredients) == 6
    assert len(recipe.steps) == 4
    assert is_easy(recipe) is True


def test_skips_recipe_with_no_parseable_ingredients(db: Session) -> None:
    bad = [{"id": "own-test-bad", "name": "빈 레시피", "ingredients": [], "steps": []}]
    result = import_items(bad, db)
    assert result == {"upserted": 0, "skipped_no_ingredients": 1, "ingredients_mean": 0}
