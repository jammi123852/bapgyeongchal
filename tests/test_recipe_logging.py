"""요리 추천 기록 (POST /recipes/suggest, /batches/{id}/shown, /recommendations/{id}/events, cooked 귀속).

확인: 카드마다 순위·스냅샷 1행 / 계산만 하면 shown_at null, shown 은 처음 한 번만 /
남의 batch·카드는 404 / 이벤트 종류 검사 / 요리했어요 귀속은 같은 요리의 내 카드만 /
추천이 없으면 기록 없음 / GET 응답과 같은 순서.
"""

from __future__ import annotations

import uuid

import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.enums import RecipeEventType
from app.models import RecipeRecommendation, RecipeRecommendationEvent, UserAction
from tests.conftest import signup_headers
from tests.test_recipes_api import add_item, add_recipe


def post_suggest(api: TestClient, headers: dict[str, str], query: str = "") -> dict:
    response = api.post(f"/recipes/suggest{query}", headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def setup_fridge(api: TestClient, db: Session) -> dict[str, str]:
    add_recipe(db, "두부조림", ["두부", "간장", "대파"], tags=["조림"])
    add_recipe(db, "두부계란국", ["두부", "계란", "소금"], tags=["국·탕·찌개"])
    headers = signup_headers(api)
    add_item(api, headers, "두부", 1)
    add_item(api, headers, "계란", 5)
    return headers


def test_requires_auth(api: TestClient) -> None:
    assert api.post("/recipes/suggest").status_code == 401
    assert api.post(f"/recipes/batches/{uuid.uuid4()}/shown").status_code == 401


def test_batch_rows_match_cards(api: TestClient, db: Session) -> None:
    headers = setup_fridge(api, db)
    body = post_suggest(api, headers)
    cards = body["suggestions"]
    assert body["algorithm_version"] == "recipe_rank_v1"
    # GET 과 같은 추천·순서
    get_names = [s["name"] for s in api.get("/recipes/suggest", headers=headers).json()]
    assert [c["name"] for c in cards] == get_names == ["두부계란국", "두부조림"]

    rows = list(db.scalars(sa.select(RecipeRecommendation).where(
        RecipeRecommendation.recommendation_batch_id == uuid.UUID(body["batch_id"])
    ).order_by(RecipeRecommendation.rank)))
    assert [str(r.id) for r in rows] == [c["recommendation_id"] for c in cards]
    assert [r.rank for r in rows] == [1, 2]
    assert all(r.shown_at is None for r in rows)  # 계산만 했으면 노출 아님

    snap = rows[0].feature_snapshot
    assert snap["snapshot_version"] == "2"
    assert snap["algorithm"] == {"version": "recipe_rank_v1", "rank": 1}
    assert snap["recipe"]["missing_count"] == 0
    assert snap["recipe"]["fridge_count"] == 2
    assert snap["recipe"]["urgent_count"] == 1
    assert {u["days_left"] for u in snap["recipe"]["uses"]} == {1, 5}
    assert snap["context"]["style_filter"] is None
    assert snap["context"]["inventory_active_count"] == 2
    assert snap["context"]["inventory_urgent_count"] == 1
    assert snap["context"]["candidate_count"] == 2


def test_style_is_recorded(api: TestClient, db: Session) -> None:
    headers = setup_fridge(api, db)
    body = post_suggest(api, headers, "?style=조림")
    assert [c["name"] for c in body["suggestions"]] == ["두부조림"]
    row = db.get(RecipeRecommendation, uuid.UUID(body["suggestions"][0]["recommendation_id"]))
    assert row is not None and row.style == "조림"
    assert row.feature_snapshot["context"]["style_filter"] == "조림"
    assert row.feature_snapshot["context"]["candidate_count"] == 1
    assert api.post("/recipes/suggest?style=없는분류", headers=headers).status_code == 422


def test_no_suggestions_no_rows(api: TestClient, db: Session) -> None:
    add_recipe(db, "두부조림", ["두부", "간장"])
    headers = signup_headers(api)
    add_item(api, headers, "두부", 10)  # 임박 아님
    body = post_suggest(api, headers)
    assert body["suggestions"] == []
    assert db.scalar(sa.select(sa.func.count()).select_from(RecipeRecommendation).where(
        RecipeRecommendation.recommendation_batch_id == uuid.UUID(body["batch_id"])
    )) == 0
    assert api.post(f"/recipes/batches/{body['batch_id']}/shown", headers=headers).status_code == 404


def test_shown_once_and_owner_only(api: TestClient, db: Session) -> None:
    headers = setup_fridge(api, db)
    batch_id = post_suggest(api, headers)["batch_id"]
    other = signup_headers(api)
    assert api.post(f"/recipes/batches/{batch_id}/shown", headers=other).status_code == 404

    assert api.post(f"/recipes/batches/{batch_id}/shown", headers=headers).status_code == 204
    rows = list(db.scalars(sa.select(RecipeRecommendation).where(
        RecipeRecommendation.recommendation_batch_id == uuid.UUID(batch_id))))
    first = [r.shown_at for r in rows]
    assert all(t is not None for t in first)
    assert api.post(f"/recipes/batches/{batch_id}/shown", headers=headers).status_code == 204
    for r in rows:
        db.refresh(r)
    assert [r.shown_at for r in rows] == first  # 처음 한 번만


def test_events(api: TestClient, db: Session) -> None:
    headers = setup_fridge(api, db)
    card = post_suggest(api, headers)["suggestions"][0]["recommendation_id"]
    url = f"/recipes/recommendations/{card}/events"
    assert api.post(url, json={"event_type": "EXPANDED"}, headers=headers).status_code == 204
    assert api.post(url, json={"event_type": "YOUTUBE_OPENED"}, headers=headers).status_code == 204
    assert api.post(url, json={"event_type": "CLICKED"}, headers=headers).status_code == 422
    assert api.post(url, json={"event_type": "EXPANDED"}, headers=signup_headers(api)).status_code == 404
    assert api.post(f"/recipes/recommendations/{uuid.uuid4()}/events", json={"event_type": "EXPANDED"},
                    headers=headers).status_code == 404
    events = list(db.scalars(sa.select(RecipeRecommendationEvent.event_type).where(
        RecipeRecommendationEvent.recipe_recommendation_id == uuid.UUID(card)
    ).order_by(RecipeRecommendationEvent.created_at)))
    assert sorted(events) == sorted([RecipeEventType.EXPANDED, RecipeEventType.YOUTUBE_OPENED])


def test_cooked_attribution(api: TestClient, db: Session) -> None:
    headers = setup_fridge(api, db)
    cards = post_suggest(api, headers)["suggestions"]
    soup, braise = cards[0], cards[1]
    tofu = braise["uses"][0]["item_id"]

    # 다른 요리의 카드로는 귀속 불가
    wrong = api.post(f"/recipes/{braise['recipe_id']}/cooked",
                     json={"item_ids": [tofu], "recommendation_id": soup["recommendation_id"]}, headers=headers)
    assert wrong.status_code == 422
    # 남의 카드도 불가
    other = signup_headers(api)
    add_item(api, other, "두부", 1)
    other_card = post_suggest(api, other)["suggestions"]
    other_braise = next(c for c in other_card if c["name"] == "두부조림")
    stolen = api.post(f"/recipes/{braise['recipe_id']}/cooked",
                      json={"item_ids": [tofu], "recommendation_id": other_braise["recommendation_id"]},
                      headers=headers)
    assert stolen.status_code == 422

    ok = api.post(f"/recipes/{braise['recipe_id']}/cooked",
                  json={"item_ids": [tofu], "recommendation_id": braise["recommendation_id"]}, headers=headers)
    assert ok.status_code == 201, ok.text
    action = db.scalar(sa.select(UserAction).where(UserAction.inventory_item_id == uuid.UUID(tofu)))
    assert action is not None
    assert str(action.recipe_recommendation_id) == braise["recommendation_id"]
    assert str(action.recipe_id) == braise["recipe_id"]


def test_cooked_without_card_is_organic(api: TestClient, db: Session) -> None:
    headers = setup_fridge(api, db)
    card = post_suggest(api, headers)["suggestions"][1]
    tofu = card["uses"][0]["item_id"]
    assert api.post(f"/recipes/{card['recipe_id']}/cooked", json={"item_ids": [tofu]},
                    headers=headers).status_code == 201
    action = db.scalar(sa.select(UserAction).where(UserAction.inventory_item_id == uuid.UUID(tofu)))
    assert action is not None and action.recipe_recommendation_id is None


# --- 요리 화면 모드 (2026-10-02) ---

def test_modes_fridge_and_shop(api: TestClient, db: Session) -> None:
    add_recipe(db, "두부조림", ["두부", "간장", "대파"], tags=["조림"])  # 대파 더 필요
    add_recipe(db, "두부부침", ["두부", "소금"], tags=["전·튀김"])  # 더 살 것 없음
    add_recipe(db, "두부김치", ["두부", "김치", "돼지고기"])  # 2개 더 필요
    add_recipe(db, "감자국", ["감자", "소금"])  # 냉장고 재료 없음
    headers = signup_headers(api)
    add_item(api, headers, "두부", 10)  # 임박 아님
    add_item(api, headers, "상한우유", -1)  # 기한 지남 → 재료로 안 씀

    assert post_suggest(api, headers)["suggestions"] == []  # urgent: 임박 재료 없음
    fridge = post_suggest(api, headers, "?mode=fridge")
    assert [c["name"] for c in fridge["suggestions"]] == ["두부부침", "두부조림", "두부김치"]
    assert fridge["algorithm_version"] == "recipe_fridge_v1"

    shop = post_suggest(api, headers, "?mode=shop")
    assert [c["name"] for c in shop["suggestions"]] == ["두부조림", "두부김치"]  # 더 살 재료가 있는 것만, 적은 순
    assert shop["algorithm_version"] == "recipe_shop_v1_count"
    row = db.get(RecipeRecommendation, uuid.UUID(shop["suggestions"][0]["recommendation_id"]))
    assert row is not None
    assert row.feature_snapshot["context"]["mode"] == "shop"
    assert row.feature_snapshot["algorithm"]["version"] == "recipe_shop_v1_count"


def test_shop_price_sort(api: TestClient, db: Session) -> None:
    from app.models import IngredientPrice

    for key, low, high in (("파", 3000, 3000), ("소고기", 9000, 12000), ("양파", 1000, 1500)):
        db.merge(IngredientPrice(key=key, unit="1개", price_low=low, price_high=high, products=[key],
                                 observations=1, survey_month="2026-08", source="test"))
    db.flush()
    add_recipe(db, "두부대파", ["두부", "대파"])
    add_recipe(db, "두부소고기", ["두부", "소고기"])
    add_recipe(db, "두부양파볶음", ["두부", "양파", "대파"])  # 4,000원, 2개
    headers = signup_headers(api)
    add_item(api, headers, "두부", 10)
    by_count = [c["name"] for c in post_suggest(api, headers, "?mode=shop&sort=count")["suggestions"]]
    by_price = [c["name"] for c in post_suggest(api, headers, "?mode=shop&sort=price")["suggestions"]]
    assert by_count[:2] == ["두부대파", "두부소고기"] and by_count[2] == "두부양파볶음"
    assert by_price == ["두부대파", "두부양파볶음", "두부소고기"]  # 3,000 → 4,000 → 9,000


def test_shop_price_sort_fewer_unknown_prices_first(api: TestClient, db: Session) -> None:
    from app.models import IngredientPrice

    for key, low in (("파", 3000), ("양파", 100)):
        db.merge(IngredientPrice(key=key, unit="1개", price_low=low, price_high=low, products=[key],
                                 observations=1, survey_month="2026-08", source="test"))
    db.flush()
    add_recipe(db, "두부대파", ["두부", "대파"])  # 3,000원, 모르는 재료 0
    add_recipe(db, "두부전복양파", ["두부", "양파", "전복", "연근"])  # 아는 값 100원뿐, 모르는 재료 2
    add_recipe(db, "두부양파연근", ["두부", "양파", "연근"])  # 100원, 모르는 재료 1
    headers = signup_headers(api)
    add_item(api, headers, "두부", 10)
    by_price = [c["name"] for c in post_suggest(api, headers, "?mode=shop&sort=price")["suggestions"]]
    # 아는 값 합계가 작아도 가격 모르는 재료가 많으면 뒤로
    assert by_price == ["두부대파", "두부양파연근", "두부전복양파"]


def test_sort_easy_any_mode(api: TestClient, db: Session) -> None:
    add_recipe(db, "두부조림(재료많음)", ["두부", "간장", "대파", "양파", "당근", "감자", "고추", "설탕", "참기름", "깨"])
    add_recipe(db, "두부구이(쉬움)", ["두부", "소금"])
    headers = signup_headers(api)
    add_item(api, headers, "두부", 1)

    body = post_suggest(api, headers, "?mode=fridge&sort=easy")
    assert [c["name"] for c in body["suggestions"]] == ["두부구이(쉬움)", "두부조림(재료많음)"]
    assert body["algorithm_version"] == "recipe_fridge_v1_easy"
    row = db.get(RecipeRecommendation, uuid.UUID(body["suggestions"][0]["recommendation_id"]))
    assert row is not None
    assert row.feature_snapshot["context"]["sort"] == "easy"
    assert row.feature_snapshot["context"]["mode"] == "fridge"
    assert row.feature_snapshot["recipe"]["easy"] is True
    assert row.feature_snapshot["snapshot_version"] == "2"


def test_mode_validation_and_styles(api: TestClient, db: Session) -> None:
    add_recipe(db, "두부조림", ["두부", "간장", "대파"], tags=["조림"])
    headers = signup_headers(api)
    add_item(api, headers, "두부", 10)
    assert api.post("/recipes/suggest?mode=all", headers=headers).status_code == 422
    assert api.post("/recipes/suggest?mode=shop&sort=cheap", headers=headers).status_code == 422
    counts = {c["style"]: c["count"] for c in api.get("/recipes/styles?mode=fridge", headers=headers).json()}
    assert counts["조림"] == 1
    urgent = {c["style"]: c["count"] for c in api.get("/recipes/styles", headers=headers).json()}
    assert urgent["조림"] == 0
