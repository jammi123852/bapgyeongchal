"""냉장고 성적표 (GET /stats/month).

확인: 행동별 개수·다 먹은 비율 / 일부 먹음은 비율에서 제외 / 추천·요리 경유 수 /
버린 음식 추정 금액(가격표 있는 것만) / 월 경계는 사용자 현지(서울) 기준 / 다른 사용자 기록 제외.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.enums import InventoryStatus, RecipeSource, UserActionType
from app.models import IngredientPrice, Recipe, User, UserAction
from app.services.stats import current_month
from tests.conftest import make_item, signup_headers


def item_id(api: TestClient, headers: dict[str, str], name: str) -> str:
    response = api.post("/inventory", json={"custom_name": name}, headers=headers)
    assert response.status_code == 201
    return response.json()["id"]


def act(api: TestClient, headers: dict[str, str], item: str, action: str, **extra: object) -> None:
    response = api.post(f"/inventory/{item}/actions", json={"action_type": action, **extra}, headers=headers)
    assert response.status_code == 201, response.text


def stats(api: TestClient, headers: dict[str, str], month: str | None = None) -> dict:
    response = api.get("/stats/month", params={"month": month} if month else {}, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_empty_month_has_no_rate(api: TestClient) -> None:
    body = stats(api, signup_headers(api))
    assert body["current"]["eat_rate"] is None
    assert body["current"]["waste_value_low"] is None


def test_counts_rate_and_waste_value(api: TestClient, db: Session) -> None:
    db.add(IngredientPrice(key="두부", unit="1모", price_low=1480, price_high=5480, products=["a"],
                           observations=1, survey_month="2026-08", source="test"))
    recipe = Recipe(source=RecipeSource.FOODSAFETY, external_id=uuid.uuid4().hex, name="계란찜",
                    ingredients=[], fetched_at=datetime.now(UTC))
    db.add(recipe)
    db.flush()
    headers = signup_headers(api)
    milk, egg, tofu1, tofu2, side = (item_id(api, headers, n) for n in ("우유", "계란", "두부", "두부", "엄마 반찬"))
    act(api, headers, milk, "PARTIALLY_CONSUMED", remaining_ratio="0.50")
    act(api, headers, milk, "CONSUMED")
    assert api.post(f"/recipes/{recipe.id}/cooked", json={"item_ids": [egg]}, headers=headers).status_code == 201
    act(api, headers, tofu1, "DISCARDED")
    act(api, headers, tofu2, "MARKED_EXPIRED")
    act(api, headers, side, "DISCARDED")

    cur = stats(api, headers)["current"]
    assert cur["month"] == datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y-%m")
    assert (cur["eaten"], cur["discarded"], cur["expired"], cur["partial"]) == (2, 2, 1, 1)
    assert cur["eat_rate"] == 0.4  # 2 / (2 + 2 + 1), 일부 먹음 제외
    assert cur["via_recipe"] == 1 and cur["via_eat_first"] == 0
    assert (cur["waste_value_low"], cur["waste_value_high"]) == (2960, 10960)  # 두부 2모
    assert cur["waste_unpriced"] == 1  # 엄마 반찬
    assert cur["wasted_top"][0] == {"name": "두부", "count": 2}


def test_month_boundary_uses_local_time_and_other_users_excluded(api: TestClient, db: Session) -> None:
    headers = signup_headers(api)
    user = db.query(User).order_by(User.created_at.desc()).first()
    assert user is not None
    item = make_item(db, user, custom_name="우유", status=InventoryStatus.CONSUMED)
    # 서울 2026-09-01 00:30 = UTC 2026-08-31 15:30 → 9월로 집계돼야 한다
    db.add(UserAction(user_id=user.id, inventory_item_id=item.id, action_type=UserActionType.CONSUMED,
                      created_at=datetime(2026, 8, 31, 15, 30, tzinfo=UTC)))
    db.flush()
    body = stats(api, headers, "2026-09")
    assert body["current"]["eaten"] == 1 and body["previous"]["month"] == "2026-08"
    assert body["previous"]["eaten"] == 0
    other = signup_headers(api)
    assert stats(api, other, "2026-09")["current"]["eaten"] == 0


def test_undone_action_excluded_from_month_stats(api: TestClient) -> None:
    """되돌린 기록은 성적표 집계에 들어가지 않는다 (2026-10-02 원탭 되돌리기)."""
    headers = signup_headers(api)
    kept = item_id(api, headers, "두부")
    undone = item_id(api, headers, "계란")
    act(api, headers, kept, "DISCARDED")
    response = api.post(f"/inventory/{undone}/actions", json={"action_type": "DISCARDED"}, headers=headers)
    assert response.status_code == 201
    action_id = response.json()["action_id"]
    undo = api.post(f"/inventory/{undone}/actions/{action_id}/undo", headers=headers)
    assert undo.status_code == 200, undo.text

    cur = stats(api, headers)["current"]
    assert cur["discarded"] == 1  # 되돌린 '계란' 은 안 세인다
    assert cur["wasted_top"] == [{"name": "두부", "count": 1}]


def test_month_validation(api: TestClient) -> None:
    headers = signup_headers(api)
    assert api.get("/stats/month", params={"month": "2026-13"}, headers=headers).status_code == 422
    assert api.get("/stats/month").status_code == 401


def test_current_month_helper() -> None:
    user = User(email="x@test.local", timezone="Asia/Seoul")
    assert current_month(user, datetime(2026, 9, 30, 15, 30, tzinfo=UTC)) == "2026-10"  # 서울은 이미 10월
