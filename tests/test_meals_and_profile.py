"""밥경찰 기능: 먹은 것 기록(외식 포함) · 원인 후보 TOP3 · 증상↔특징 · 알레르기 · 위험 프로필 · 먹기 전 경고 · 회복 안내."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import MealLog, SymptomLog
from app.services.food_knowledge import care_plan
from tests.conftest import signup_headers


def consented(api: TestClient) -> dict[str, str]:
    headers = signup_headers(api)
    assert api.post("/symptoms/consent", headers=headers).status_code == 200
    return headers


def meal(api: TestClient, headers: dict[str, str], name: str, hours_ago: int = 5, **body: object) -> dict:
    response = api.post("/meals", json={"name": name, "hours_ago": hours_ago, **body}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def report(api: TestClient, headers: dict[str, str], symptoms: list[str], severity: int = 2) -> dict:
    response = api.post("/symptoms", json={"symptoms": symptoms, "severity": severity}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def test_meal_crud_and_validation(api: TestClient, db: Session) -> None:
    headers = signup_headers(api)
    created = meal(api, headers, " 크림파스타 ", dining_type="DINING_OUT", features=["OILY", "OILY"],
                   main_ingredients=["크림", "", "크림"])
    m = created["meal"]
    assert m["name"] == "크림파스타" and m["features"] == ["OILY"] and m["main_ingredients"] == ["크림"]
    assert [x["name"] for x in api.get("/meals", headers=headers).json()] == ["크림파스타"]
    assert api.post("/meals", json={"name": "x", "features": ["BAD"]}, headers=headers).status_code == 422
    assert api.post("/meals", json={"name": "x", "hours_ago": 73}, headers=headers).status_code == 422
    other = signup_headers(api)
    assert api.delete(f"/meals/{m['id']}", headers=other).status_code == 404
    assert api.delete(f"/meals/{m['id']}", headers=headers).status_code == 204
    assert db.get(MealLog, uuid.UUID(m["id"])) is None


def test_meals_in_suspects_with_top3_features_and_advice(api: TestClient) -> None:
    headers = consented(api)
    meal(api, headers, "닭갈비", 8, dining_type="DINING_OUT", features=["UNDERCOOKED"])
    meal(api, headers, "매운 떡볶이", 3, dining_type="DINING_OUT")
    meal(api, headers, "흰죽", 2)
    meal(api, headers, "초밥", 20, dining_type="DINING_OUT")
    result = report(api, headers, ["HEARTBURN", "STOMACH_PAIN"])
    by = {s["name"]: s for s in result["suspects"]}
    assert by["닭갈비"]["rank"] == 1 and by["닭갈비"]["level"] == "높음"  # 덜 익음 체크
    assert by["닭갈비"]["source"] == "meal"
    assert "가게의 보관·조리 과정" in by["닭갈비"]["advice"]
    assert any("살모넬라" in n for n in by["닭갈비"]["notes"])
    codes = {r["code"] for r in by["매운 떡볶이"]["reasons"]}
    assert {"irritant:SPICY", "symptom_match"} <= codes  # 속쓰림·복통 ↔ 매운 음식
    assert by["흰죽"]["level"] == "낮음" and by["흰죽"]["rank"] == 4
    assert result["care_day"] == 1 and any("수분" in c for c in result["care"])


def test_fridge_advice_when_same_item_left(api: TestClient, db: Session) -> None:
    headers = consented(api)
    first = api.post("/inventory", json={"custom_name": "두부"}, headers=headers).json()
    api.post("/inventory", json={"custom_name": "두부"}, headers=headers)  # 같은 재료가 하나 더 남아 있음
    api.post(f"/inventory/{first['id']}/actions", json={"action_type": "CONSUMED"}, headers=headers)
    result = report(api, headers, ["DIARRHEA"])
    [s] = result["suspects"]
    assert s["source"] == "fridge" and "냉장고에 같은 재료(두부)가 남아 있어요" in s["advice"]


def test_allergy_settings_and_warning(api: TestClient) -> None:
    headers = signup_headers(api)
    options = {o["code"] for o in api.get("/allergens/options").json()}
    assert {"EGG", "MILK", "SHRIMP", "PEANUT"} <= options
    assert api.put("/me/allergens", json={"allergens": ["SHRIMP", "SHRIMP"]}, headers=headers).json() == {"allergens": ["SHRIMP"]}
    assert api.put("/me/allergens", json={"allergens": ["CHOCOLATE"]}, headers=headers).status_code == 422
    warns = api.get("/foods/warnings", params={"name": "새우볶음밥"}, headers=headers).json()
    assert [w["code"] for w in warns] == ["allergy:SHRIMP"]
    assert api.get("/foods/warnings", params={"name": "두부"}, headers=headers).json() == []
    # 동의가 없으면 프로필·회복 경고는 없다 (알레르기만)
    created = meal(api, headers, "새우튀김")
    assert [w["code"] for w in created["warnings"]] == ["allergy:SHRIMP"]


def test_allergy_raises_suspect_level(api: TestClient) -> None:
    headers = consented(api)
    api.put("/me/allergens", json={"allergens": ["PEANUT"]}, headers=headers)
    meal(api, headers, "땅콩버터 토스트", 4)
    [s] = report(api, headers, ["RASH"])["suspects"]
    assert s["level"] == "높음" and any(r["code"] == "allergy:PEANUT" for r in s["reasons"])


def test_profile_repeats_and_pre_eat_and_recovery_warning(api: TestClient, db: Session) -> None:
    headers = consented(api)
    # 과거 두 번: 매운 음식 먹고 불편감 → 프로필에 '매운 음식' 반복
    for days in (20, 10):
        meal(api, headers, "불닭볶음면", 0)
        m = db.scalars(sa.select(MealLog).order_by(MealLog.created_at.desc())).first()
        log_id = report(api, headers, ["HEARTBURN"])["symptom"]["id"]
        when = datetime.now(UTC) - timedelta(days=days)
        assert m is not None
        db.execute(sa.update(MealLog).where(MealLog.name == "불닭볶음면", MealLog.eaten_at > when)
                   .values(eaten_at=when - timedelta(hours=3)))
        db.execute(sa.update(SymptomLog).where(SymptomLog.id == uuid.UUID(log_id)).values(occurred_at=when))
        db.flush()
    profile = {p["label"]: p for p in api.get("/symptoms/profile", headers=headers).json()}
    assert profile["매운 음식"]["count"] == 2 and profile["매운 음식"]["total"] == 2
    warns = [w["code"] for w in api.get("/foods/warnings", params={"name": "마라탕"}, headers=headers).json()]
    assert "profile:매운 음식" in warns and "recovery" not in warns  # 최근 3일 기록 없음
    report(api, headers, ["STOMACH_PAIN"])  # 지금 불편감 → 회복 중
    warns = [w["code"] for w in api.get("/foods/warnings", params={"name": "마라탕"}, headers=headers).json()]
    assert "recovery" in warns
    assert api.get("/foods/warnings", params={"name": "흰죽"}, headers=headers).json() == []


def test_new_symptoms_accepted(api: TestClient) -> None:
    headers = consented(api)
    result = report(api, headers, ["HEARTBURN", "FEVER"], severity=3)
    assert result["symptom"]["symptoms"] == ["HEARTBURN", "FEVER"]
    assert result["care"][0].startswith("증상이 심하면")


def test_care_plan_days() -> None:
    assert any("오늘 피하는" in s for s in care_plan(1, 1))
    assert any("탈수" in s for s in care_plan(2, 1))
    assert any("병원 진료" in s for s in care_plan(4, 1))
