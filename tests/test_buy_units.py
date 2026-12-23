"""app/services/buy_units.py — g/ml 표기 → 사는 개수 환산."""

from __future__ import annotations

import pytest

from app.services.buy_units import BUY_UNIT_GRAMS, buy_hint, buy_hint_for, parse_grams


@pytest.mark.parametrize(
    ("amount", "expected"),
    [
        ("40g (1/4개)", 40.0),
        ("150g (1/2개)", 150.0),
        ("1.5kg", 1500.0),
        ("200ml", 200.0),
        ("등심, 60g", 60.0),
        ("1/2개", None),
        ("약간", None),
        ("", None),
    ],
)
def test_parse_grams(amount: str, expected: float | None) -> None:
    assert parse_grams(amount) == expected


def test_buy_hint_rounds_up_and_minimum_one() -> None:
    assert buy_hint("양파", 10) == "약 1개 (1개 약 200g)"
    assert buy_hint("양파", 200) == "약 1개 (1개 약 200g)"
    assert buy_hint("양파", 210) == "약 2개 (1개 약 200g)"
    assert buy_hint("자두", 150) == "약 3개 (1개 약 70g)"  # ceil(150/70)=3


def test_buy_hint_unknown_key_or_zero_is_none() -> None:
    assert buy_hint("없는재료", 100) is None
    assert buy_hint("양파", 0) is None


def test_buy_hint_for_combines_parse_and_lookup() -> None:
    assert buy_hint_for("자두", "200g") == "약 3개 (1개 약 70g)"
    assert buy_hint_for("자두", "1/2개") is None  # 양을 g 로 못 읽음
    assert buy_hint_for("없는재료", "200g") is None


def test_table_keys_are_normalized_exact_match_only() -> None:
    """표 키는 app.services.ingredients.normalize() 결과와 정확히 같을 때만 쓴다(퍼지 매칭 금지)."""
    from app.services.ingredients import normalize

    for key in BUY_UNIT_GRAMS:
        assert normalize(key) == key, f"{key} 는 normalize() 를 거치지 않은 키"
