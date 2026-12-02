"""임박 재료 요리 추천 (GET /recipes/suggest).

확인: 임박(오늘~D-3) 재료가 든 요리만 / 기한 지난 음식은 재료로 안 씀 / 순위 규칙 /
기본 양념은 '더 필요' 에서 제외 / 다른 사용자 냉장고는 안 봄 / 유튜브는 영상 주소와 출처.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.enums import RecipeSource, UserActionType
from app.models import IngredientPrice, Recipe, UserAction
from app.services.recipes import build_ingredients
from tests.conftest import signup_headers


def local_today() -> date:
    return datetime.now(ZoneInfo("Asia/Seoul")).date()


def add_recipe(db: Session, name: str, ingredients: list[str | tuple[str, str]],
               source: RecipeSource = RecipeSource.FOODSAFETY, external_id: str | None = None,
               tags: list[str] | None = None) -> Recipe:
    recipe = Recipe(source=source, external_id=external_id or uuid.uuid4().hex, name=name,
                    ingredients=build_ingredients(ingredients), steps=["1. 만든다."] if source == RecipeSource.FOODSAFETY else None,
                    tags=tags or [], fetched_at=datetime.now(UTC))
    db.add(recipe)
    db.flush()
    return recipe


def add_item(api: TestClient, headers: dict[str, str], name: str, days: int | None) -> None:
    body: dict[str, object] = {"custom_name": name}
    if days is not None:
        body["expiry_date"] = (local_today() + timedelta(days=days)).isoformat()
    response = api.post("/inventory", json=body, headers=headers)
    assert response.status_code == 201, response.text


def suggest(api: TestClient, headers: dict[str, str]) -> list[dict]:
    response = api.get("/recipes/suggest", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_requires_auth(api: TestClient) -> None:
    assert api.get("/recipes/suggest").status_code == 401


def test_only_recipes_with_urgent_items(api: TestClient, db: Session) -> None:
    add_recipe(db, "두부조림", ["두부", "간장", "대파"])
    add_recipe(db, "감자볶음", ["감자", "소금"])
    headers = signup_headers(api)
    add_item(api, headers, "두부", 2)
    add_item(api, headers, "감자", 20)  # 임박 아님
    names = [s["name"] for s in suggest(api, headers)]
    assert names == ["두부조림"]


def test_no_urgent_items_returns_empty(api: TestClient, db: Session) -> None:
    add_recipe(db, "두부조림", ["두부", "간장"])
    headers = signup_headers(api)
    add_item(api, headers, "두부", 10)
    assert suggest(api, headers) == []


def test_expired_item_not_used(api: TestClient, db: Session) -> None:
    add_recipe(db, "두부조림", ["두부", "간장"])
    headers = signup_headers(api)
    add_item(api, headers, "두부", -1)
    assert suggest(api, headers) == []


def test_ranking_and_missing(api: TestClient, db: Session) -> None:
    add_recipe(db, "두부계란찜", ["연두부", "달걀", "시금치", "소금"])
    add_recipe(db, "두부조림", ["두부", "간장", "대파"])
    add_recipe(db, "계란말이", ["계란", "대파", "당근", "소금"])
    headers = signup_headers(api)
    add_item(api, headers, "두부", 1)
    add_item(api, headers, "계란", 3)
    add_item(api, headers, "대파", 30)
    result = suggest(api, headers)
    # 1순위 = 더 사야 할 재료 수: 두부조림 0개 → 1위.
    # 두부계란찜(시금치)·계란말이(당근) 모두 1개로 동률 → 임박 재료 2개(두부·계란) > 1개(계란)
    assert [s["name"] for s in result] == ["두부조림", "두부계란찜", "계란말이"]
    assert result[0]["missing"] == []
    second = result[1]
    assert {u["name"] for u in second["uses"]} == {"두부", "계란"}
    assert [m["name"] for m in second["missing"]] == ["시금치"]  # 소금은 기본 양념이라 제외
    assert [m["name"] for m in result[2]["missing"]] == ["당근"]


def test_other_users_fridge_ignored(api: TestClient, db: Session) -> None:
    add_recipe(db, "두부조림", ["두부", "간장"])
    owner = signup_headers(api)
    add_item(api, owner, "두부", 1)
    other = signup_headers(api)
    assert suggest(api, other) == []


def test_youtube_recipe_has_url_and_attribution(api: TestClient, db: Session) -> None:
    add_recipe(db, "백종원 두부조림", ["두부", "간장"], RecipeSource.YOUTUBE, external_id="abcDEF12345")
    headers = signup_headers(api)
    add_item(api, headers, "두부", 0)
    [s] = suggest(api, headers)
    assert s["source"] == "YOUTUBE"
    assert s["url"] == "https://www.youtube.com/watch?v=abcDEF12345"
    assert s["video_id"] == "abcDEF12345"
    assert s["steps"] is None
    assert s["attribution"] == "YouTube"


# --- '이 요리 했어요' (POST /recipes/{id}/cooked) ---

def item_ids(api: TestClient, headers: dict[str, str]) -> dict[str, str]:
    return {i["custom_name"]: i["id"] for i in api.get("/inventory", headers=headers).json()}


def test_cooked_consumes_all_items_with_recipe_link(api: TestClient, db: Session) -> None:
    recipe = add_recipe(db, "두부계란찜", ["두부", "계란"])
    headers = signup_headers(api)
    add_item(api, headers, "두부", 1)
    add_item(api, headers, "계란", 3)
    add_item(api, headers, "우유", 2)
    ids = item_ids(api, headers)
    response = api.post(f"/recipes/{recipe.id}/cooked", json={"item_ids": [ids["두부"], ids["계란"]]}, headers=headers)
    assert response.status_code == 201, response.text
    assert set(response.json()["consumed_item_ids"]) == {ids["두부"], ids["계란"]}

    remaining = item_ids(api, headers)  # 목록은 활성 재고만
    assert set(remaining) == {"우유"}
    actions = db.scalars(sa.select(UserAction).where(UserAction.recipe_id == recipe.id)).all()
    assert {str(a.inventory_item_id) for a in actions} == {ids["두부"], ids["계란"]}
    assert all(a.action_type == UserActionType.CONSUMED for a in actions)


def test_cooked_is_all_or_nothing(api: TestClient, db: Session) -> None:
    recipe = add_recipe(db, "두부조림", ["두부"])
    owner = signup_headers(api)
    add_item(api, owner, "두부", 1)
    other = signup_headers(api)
    add_item(api, other, "계란", 1)
    mine, theirs = item_ids(api, owner)["두부"], item_ids(api, other)["계란"]
    response = api.post(f"/recipes/{recipe.id}/cooked", json={"item_ids": [mine, theirs]}, headers=owner)
    assert response.status_code == 404
    assert "두부" in item_ids(api, owner)  # 내 두부도 그대로 (전부 취소)


def test_cooked_rejects_already_consumed_and_unknown_recipe(api: TestClient, db: Session) -> None:
    recipe = add_recipe(db, "두부조림", ["두부"])
    headers = signup_headers(api)
    add_item(api, headers, "두부", 1)
    tofu = item_ids(api, headers)["두부"]
    assert api.post(f"/recipes/{recipe.id}/cooked", json={"item_ids": [tofu]}, headers=headers).status_code == 201
    assert api.post(f"/recipes/{recipe.id}/cooked", json={"item_ids": [tofu]}, headers=headers).status_code == 409
    assert api.post(f"/recipes/{uuid.uuid4()}/cooked", json={"item_ids": [tofu]}, headers=headers).status_code == 404
    assert api.post(f"/recipes/{recipe.id}/cooked", json={"item_ids": []}, headers=headers).status_code == 422


# --- 분류 칩·재료 양 ---

def test_style_filter_and_counts(api: TestClient, db: Session) -> None:
    add_recipe(db, "두부조림", ["두부", "간장"], tags=["조림"])
    add_recipe(db, "두부된장찌개", ["두부", "된장", "애호박"], tags=["국·탕·찌개"])
    add_recipe(db, "두부김치", ["두부", "김치"], tags=[])
    headers = signup_headers(api)
    add_item(api, headers, "두부", 1)

    assert [s["name"] for s in api.get("/recipes/suggest?style=조림", headers=headers).json()] == ["두부조림"]
    stew = api.get("/recipes/suggest", params={"style": "국·탕·찌개"}, headers=headers).json()
    assert [s["name"] for s in stew] == ["두부된장찌개"]
    assert stew[0]["tags"] == ["국·탕·찌개"]
    assert len(suggest(api, headers)) == 3  # 전체
    assert api.get("/recipes/suggest?style=없는분류", headers=headers).status_code == 422

    counts = {c["style"]: c["count"] for c in api.get("/recipes/styles", headers=headers).json()}
    assert counts["조림"] == 1 and counts["국·탕·찌개"] == 1 and counts["볶음"] == 0
    assert list(counts)[:2] == ["국·탕·찌개", "조림"]  # 앱에 보이는 순서


def test_amounts_in_uses_and_missing(api: TestClient, db: Session) -> None:
    add_recipe(db, "두부된장찌개", [("두부", "100g (1/3모)"), ("애호박", "50g"), ("된장", "1큰술")])
    headers = signup_headers(api)
    add_item(api, headers, "두부", 1)
    [s] = suggest(api, headers)
    assert s["uses"][0]["amount"] == "100g (1/3모)"
    assert s["missing"] == [{"name": "애호박", "amount": "50g", "price": None}]  # 된장은 기본 양념, 가격표 비어 있음
    assert s["missing_price_low"] is None and s["missing_unpriced"] == 1


def test_missing_prices_range_alias_and_unpriced(api: TestClient, db: Session) -> None:
    db.add_all([
        IngredientPrice(key="애호박", unit="1개", price_low=1680, price_high=1680, products=["애호박"],
                        observations=18, survey_month="2026-08", source="test"),
        IngredientPrice(key="소고기", unit="100g", price_low=6900, price_high=16800, products=["a", "b"],
                        observations=22, survey_month="2026-08", source="test"),
    ])
    add_recipe(db, "애호박쇠고기볶음", [("두부", "100g"), ("애호박", "1/2개"), ("쇠고기", "50g"), ("파프리카", "1/4개")])
    headers = signup_headers(api)
    add_item(api, headers, "두부", 1)
    [s] = suggest(api, headers)
    by_name = {m["name"]: m["price"] for m in s["missing"]}
    assert by_name["애호박"] == {"unit": "1개", "low": 1680, "high": 1680, "survey_month": "2026-08"}
    assert by_name["쇠고기"]["low"] == 6900  # '쇠고기' → 가격표 '소고기' (별칭)
    assert by_name["파프리카"] is None  # 가격표에 없음
    assert (s["missing_price_low"], s["missing_price_high"], s["missing_unpriced"]) == (8580, 18480, 1)
