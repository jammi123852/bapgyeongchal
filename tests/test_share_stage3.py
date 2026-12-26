"""이웃 나눔 3단계: 포장지 사진 자동 입력 · 무게·탄소 절감 · 알레르기 표시·경고 · 게시물 위치 · 후기 배지 끄기 · 나눔 기록 지우기."""

from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import User
from tests.test_recipes_api import local_today
from tests.test_share import FAR, NEAR, device, names, post, setup
from tests.test_share_stage2 import complete_with_chat

LABEL_LINES = ["제품명: 국산콩 두부", "내용량 300g", "소비기한 {d}까지", "알레르기 유발물질: 대두 함유"]


def fake_ocr(monkeypatch: pytest.MonkeyPatch, lines: list[str]) -> None:
    async def _fake(image, path, unavailable):  # noqa: ANN001, ANN202
        assert path == "/name"
        return {"candidates": [], "lines": lines}

    import app.api.routes.ocr as ocr_routes

    monkeypatch.setattr(ocr_routes, "_forward", _fake)


def test_label_photo_fills_fields(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    headers = setup(api, "라벨")
    soon = (local_today() + timedelta(days=5)).strftime("%Y.%m.%d")
    fake_ocr(monkeypatch, [line.format(d=soon) for line in LABEL_LINES])
    body = api.post("/share/label", files={"image": ("a.jpg", b"x", "image/jpeg")}, headers=headers).json()
    assert body == {"item_name": "국산콩 두부", "expiry_date": (local_today() + timedelta(days=5)).isoformat(),
                    "weight_text": "300g", "weight_grams": 300, "allergens": ["SOY"], "allergen_labels": ["대두"],
                    "allergen_label_found": True}
    # 이미 지난 날짜는 채우지 않는다
    past = (local_today() - timedelta(days=2)).strftime("%Y.%m.%d")
    fake_ocr(monkeypatch, [line.format(d=past) for line in LABEL_LINES])
    assert api.post("/share/label", files={"image": ("a.jpg", b"x", "image/jpeg")}, headers=headers).json()["expiry_date"] is None


def test_weight_allergens_and_viewer_warning(api: TestClient, db: Session) -> None:
    owner, viewer = setup(api, "주인"), setup(api, "알레르기")
    assert api.post("/share/posts", json={"item_name": "x", "expiry_date": local_today().isoformat(),
                                          "allergens": ["NOT_A_CODE"]}, headers=owner).status_code == 422
    created = post(api, owner, "국산콩 두부", weight_grams=300, allergens=["SOY", "MILK", "SOY"])
    assert created["weight_grams"] == 300 and created["allergens"] == ["우유", "대두"] and created["allergen_warning"] == []
    # 보는 사람이 대두·밀 알레르기를 골랐다 → 표시(대두) + 이름 단어로 경고, 고르지 않은 우유는 경고 안 함
    me = db.get(User, api.get("/share/me", headers=viewer).json()["user_id"])
    me.allergens = ["SOY", "WHEAT"]
    db.flush()
    seen = api.get(f"/share/posts/{created['id']}", headers=viewer).json()
    assert seen["allergen_warning"] == ["대두"]
    bread = post(api, owner, "식빵 반 봉지")  # 표시는 없지만 이름 단어로 밀
    assert api.get(f"/share/posts/{bread['id']}", headers=viewer).json()["allergen_warning"] == ["밀"]


def test_post_location_now_overrides_home(api: TestClient) -> None:
    owner = setup(api, "주인", where=FAR)  # 집은 4.4km 밖
    viewer = setup(api, "이웃", radius=3)
    post(api, owner, "집에서", days=2)
    post(api, owner, "역에서", days=2, latitude=NEAR[0] + 0.0004, longitude=NEAR[1])  # 지금 위치로 (반올림 저장)
    assert names(api, viewer) == ["역에서"]
    assert api.get("/share/posts", headers=viewer).json()[0]["distance_km"] == 1.1


def test_carbon_and_chat_partners(api: TestClient) -> None:
    owner, taker = setup(api, "주인"), setup(api, "받은이")
    created = post(api, owner, "쌀", weight_grams=1200)
    room = api.post(f"/share/posts/{created['id']}/chat", headers=taker).json()
    api.post(f"/share/chats/{room['id']}/messages", json={"body": "주세요"}, headers=taker)
    api.patch(f"/share/posts/{created['id']}", json={"status": "COMPLETED", "completed_room_id": room["id"]}, headers=owner)
    post(api, owner, "무게없음")
    profile = api.get(f"/share/users/{created['owner_id']}/profile", headers=owner).json()
    assert profile["shared_kg"] == 1.2 and profile["carbon_saved_kg"] == 3.0  # 1.2kg × 2.5
    assert profile["chat_partner_count"] == 1


def test_review_badge_can_be_turned_off(api: TestClient) -> None:
    owner, taker = setup(api, "주인"), setup(api, "받은이")
    post_id = complete_with_chat(api, owner, taker)
    api.post("/share/reviews", json={"post_id": post_id, "rating": 1, "praises": []}, headers=taker)
    assert api.get("/share/badges", headers=owner).json()["new_reviews"] == 1
    profile = api.get("/share/me", headers=owner).json()
    off = api.put("/share/me", json={"nickname": profile["nickname"], "neighborhood_name": profile["neighborhood_name"],
                                     "notify_reviews": False}, headers=owner).json()
    assert off["notify_reviews"] is False
    assert api.get("/share/badges", headers=owner).json()["new_reviews"] == 0


def test_delete_share_data(api: TestClient, db: Session) -> None:
    owner, taker, other = setup(api, "지울이"), setup(api, "받은이"), setup(api, "남남")
    owner_id = api.get("/share/me", headers=owner).json()["user_id"]
    gone = complete_with_chat(api, owner, taker, name="내것")  # 내 게시물·방·메시지
    api.post("/share/reviews", json={"post_id": gone, "rating": 2, "praises": []}, headers=owner)
    received = complete_with_chat(api, other, owner, name="받은것")  # 남의 게시물에서 내가 받음
    api.post("/share/reviews", json={"post_id": received, "rating": 1, "praises": []}, headers=owner)  # 내가 쓴 후기
    theirs = post(api, other, "남의것")
    api.put(f"/share/posts/{theirs['id']}/like", headers=owner)
    room = api.post(f"/share/posts/{theirs['id']}/chat", headers=owner).json()
    api.post(f"/share/chats/{room['id']}/messages", json={"body": "안녕"}, headers=owner)

    assert api.delete("/share/me", headers=owner).status_code == 204
    assert api.get("/share/me", headers=owner).json()["ready"] is False
    assert api.get(f"/share/posts/{gone}", headers=taker).status_code == 404
    assert api.get("/share/chats", headers=other).json() == []  # 내가 연 방도 사라짐
    other_id = api.get("/share/me", headers=other).json()["user_id"]
    assert api.get(f"/share/users/{other_id}/profile", headers=other).json()["review_count"] == 0  # 남에게 쓴 후기도 삭제
    assert api.get(f"/share/posts/{theirs['id']}", headers=other).json()["like_count"] == 0
    assert api.get("/share/reviews/received?user_id=" + api.get("/share/me", headers=taker).json()["user_id"],
                   headers=taker).json() == []  # 내가 쓴 후기도 지워짐
    assert api.get(f"/share/users/{owner_id}/profile", headers=other).json()["review_count"] == 0
    assert api.get("/inventory", headers=owner).status_code == 200  # 냉장고 기록은 그대로


def test_label_requires_auth(api: TestClient) -> None:
    assert api.post("/share/label", files={"image": ("a.jpg", b"x", "image/jpeg")}).status_code == 401
    assert device(api)  # 기기 계정은 그대로 동작
