"""이웃 나눔 (이웃냉장고 기능 병합): 프로필 / 게시물 / 거리·동네 조회 / 기한 / 채팅·약속 / 권한."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.services.share import haversine_km, shown_distance
from tests.test_recipes_api import add_item, item_ids, local_today

# 저장 단위(소수 셋째 자리)에 맞춘 좌표. 북쪽으로 약 1.1km·약 4.4km (위도 0.01도 ≈ 1.11km)
BASE = (37.566, 126.978)
NEAR = (37.576, 126.978)
FAR = (37.606, 126.978)


def device(api: TestClient) -> dict[str, str]:
    response = api.post("/auth/device", json={"device_key": secrets.token_urlsafe(32)})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def setup(api: TestClient, nickname: str, town: str = "명동", where: tuple[float, float] | None = BASE,
          radius: int = 3) -> dict[str, str]:
    headers = device(api)
    body: dict[str, object] = {"nickname": nickname, "neighborhood_name": town, "search_radius_km": radius}
    if where is not None:
        body["latitude"], body["longitude"] = where
    response = api.put("/share/me", json=body, headers=headers)
    assert response.status_code == 200, response.text
    return headers


def post(api: TestClient, headers: dict[str, str], name: str, days: int = 3, **extra: object) -> dict:
    body = {"item_name": name, "expiry_date": (local_today() + timedelta(days=days)).isoformat(), **extra}
    response = api.post("/share/posts", json=body, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def names(api: TestClient, headers: dict[str, str], query: str = "") -> list[str]:
    response = api.get(f"/share/posts{query}", headers=headers)
    assert response.status_code == 200, response.text
    return [p["item_name"] for p in response.json()]


def test_haversine_and_shown_distance() -> None:
    assert round(haversine_km(*BASE, *NEAR), 2) == 1.11
    assert shown_distance(0.02) == 0.1  # 같은 건물이어도 0km 로 보이지 않게
    assert shown_distance(1.149) == 1.1


def test_profile_required_and_rounded(api: TestClient) -> None:
    headers = device(api)
    me = api.get("/share/me", headers=headers).json()
    assert me.pop("user_id")
    assert me == {"nickname": None, "neighborhood_name": None, "has_location": False, "search_radius_km": 3,
                  "ready": False, "notify_reviews": True}
    assert api.post("/share/posts", json={"item_name": "두부", "expiry_date": local_today().isoformat()},
                    headers=headers).status_code == 409
    assert api.get("/share/posts", headers=headers).status_code == 409
    bad = api.put("/share/me", json={"nickname": "가", "neighborhood_name": "명동"}, headers=headers)
    assert bad.status_code == 422  # 닉네임 2자 이상
    bad = api.put("/share/me", json={"nickname": "가나", "neighborhood_name": "명동", "search_radius_km": 2},
                  headers=headers)
    assert bad.status_code == 422  # 반경은 1·3·5
    ok = api.put("/share/me", json={"nickname": "  두부  러버 ", "neighborhood_name": "명동",
                                    "latitude": 37.566535, "longitude": 126.977969}, headers=headers).json()
    assert ok["nickname"] == "두부 러버" and ok["has_location"] and ok["ready"]


def test_distance_radius_sort_and_privacy(api: TestClient) -> None:
    viewer = setup(api, "보는이", radius=3)
    near, far = setup(api, "가까운이", where=NEAR), setup(api, "먼이", where=FAR)
    post(api, near, "가까운두부", days=5)
    post(api, far, "먼우유", days=1)  # 4.4km — 반경 3km 밖
    post(api, viewer, "내계란")
    listed = api.get("/share/posts", headers=viewer).json()
    assert [p["item_name"] for p in listed] == ["가까운두부"]  # 내 게시물·반경 밖 제외
    item = listed[0]
    assert item["distance_km"] == 1.1 and item["nickname"] == "가까운이" and not item["is_mine"]
    assert "latitude" not in item and "longitude" not in item  # 좌표는 내보내지 않는다
    api.put("/share/me", json={"nickname": "보는이", "neighborhood_name": "명동", "latitude": BASE[0],
                               "longitude": BASE[1], "search_radius_km": 5}, headers=viewer)
    assert names(api, viewer) == ["가까운두부", "먼우유"]  # 가까운 순
    assert names(api, viewer, "?sort=expiry") == ["먼우유", "가까운두부"]  # 기한 임박 순


def test_same_neighborhood_without_location(api: TestClient) -> None:
    viewer = setup(api, "좌표없음", town="망원동", where=None)
    gps = setup(api, "좌표있음", town="망원동", where=FAR)
    other_town = setup(api, "다른동네", town="연남동", where=None)
    post(api, gps, "망원감자")
    post(api, other_town, "연남양파")
    listed = api.get("/share/posts", headers=viewer).json()
    assert [p["item_name"] for p in listed] == ["망원감자"]  # 좌표가 없으면 같은 동네 이름으로만
    assert listed[0]["distance_km"] is None


def test_expired_hidden_and_cannot_post(api: TestClient) -> None:
    owner, viewer = setup(api, "주인"), setup(api, "이웃")
    yesterday = (local_today() - timedelta(days=1)).isoformat()
    response = api.post("/share/posts", json={"item_name": "상한우유", "expiry_date": yesterday}, headers=owner)
    assert response.status_code == 422 and "지난" in response.json()["detail"]
    today_post = post(api, owner, "오늘까지두부", days=0)
    assert names(api, viewer) == ["오늘까지두부"]  # 오늘까지는 보인다
    assert today_post["days_left"] == 0 and today_post["status"] == "ACTIVE"


def test_post_from_fridge_item(api: TestClient) -> None:
    headers = setup(api, "냉장고")
    add_item(api, headers, "두부", 2)
    item_id = item_ids(api, headers)["두부"]
    created = api.post("/share/posts", json={"inventory_item_id": item_id, "trade_type": "TRADE",
                                             "place_name": "망원역 1번 출구"}, headers=headers)
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["item_name"] == "두부" and body["from_fridge"] and body["trade_type"] == "TRADE"
    assert body["expiry_date"] == (local_today() + timedelta(days=2)).isoformat()
    other = setup(api, "남의냉장고")
    assert api.post("/share/posts", json={"inventory_item_id": item_id}, headers=other).status_code == 404


def test_status_changes_owner_only(api: TestClient) -> None:
    owner, viewer = setup(api, "주인"), setup(api, "이웃")
    created = post(api, owner, "양파")
    url = f"/share/posts/{created['id']}"
    assert api.patch(url, json={"status": "RESERVED"}, headers=viewer).status_code == 403
    assert api.patch(url, json={"status": "RESERVED"}, headers=owner).json()["status"] == "RESERVED"
    assert names(api, viewer) == ["양파"]  # 예약 중도 목록에 보인다
    assert api.patch(url, json={"status": "COMPLETED"}, headers=owner).status_code == 200
    assert names(api, viewer) == []
    assert api.patch(url, json={"status": "ACTIVE"}, headers=owner).status_code == 409  # 끝난 건 다시 못 연다
    assert api.patch(url, json={"status": "DELETED"}, headers=owner).status_code == 200
    assert api.get(url, headers=viewer).status_code == 404
    assert [p["item_name"] for p in api.get("/share/posts/mine", headers=owner).json()] == []


def test_chat_flow_unread_and_appointment(api: TestClient) -> None:
    owner, asker, stranger = setup(api, "주인"), setup(api, "묻는이"), setup(api, "남남")
    created = post(api, owner, "계란")
    opened = api.post(f"/share/posts/{created['id']}/chat", headers=asker)
    assert opened.status_code == 201
    room = opened.json()
    again = api.post(f"/share/posts/{created['id']}/chat", headers=asker)
    assert again.status_code == 200 and again.json()["id"] == room["id"]  # 같은 방
    assert api.post(f"/share/posts/{created['id']}/chat", headers=owner).status_code == 409  # 내 게시물

    rid = room["id"]
    assert api.post(f"/share/chats/{rid}/messages", json={"body": "  안녕하세요  "}, headers=asker).status_code == 201
    assert api.post(f"/share/chats/{rid}/messages", json={"body": "   "}, headers=asker).status_code == 422
    assert api.get(f"/share/chats/{rid}/messages", headers=stranger).status_code == 404  # 남의 방

    owner_rooms = api.get("/share/chats", headers=owner).json()
    assert owner_rooms[0]["unread_count"] == 1 and owner_rooms[0]["other_nickname"] == "묻는이"
    assert owner_rooms[0]["last_message"]["body"] == "안녕하세요" and owner_rooms[0]["i_am_owner"]
    assert api.post(f"/share/chats/{rid}/read", headers=owner).status_code == 204
    assert api.get("/share/chats", headers=owner).json()[0]["unread_count"] == 0

    first = api.get(f"/share/chats/{rid}/messages", headers=owner).json()
    api.post(f"/share/chats/{rid}/messages", json={"body": "네 가능해요"}, headers=owner)
    newer = api.get(f"/share/chats/{rid}/messages?after_seq={first[-1]['seq']}", headers=asker).json()
    assert [m["body"] for m in newer] == ["네 가능해요"] and not newer[0]["is_mine"]  # 폴링: 새 것만

    when = (datetime.now(UTC) + timedelta(days=1)).replace(microsecond=0).isoformat()
    past = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    assert api.put(f"/share/chats/{rid}/appointment", json={"meet_at": past, "meet_place": "역 앞"},
                   headers=asker).status_code == 422
    proposed = api.put(f"/share/chats/{rid}/appointment", json={"meet_at": when, "meet_place": "망원역 2번 출구"},
                       headers=asker).json()
    assert proposed["meet_status"] == "PROPOSED" and proposed["meet_proposed_by_me"]
    assert api.post(f"/share/chats/{rid}/appointment/accept", headers=asker).status_code == 409  # 내 제안
    accepted = api.post(f"/share/chats/{rid}/appointment/accept", headers=owner).json()
    assert accepted["meet_status"] == "ACCEPTED" and accepted["meet_place"] == "망원역 2번 출구"
    bodies = [m["body"] for m in api.get(f"/share/chats/{rid}/messages", headers=owner).json()]
    assert bodies[-2].startswith("[약속 제안]") and bodies[-1].startswith("[약속 확정]")


def test_cannot_open_chat_on_finished_post(api: TestClient, db: Session) -> None:
    owner, asker = setup(api, "주인"), setup(api, "늦은이")
    created = post(api, owner, "식빵")
    api.patch(f"/share/posts/{created['id']}", json={"status": "COMPLETED"}, headers=owner)
    assert api.post(f"/share/posts/{created['id']}/chat", headers=asker).status_code == 409


def test_requires_auth(api: TestClient) -> None:
    assert api.get("/share/posts").status_code == 401
    assert api.get("/share/chats").status_code == 401


def test_post_that_expired_later_is_hidden(api: TestClient, db: Session) -> None:
    """올릴 땐 기한 안이었지만 지금은 지난 게시물: 목록에서 빠지고, 상세는 EXPIRED, 채팅도 못 연다."""
    from app.models import SharePost

    owner, viewer = setup(api, "주인"), setup(api, "이웃")
    created = post(api, owner, "어제까지우유")
    row = db.get(SharePost, created["id"])
    row.expiry_date = local_today() - timedelta(days=1)
    db.flush()
    assert names(api, viewer) == []
    detail = api.get(f"/share/posts/{created['id']}", headers=viewer).json()
    assert detail["status"] == "EXPIRED" and detail["days_left"] == -1
    assert api.post(f"/share/posts/{created['id']}/chat", headers=viewer).status_code == 409
    assert api.patch(f"/share/posts/{created['id']}", json={"status": "ACTIVE"}, headers=owner).status_code == 409
