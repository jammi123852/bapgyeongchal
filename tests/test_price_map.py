"""재료 → 참가격 상품 표 (app/services/price_map.py). DB 불필요."""

from __future__ import annotations

from app.services.ingredients import normalize
from app.services.price_map import ALIASES, PRICE_MAP, price_key


def test_aliases_point_to_existing_keys() -> None:
    assert all(target in PRICE_MAP for target in ALIASES.values())


def test_keys_are_normalized_forms() -> None:
    # 레시피 재료는 normalize() 를 거친 키로 조회된다. 표의 키도 그 형태여야 조회된다.
    assert all(normalize(key) == key for key in PRICE_MAP)


def test_price_key_lookup() -> None:
    assert price_key(normalize("대파")) == "파"
    assert price_key(normalize("달걀")) == "계란"
    assert price_key(normalize("쇠고기")) == "소고기"
    assert price_key(normalize("방울토마토")) is None  # 끝말이 같아도 다른 재료는 잇지 않는다
    assert price_key(normalize("사과")) is None  # '불가리스 사과'(요거트) 같은 오매칭 방지: 표에 없음
