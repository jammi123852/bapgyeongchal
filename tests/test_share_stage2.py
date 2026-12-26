"""이웃 나눔 2단계: 찜 · 사진(메타데이터 제거) · 후기·매너 온도 · 이웃 프로필 · 배지."""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.services.share import manner_temperature
from app.services.share_photos import PhotoError, clean_photo
from tests.test_share import post, setup

# 아주 작은 JPEG: SOI + APP0(JFIF) + APP1(EXIF, 가짜 GPS 문자열) + COM + SOS(그림 데이터 흉내) + EOI
JFIF = b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
EXIF = b"Exif\x00\x00GPSLatitude=37.5665"
APP1 = b"\xff\xe1" + struct.pack(">H", len(EXIF) + 2) + EXIF
COM = b"\xff\xfe" + struct.pack(">H", 9) + b"comment"
SCAN = b"\xff\xda" + struct.pack(">H", 8) + b"\x01\x01\x00\x00\x3f\x00" + b"\x12\x34\x56"
JPEG = b"\xff\xd8" + JFIF + APP1 + COM + SCAN + b"\xff\xd9"


def png_chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


PNG = (b"\x89PNG\r\n\x1a\n" + png_chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0))
       + png_chunk(b"tEXt", b"GPS\x0037.5665") + png_chunk(b"eXIf", b"MM\x00*")
       + png_chunk(b"IDAT", zlib.compress(b"\x00\x00")) + png_chunk(b"IEND", b""))


@pytest.fixture(autouse=True)
def photo_tmp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(get_settings(), "share_photo_dir", str(tmp_path))
    return tmp_path


def test_manner_temperature() -> None:
    assert manner_temperature([]) == 36.5
    assert manner_temperature([2, 1, -1]) == 36.5  # +0.2 +0.1 -0.3
    assert manner_temperature([2] * 400) == 99.0 and manner_temperature([-1] * 200) == 0.0


def test_clean_photo_strips_metadata() -> None:
    cleaned, ext = clean_photo(JPEG)
    assert ext == "jpg" and b"GPSLatitude" not in cleaned and b"comment" not in cleaned
    assert cleaned.startswith(b"\xff\xd8" + JFIF) and cleaned.endswith(SCAN + b"\xff\xd9")  # 그림 데이터는 그대로
    cleaned_png, ext = clean_photo(PNG)
    assert ext == "png" and b"GPS" not in cleaned_png and b"eXIf" not in cleaned_png and b"IDAT" in cleaned_png
    with pytest.raises(PhotoError):
        clean_photo(b"GIF89a....")
    with pytest.raises(PhotoError):
        clean_photo(b"\xff\xd8\xff\xe1\x00")  # 잘린 JPEG


def test_photo_upload_owner_only_and_served(api: TestClient, photo_tmp: Path) -> None:
    owner, other = setup(api, "주인"), setup(api, "이웃")
    created = post(api, owner, "두부")
    url = f"/share/posts/{created['id']}/photo"
    assert api.post(url, files={"image": ("a.jpg", JPEG, "image/jpeg")}, headers=other).status_code == 403
    bad = api.post(url, files={"image": ("a.gif", b"GIF89a", "image/gif")}, headers=owner)
    assert bad.status_code == 422 and "JPG" in bad.json()["detail"]
    uploaded = api.post(url, files={"image": ("a.jpg", JPEG, "image/jpeg")}, headers=owner).json()
    photo = uploaded["photo_url"]
    assert photo.startswith("/share/photos/") and photo.endswith(".jpg")
    served = api.get(photo)
    assert served.status_code == 200 and b"GPSLatitude" not in served.content
    assert api.get("/share/photos/..%2F..%2Fetc%2Fpasswd").status_code in (404, 422)  # 이름 형식 밖
    first = photo_tmp / photo.rsplit("/", 1)[1]
    replaced = api.post(url, files={"image": ("b.png", PNG, "image/png")}, headers=owner).json()["photo_url"]
    assert replaced.endswith(".png") and not first.exists()  # 바꾸면 옛 파일 삭제
    api.patch(f"/share/posts/{created['id']}", json={"status": "DELETED"}, headers=owner)
    assert list(photo_tmp.iterdir()) == []  # 내리면 사진도 삭제


