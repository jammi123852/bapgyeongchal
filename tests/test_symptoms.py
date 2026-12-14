"""식후 불편감 기록 + 3일 안에 먹은 음식 정리 (migration 0012, 민감정보 별도 동의).

확인: 동의 없으면 403 / 동의 철회 시 기록 실제 삭제 / 3일(72시간) 창 밖 음식 제외 /
버림·기한지남 처리는 먹은 것으로 안 셈 / 기한 지난 뒤 먹음·개봉 후 오래 → 높음 /
유제품 등 종류 → 보통 / 같은 음식 먹은 뒤 불편감 2번 이상 → 높음 / 남의 기록 404 / 진단 아님 문구.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import SymptomLog, UserAction
from app.services.symptom_check import categories_of
from tests.conftest import signup_headers


def today() -> date:
    return datetime.now(ZoneInfo("Asia/Seoul")).date()


def consented(api: TestClient) -> dict[str, str]:
    headers = signup_headers(api)
    assert api.post("/symptoms/consent", headers=headers).status_code == 200
    return headers


def eat(api: TestClient, db: Session, headers: dict[str, str], name: str, hours_ago: float,
        expiry_offset: int | None = None, opened_days_ago: int | None = None, action: str = "CONSUMED") -> str:
    """음식을 등록하고 hours_ago 시간 전에 먹은 것으로 기록한다. expiry_offset = 먹은 날 기준 기한까지 일수."""
    eaten_at = datetime.now(UTC) - timedelta(hours=hours_ago)
    eaten_day = eaten_at.astimezone(ZoneInfo("Asia/Seoul")).date()
    body: dict[str, object] = {"custom_name": name}
    if expiry_offset is not None:
        body["expiry_date"] = (eaten_day + timedelta(days=expiry_offset)).isoformat()
    if opened_days_ago is not None:
        body["opened_date"] = (eaten_day - timedelta(days=opened_days_ago)).isoformat()
    created = api.post("/inventory", json=body, headers=headers)
    assert created.status_code == 201, created.text
    item_id = created.json()["id"]
    acted = api.post(f"/inventory/{item_id}/actions", json={"action_type": action}, headers=headers)
    assert acted.status_code in (200, 201), acted.text
    db.execute(sa.update(UserAction).where(UserAction.inventory_item_id == uuid.UUID(item_id))
               .values(created_at=eaten_at))
    db.flush()
    return item_id


def report(api: TestClient, headers: dict[str, str], hours_ago: int = 0, severity: int = 2) -> dict:
    response = api.post("/symptoms", json={"symptoms": ["STOMACH_PAIN", "DIARRHEA"], "severity": severity,
                                           "hours_ago": hours_ago}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def by_name(result: dict) -> dict[str, dict]:
    return {s["name"]: s for s in result["suspects"]}


def test_consent_required_and_withdraw_deletes(api: TestClient, db: Session) -> None:
    headers = signup_headers(api)
    body = {"symptoms": ["NAUSEA"], "severity": 1}
    assert api.post("/symptoms", json=body, headers=headers).status_code == 403
    assert api.get("/symptoms/consent", headers=headers).json()["enabled"] is False
    assert api.post("/symptoms/consent", headers=headers).json()["enabled"] is True
    created = api.post("/symptoms", json=body, headers=headers)
    assert created.status_code == 201
    log_id = uuid.UUID(created.json()["symptom"]["id"])
    assert len(api.get("/symptoms", headers=headers).json()) == 1

    assert api.delete("/symptoms/consent", headers=headers).status_code == 204
    assert db.get(SymptomLog, log_id) is None  # 실제 삭제
    assert api.get("/symptoms", headers=headers).status_code == 403


def test_requires_auth(api: TestClient) -> None:
    assert api.post("/symptoms", json={"symptoms": ["NAUSEA"], "severity": 1}).status_code == 401
    assert api.get("/symptoms/consent").status_code == 401


def test_validation(api: TestClient) -> None:
    headers = consented(api)
    assert api.post("/symptoms", json={"symptoms": [], "severity": 1}, headers=headers).status_code == 422
    assert api.post("/symptoms", json={"symptoms": ["HEADACHE"], "severity": 1}, headers=headers).status_code == 422
    assert api.post("/symptoms", json={"symptoms": ["NAUSEA"], "severity": 4}, headers=headers).status_code == 422
    assert api.post("/symptoms", json={"symptoms": ["NAUSEA"], "severity": 1, "hours_ago": 73},
                    headers=headers).status_code == 422


def test_window_and_eaten_only(api: TestClient, db: Session) -> None:
    headers = consented(api)
    eat(api, db, headers, "두부", 10)
    eat(api, db, headers, "감자", 80)  # 3일 넘음
    eat(api, db, headers, "상추", 5, action="DISCARDED")  # 버린 것은 먹은 게 아님
    result = report(api, headers)
    assert list(by_name(result)) == ["두부"]
    assert by_name(result)["두부"]["level"] == "낮음"
    assert by_name(result)["두부"]["hours_before"] == 10
    assert "진단이 아니에요" in result["notice"]
    assert "119" in result["seek_care"]


def test_expired_and_opened_long_are_high(api: TestClient, db: Session) -> None:
    headers = consented(api)
    eat(api, db, headers, "두부", 20, expiry_offset=-2)  # 기한 2일 지난 뒤 먹음
    eat(api, db, headers, "케첩", 20, expiry_offset=100, opened_days_ago=5)  # 개봉 5일 뒤
    eat(api, db, headers, "상추", 20, expiry_offset=0)  # 마지막 날
    eat(api, db, headers, "감자", 20, expiry_offset=5)
    result = by_name(report(api, headers))
    assert result["두부"]["level"] == "높음"
    assert result["두부"]["reasons"][0] == {"code": "expired_when_eaten", "text": "기한이 2일 지난 뒤에 먹었어요"}
    assert result["케첩"]["level"] == "높음"
    assert result["케첩"]["reasons"][0]["code"] == "opened_long"
    assert result["상추"]["level"] == "보통"
    assert result["감자"]["level"] == "낮음" and result["감자"]["reasons"] == []


def test_category_is_medium_and_order(api: TestClient, db: Session) -> None:
    headers = consented(api)
    eat(api, db, headers, "감자", 3)
    eat(api, db, headers, "딸기우유", 30, expiry_offset=3)
    eat(api, db, headers, "두부", 40, expiry_offset=-1)
    names = [s["name"] for s in report(api, headers)["suspects"]]
    assert names == ["두부", "딸기우유", "감자"]  # 높음 → 보통 → 낮음


def test_repeat_food_from_own_history(api: TestClient, db: Session) -> None:
    headers = consented(api)
    # 과거: 굴을 두 번 먹었고 두 번 다 하루 뒤 불편감 / 감자는 먹었지만 불편감 없음
    for days in (20, 10):
        eat(api, db, headers, "굴", days * 24)
        log_id = report(api, headers, hours_ago=0)["symptom"]["id"]  # 시각을 아래에서 조정
        last = db.get(SymptomLog, uuid.UUID(log_id))
        assert last is not None
        last.occurred_at = datetime.now(UTC) - timedelta(hours=days * 24 - 24)
        db.flush()
    eat(api, db, headers, "감자", 15 * 24)
    eat(api, db, headers, "굴", 6)
    eat(api, db, headers, "감자", 6)
    result = by_name(report(api, headers))
    codes = [r["code"] for r in result["굴"]["reasons"]]
    assert "repeat_food" in codes
    assert result["굴"]["level"] == "높음"
    assert any(r["text"] == "이 음식을 2번 먹었고, 그중 2번은 3일 안에 불편감 기록이 있었어요" for r in result["굴"]["reasons"])
    assert result["감자"]["level"] == "낮음"


def test_owner_only(api: TestClient) -> None:
    headers = consented(api)
    log_id = report(api, headers)["symptom"]["id"]
    other = consented(api)
    assert api.get(f"/symptoms/{log_id}/check", headers=other).status_code == 404
    assert api.delete(f"/symptoms/{log_id}", headers=other).status_code == 404
    assert api.get(f"/symptoms/{log_id}/check", headers=headers).status_code == 200
    assert api.delete(f"/symptoms/{log_id}", headers=headers).status_code == 204


def test_categories_of() -> None:
    assert categories_of("딸기 우유") == ["유제품"]
    assert categories_of("땅콩버터") == []
    assert categories_of("콩나물") == []
    assert categories_of("연어 초밥") == ["해산물·날것"]
    assert categories_of("계란말이") == ["계란"]
    assert categories_of("어제 남은 김밥") == ["조리해 둔 음식"]


def test_vague_name_uses_kind_and_main_ingredients(api: TestClient, db: Session) -> None:
    """'엄마 반찬'처럼 애매한 이름은 사용자가 고른 종류·주재료로 판단한다."""
    headers = consented(api)
    created = api.post("/inventory", json={"custom_name": "엄마 반찬", "food_kind": "BRAISED",
                                           "main_ingredients": [" 메추리알 ", "메추리알", ""]}, headers=headers)
    assert created.status_code == 201, created.text
    assert created.json()["main_ingredients"] == ["메추리알"]  # 공백·중복·빈 값 정리
    assert created.json()["food_kind"] == "BRAISED"
    item_id = created.json()["id"]
    assert api.post(f"/inventory/{item_id}/actions", json={"action_type": "CONSUMED"}, headers=headers).status_code in (200, 201)
    result = by_name(report(api, headers))
    codes = [r["code"] for r in result["엄마 반찬"]["reasons"]]
    assert "category:계란" in codes and "category:조리해 둔 음식" in codes
    assert api.post("/inventory", json={"custom_name": "x", "food_kind": "SNACK"}, headers=headers).status_code == 422
    assert api.patch(f"/inventory/{item_id}", json={"main_ingredients": ["가" * 21]}, headers=headers).status_code == 422
