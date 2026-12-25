"""예시 냉장고, 남은 재료 이어 쓰기, 실사용 요약."""

from __future__ import annotations

import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import IngredientPrice, InventoryItem, User
from app.services.demo import DEMO_ITEMS
from app.services.usage_summary import summarize, to_markdown
from tests.conftest import signup_headers
from tests.test_recipe_logging import post_suggest
from tests.test_recipes_api import add_item, add_recipe, item_ids


def test_demo_fills_empty_account_once(api: TestClient, db: Session) -> None:
    headers = signup_headers(api)
    response = api.post("/inventory/demo", headers=headers)
    assert response.status_code == 201, response.text
    names = [item["custom_name"] for item in response.json()]
    assert names == [name for name, _, _ in DEMO_ITEMS]
    assert len(api.get("/inventory", headers=headers).json()) == len(DEMO_ITEMS)
    # 임박(먼저 먹을 것)·기한 없는 것이 함께 들어간다
    by_name = {item["custom_name"]: item for item in response.json()}
    assert by_name["감자"]["expiry_date"] is None and by_name["두부"]["expiry_date"] is not None
    user_id = db.scalar(sa.select(InventoryItem.user_id).limit(1))
    assert db.get(User, user_id).demo_seeded_at is not None
    assert api.post("/inventory/demo", headers=headers).status_code == 409


def test_demo_refused_when_account_has_items(api: TestClient) -> None:
    headers = signup_headers(api)
    add_item(api, headers, "두부", 3)
    response = api.post("/inventory/demo", headers=headers)
    assert response.status_code == 409
    assert len(api.get("/inventory", headers=headers).json()) == 1
    # 지운 뒤에도 '넣은 적 있는' 계정이라 안 된다 (실사용 기록 보호)
    api.delete(f"/inventory/{item_ids(api, headers)['두부']}", headers=headers)
    assert api.post("/inventory/demo", headers=headers).status_code == 409


def test_demo_requires_auth(api: TestClient) -> None:
    assert api.post("/inventory/demo").status_code == 401


def test_leftover_recipes_for_bundle_ingredient(api: TestClient, db: Session) -> None:
    db.add(IngredientPrice(key="양파", unit="1망(1.5kg)", price_low=3500, price_high=3500, products=["a"],
                           observations=5, survey_month="2026-08", source="test"))
    add_recipe(db, "두부양파국", [("두부", "100g"), ("양파", "20g")])
    add_recipe(db, "두부양파조림", [("두부", "100g"), ("양파", "50g")])
    add_recipe(db, "두부양파전", [("두부", "100g"), ("양파", "30g"), ("후추", "약간")])  # 후추는 빼도 되는 양념
    add_recipe(db, "두부양파당근볶음", [("두부", "100g"), ("양파", "30g"), ("당근", "30g")])  # 당근도 필요 → 제외
    add_recipe(db, "두부양파듬뿍찜", [("두부", "100g"), ("양파", "1.2kg")])  # 거의 다 써서 남지 않음
    headers = signup_headers(api)
    add_item(api, headers, "두부", 10)
    cards = {c["name"]: c for c in post_suggest(api, headers, "?mode=shop&limit=20")["suggestions"]}

    onion = next(m for m in cards["두부양파국"]["missing"] if m["name"] == "양파")
    # 자기 자신은 빼고, 양파 하나만 더 있으면 되는 요리만 (이름순, 이름은 3개까지)
    assert onion["leftover_count"] == 3
    assert onion["leftover_names"] == ["두부양파듬뿍찜", "두부양파전", "두부양파조림"]
    big = next(m for m in cards["두부양파듬뿍찜"]["missing"] if m["name"] == "양파")
    assert (big["leftover_count"], big["leftover_names"]) == (0, [])  # 1.2kg/1.5kg 를 써서 남는 재료가 아님
    carrot = next(m for m in cards["두부양파당근볶음"]["missing"] if m["name"] == "당근")
    assert carrot["leftover_count"] == 0  # 당근 하나만 더 있으면 되는 요리가 없음


def test_usage_summary_excludes_demo_and_undone(api: TestClient, db: Session) -> None:
    before = summarize(db)
    demo = signup_headers(api)
    assert api.post("/inventory/demo", headers=demo).status_code == 201
    real = signup_headers(api)
    add_item(api, real, "두부", 3)
    add_item(api, real, "우유", None)
    ids = item_ids(api, real)
    done = api.post(f"/inventory/{ids['두부']}/actions", json={"action_type": "CONSUMED"}, headers=real)
    assert done.status_code == 201, done.text
    thrown = api.post(f"/inventory/{ids['우유']}/actions", json={"action_type": "DISCARDED"}, headers=real)
    assert thrown.status_code == 201, thrown.text
    undo = api.post(f"/inventory/{ids['우유']}/actions/{thrown.json()['action_id']}/undo", headers=real)
    assert undo.status_code == 200, undo.text

    after = summarize(db)
    assert after.accounts_demo - before.accounts_demo == 1
    assert after.accounts_active - before.accounts_active == 1  # 예시 계정은 실사용 계정에 안 들어감
    assert after.items - before.items == 2
    assert after.items_with_expiry - before.items_with_expiry == 1
    assert (after.eaten - before.eaten, after.discarded - before.discarded, after.undone - before.undone) == (1, 0, 1)
    text = to_markdown(after, "처음 ~ 지금")
    assert "| 실사용 계정 (음식을 넣은 적 있음) |" in text and "두부" not in text
