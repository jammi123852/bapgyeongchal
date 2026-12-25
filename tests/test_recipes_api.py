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
    # 된장은 기본 양념, 가격표 비어 있음. 애호박은 조금 쓰는 양념 목록에 없어 optional 아님
    # buy_hint 는 app/services/buy_units.py 근사치: 애호박 1개 약 300g → 50g 은 한 개의 1/4 미만
    assert s["missing"] == [{"name": "애호박", "amount": "50g", "price": None, "optional": False,
                            "buy_hint": "1개보다 훨씬 적게 필요 (1개 약 300g)", "cost_low": None, "cost_high": None,
                            "use_low": None, "use_high": None, "leftover_count": 0, "leftover_names": []}]
    assert s["missing_price_low"] is None and s["missing_unpriced"] == 1


def test_easy_field_filter_and_chip(api: TestClient, db: Session) -> None:
    add_recipe(db, "두부된장국", ["두부", "된장", "대파", "소금"])  # 4개 → 쉬운 요리
    add_recipe(db, "잡채", ["두부", "당면", "당근", "시금치", "양파", "표고버섯", "돼지고기", "간장", "설탕", "깨"])  # 10개 → 아님
    headers = signup_headers(api)
    add_item(api, headers, "두부", 1)
    result = suggest(api, headers)
    by_name = {s["name"]: s for s in result}
    assert by_name["두부된장국"]["easy"] is True
    assert by_name["잡채"]["easy"] is False

    easy_only = api.get("/recipes/suggest", params={"style": "쉬운 요리"}, headers=headers).json()
    assert [s["name"] for s in easy_only] == ["두부된장국"]

    counts = {c["style"]: c["count"] for c in api.get("/recipes/styles", headers=headers).json()}
    assert counts["쉬운 요리"] == 1
    assert list(counts)[-1] == "쉬운 요리"  # 앱에 보이는 순서: 맨 끝


def test_optional_seasoning_missing(api: TestClient, db: Session) -> None:
    add_recipe(db, "계란찜", [("두부", "100g"), ("계피가루", "약간"), ("애호박", "50g")])
    headers = signup_headers(api)
    add_item(api, headers, "두부", 1)
    [s] = suggest(api, headers)
    by_name = {m["name"]: m["optional"] for m in s["missing"]}
    assert by_name["계피가루"] is True  # 조금 쓰는 양념 목록 + 소량 표기 → 빼도 됨
    assert by_name["애호박"] is False  # 메인 채소
    assert s["missing_unpriced"] == 1  # 계피가루(optional)는 '가격 모르는 재료' 에서 빠지고 애호박만 셈


def test_optional_requires_both_curated_name_and_small_amount(api: TestClient, db: Session) -> None:
    add_recipe(db, "요리", [("두부", "100g"), ("계피가루", "2큰술"), ("애호박", "약간")])
    headers = signup_headers(api)
    add_item(api, headers, "두부", 1)
    [s] = suggest(api, headers)
    by_name = {m["name"]: m["optional"] for m in s["missing"]}
    assert by_name["계피가루"] is False  # 목록에는 있지만 양이 많음(2큰술)
    assert by_name["애호박"] is False  # 양은 적지만 목록에 없는 메인 채소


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
    costs = {m["name"]: (m["cost_low"], m["cost_high"]) for m in s["missing"]}
    # 애호박은 '1개' 단위 → 한 개 값 그대로. 소고기는 '100g' 당 가격 → 레시피 50g 만큼(절반, 10원 올림)
    assert costs["애호박"] == (1680, 1680)
    assert costs["쇠고기"] == (3450, 8400)
    assert costs["파프리카"] == (None, None)
    assert (s["missing_price_low"], s["missing_price_high"], s["missing_unpriced"]) == (1680 + 3450, 1680 + 8400, 1)
    # 쓰는 만큼: 애호박 1/2개 → 한 개 값의 절반, 소고기는 이미 필요한 g 만큼이라 사는 값과 같다
    uses = {m["name"]: (m["use_low"], m["use_high"]) for m in s["missing"]}
    assert uses["애호박"] == (840, 840)
    assert uses["쇠고기"] == (3450, 8400)
    assert uses["파프리카"] == (None, None)
    assert (s["missing_use_low"], s["missing_use_high"]) == (840 + 3450, 840 + 8400)


def test_use_cost_for_bundle_units(api: TestClient, db: Session) -> None:
    db.add_all([
        IngredientPrice(key="쌀", unit="4kg", price_low=25980, price_high=25980, products=["a"],
                        observations=5, survey_month="2026-08", source="test"),
        IngredientPrice(key="파", unit="1단(500~800g)", price_low=3100, price_high=3100, products=["b"],
                        observations=5, survey_month="2026-08", source="test"),
    ])
    add_recipe(db, "두부죽", [("두부", "100g"), ("쌀", "100g"), ("대파", "10g")])
    headers = signup_headers(api)
    add_item(api, headers, "두부", 1)
    [s] = suggest(api, headers)
    by_name = {m["name"]: m for m in s["missing"]}
    # 사는 값은 묶음 그대로(쌀 4kg 한 포대), 쓰는 만큼은 100g/4kg
    assert (by_name["쌀"]["cost_low"], by_name["쌀"]["use_low"], by_name["쌀"]["use_high"]) == (25980, 650, 650)
    # 대파 10g: 800g 단이면 40원, 500g 단이면 70원 (10원 올림)
    assert (by_name["대파"]["use_low"], by_name["대파"]["use_high"]) == (40, 70)
    assert (s["missing_price_low"], s["missing_use_low"], s["missing_use_high"]) == (25980 + 3100, 690, 720)
