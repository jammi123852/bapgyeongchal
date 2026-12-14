"""말로 한 음식 등록 문장 해석 (app/services/speech_parse.py). DB 불필요."""

from __future__ import annotations

from datetime import date

import pytest

from app.core.enums import StorageType
from app.services.speech_parse import parse_spoken_foods

TODAY = date(2026, 10, 2)


def one(text: str) -> tuple[str, date | None, StorageType | None]:
    [food] = parse_spoken_foods(text, TODAY)
    return food.name, food.expiry_date, food.storage_type


@pytest.mark.parametrize(("text", "expected"), [
    ("두부 내일까지", ("두부", date(2026, 10, 3), None)),
    ("우유 냉장 일주일", ("우유", date(2026, 10, 9), StorageType.FRIDGE)),
    ("계란 3일 뒤", ("계란", date(2026, 10, 5), None)),
    ("만두 냉동", ("만두", None, StorageType.FREEZER)),
    ("요거트 10월 5일까지", ("요거트", date(2026, 10, 5), None)),
    ("김치 한 달", ("김치", date(2026, 11, 2), None)),
    ("엄마 반찬 사흘", ("엄마 반찬", date(2026, 10, 5), None)),
    ("소비기한 모레 두부를", ("두부", date(2026, 10, 4), None)),
    ("햄 2주", ("햄", date(2026, 10, 16), None)),
    ("고구마 실온", ("고구마", None, StorageType.PANTRY)),
    ("떡 1월 5일", ("떡", date(2027, 1, 5), None)),  # 지난 달이 아니라 내년
])
def test_single(text: str, expected: tuple) -> None:
    assert one(text) == expected


def test_multiple_with_and_without_separators() -> None:
    foods = parse_spoken_foods("두부 내일까지 우유 냉장 일주일 그리고 만두 냉동, 사과", TODAY)
    assert [(f.name, f.expiry_date, f.storage_type) for f in foods] == [
        ("두부", date(2026, 10, 3), None),
        ("우유", date(2026, 10, 9), StorageType.FRIDGE),
        ("만두", None, StorageType.FREEZER),
        ("사과", None, None),
    ]


def test_empty_and_only_dates() -> None:
    assert parse_spoken_foods("", TODAY) == []
    assert parse_spoken_foods("내일까지", TODAY) == []


def test_parse_speech_api(api) -> None:  # type: ignore[no-untyped-def]
    from tests.conftest import signup_headers

    headers = signup_headers(api)
    response = api.post("/foods/parse-speech", json={"text": "두부 내일까지, 만두 냉동"}, headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert [f["name"] for f in body] == ["두부", "만두"]
    assert body[1]["storage_type"] == "FREEZER"
    assert api.post("/foods/parse-speech", json={"text": ""}, headers=headers).status_code == 422
    assert api.post("/foods/parse-speech", json={"text": "두부"}).status_code == 401
