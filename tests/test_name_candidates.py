"""포장 글자 → 음식 이름 후보 (app/services/name_candidates.py). 모델·DB 불필요."""

from __future__ import annotations

from app.services.name_candidates import OcrLine, known_foods_in, name_candidates


def test_biggest_text_first_and_noise_removed() -> None:
    lines = [
        OcrLine("원재료명: 대두(국산), 정제수", 30),
        OcrLine("국산콩 부침두부", 120),
        OcrLine("소비기한 2026.10.05까지", 40),
        OcrLine("영양정보 총 내용량 300g", 35),
        OcrLine("풀무원", 60),
        OcrLine("300g", 90),
        OcrLine("냉장보관(0~10℃)", 25),
        OcrLine("두부", 80),
    ]
    assert name_candidates(lines) == ["국산콩 부침두부", "두부", "풀무원"]


def test_symbols_cleaned_and_dedup() -> None:
    lines = [OcrLine("[매일] 우유!", 50), OcrLine("매일 우유", 40), OcrLine("A", 100)]
    assert name_candidates(lines) == ["매일 우유"]


def test_known_foods() -> None:
    known = ["두부", "부침두부", "콩", "우유", "딸기"]
    assert known_foods_in(["국산콩 부침두부", "딸기 우유"], known) == ["부침두부", "딸기", "우유"]


def test_sentences_are_not_names() -> None:
    """2026-10-02 A단계 스모크(ExpDate train 뒷면 사진)에서 문장이 후보로 올라온 것을 막는다."""
    lines = [OcrLine("맛있게 즐기실 수 있습니다", 60), OcrLine("꼭 확인하세요", 50), OcrLine("프리미엄 다크 로스팅", 40)]
    assert name_candidates(lines) == ["프리미엄 다크 로스팅"]