def test_likes(api: TestClient) -> None:
    owner, fan = setup(api, "주인"), setup(api, "팬팬")
    created = post(api, owner, "계란")
    url = f"/share/posts/{created['id']}/like"
    assert api.put(url, headers=owner).status_code == 409
    liked = api.put(url, headers=fan).json()
    assert liked["liked"] and liked["like_count"] == 1
    assert api.put(url, headers=fan).json()["like_count"] == 1  # 두 번 눌러도 1
    assert [p["item_name"] for p in api.get("/share/posts/liked", headers=fan).json()] == ["계란"]
    assert api.get(f"/share/posts/{created['id']}", headers=owner).json()["like_count"] == 1
    api.patch(f"/share/posts/{created['id']}", json={"status": "COMPLETED"}, headers=owner)
    assert api.get("/share/posts/liked", headers=fan).json() == []  # 끝난 나눔은 빠짐
    assert api.delete(url, headers=fan).json()["liked"] is False


def complete_with_chat(api: TestClient, owner: dict, taker: dict, name: str = "양파") -> str:
    created = post(api, owner, name)
    room = api.post(f"/share/posts/{created['id']}/chat", headers=taker).json()
    api.post(f"/share/chats/{room['id']}/messages", json={"body": "받고 싶어요"}, headers=taker)
    done = api.patch(f"/share/posts/{created['id']}", json={"status": "COMPLETED", "completed_room_id": room["id"]},
                     headers=owner)
    assert done.status_code == 200, done.text
    return created["id"]


def test_reviews_manner_and_badges(api: TestClient) -> None:
    owner, taker, stranger = setup(api, "주인"), setup(api, "받은이"), setup(api, "남남")
    post_id = complete_with_chat(api, owner, taker)
    owner_id = api.get(f"/share/posts/{post_id}", headers=owner).json()["owner_id"]

    # 배지: 주인은 안 읽은 채팅 1 + 남길 후기 1, 받은이는 남길 후기 1
    assert api.get("/share/badges", headers=owner).json() == {"unread_chats": 1, "pending_reviews": 1,
                                                               "new_reviews": 0, "total": 2}
    assert [p["partner_nickname"] for p in api.get("/share/reviews/pending", headers=taker).json()] == ["주인"]
    assert api.get("/share/reviews/pending", headers=stranger).json() == []

    body = {"post_id": post_id, "rating": 2, "praises": ["응답이 빨라요", "응답이 빨라요"]}
    assert api.post("/share/reviews", json={**body, "praises": ["불친절해요"]}, headers=taker).status_code == 422
    assert api.post("/share/reviews", json={**body, "rating": 3}, headers=taker).status_code == 422
    assert api.post("/share/reviews", json=body, headers=stranger).status_code == 404
    assert api.post("/share/reviews", json=body, headers=taker).status_code == 201
    assert api.post("/share/reviews", json=body, headers=taker).status_code == 409  # 한 번만

    profile = api.get(f"/share/users/{owner_id}/profile", headers=stranger).json()
    assert profile["manner_temperature"] == 36.7 and profile["review_count"] == 1
    assert profile["praises"] == [{"praise": "응답이 빨라요", "count": 1}]  # 중복 선택은 한 번만
    assert profile["completed_count"] == 1 and not profile["is_me"]
    assert "latitude" not in profile and "email" not in profile

    badges = api.get("/share/badges", headers=owner).json()
    assert badges["new_reviews"] == 1
    received = api.get("/share/reviews/received", headers=owner).json()
    assert received[0]["is_new"] and received[0]["rating_label"] == "최고예요" and received[0]["reviewer_nickname"] == "받은이"
    assert api.post("/share/reviews/seen", headers=owner).status_code == 204
    assert api.get("/share/badges", headers=owner).json()["new_reviews"] == 0
    assert api.get("/share/reviews/received", headers=owner).json()[0]["is_new"] is False


def test_completed_room_must_belong_to_post(api: TestClient) -> None:
    owner, taker = setup(api, "주인"), setup(api, "받은이")
    a, b = post(api, owner, "가"), post(api, owner, "나")
    room = api.post(f"/share/posts/{a['id']}/chat", headers=taker).json()
    wrong = api.patch(f"/share/posts/{b['id']}", json={"status": "COMPLETED", "completed_room_id": room["id"]},
                      headers=owner)
    assert wrong.status_code == 422
    # 채팅 밖에서 나눴으면 후기 대상이 없다
    api.patch(f"/share/posts/{b['id']}", json={"status": "COMPLETED"}, headers=owner)
    assert api.get("/share/reviews/pending", headers=owner).json() == []


def test_badges_zero_without_profile(api: TestClient) -> None:
    from tests.test_share import device

    headers = device(api)
    assert api.get("/share/badges", headers=headers).json()["total"] == 0
