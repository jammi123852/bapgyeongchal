"""app/services/buy_units.py — g/ml 표기 → 사는 개수 환산."""

from __future__ import annotations

import pytest

from app.services.buy_units import BUY_UNIT_GRAMS, buy_hint, buy_hint_for, parse_grams, unit_weight_range, use_fraction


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
    assert buy_hint("양파", 10) == "1개보다 훨씬 적게 필요 (1개 약 200g)"  # 한 개의 1/4 미만
    assert buy_hint("양파", 50) == "약 1개 (1개 약 200g)"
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


def test_chicken_is_not_in_table() -> None:
    assert buy_hint_for("닭고기", "150g") is None  # 팩으로 사는 품목 — '약 1마리' 안내 금지


@pytest.mark.parametrize(
    ("unit", "expected"),
    [
        ("100g", (100.0, 100.0)),
        ("1망(1.5kg)", (1500.0, 1500.0)),
        ("1단(500~800g)", (500.0, 800.0)),
        ("900ml~1L", (900.0, 1000.0)),
        ("4kg", (4000.0, 4000.0)),
        ("슬라이스 270g", (270.0, 270.0)),
        ("10개", None),
        ("1통", None),
    ],
)
def test_unit_weight_range(unit: str, expected: tuple[float, float] | None) -> None:
    assert unit_weight_range(unit) == expected


def test_use_fraction() -> None:
    assert use_fraction("쌀", "4kg", "100g") == (0.025, 0.025)
    low, high = use_fraction("파", "1단(500~800g)", "10g")
    assert (round(low, 4), round(high, 4)) == (0.0125, 0.02)  # 무거운 단이면 덜, 가벼운 단이면 더
    assert use_fraction("계란", "10개", "2개") == (0.2, 0.2)
    assert use_fraction("계란", "10개", "30g (1/2개)") == (0.05, 0.05)  # 개수 표기가 있으면 그것 먼저
    assert use_fraction("애호박", "1개", "150g") == (0.5, 0.5)  # 개수 단위 + g → 무게표(1개 약 300g)
    assert use_fraction("양파", "1망(1.5kg)", "1/2개") == (100 / 1500, 100 / 1500)  # 개수 → 무게표 → 망 무게
    assert use_fraction("없는재료", "1통", "20g") is None
    assert use_fraction("라면", "5개입", "1봉지") == (0.2, 0.2)
