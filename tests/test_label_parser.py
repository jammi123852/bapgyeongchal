"""포장지 글자 해석 — 원작 이웃냉장고 apps/api/test/label-parser.spec.ts 의 사례를 그대로 옮김."""

from __future__ import annotations

from app.services.label_parser import LabelInfo, parse_label


def test_reads_a_typical_korean_food_label() -> None:
    text = "\n".join([
        "제품명: 국산콩 두부", "식품유형 두부", "내용량 300g", "원재료명 대두(국산) 98%, 정제수, 응고제",
        "제조일자 2026.10.18", "소비기한 2026.10.30까지", "알레르기 유발물질: 대두 함유", "나트륨 10mg 당류 1g",
    ])
    assert parse_label(text) == LabelInfo("국산콩 두부", "2026-10-30", "300g", 300, ["대두"], True)
    assert parse_label(text).allergen_codes == ["SOY"]


def test_skips_manufacture_dates_and_reads_the_line_after_the_label() -> None:
    assert parse_label("제조일 26.10.01\n소비기한\n26.11.15").expiry_date == "2026-11-15"
    assert parse_label("EXP 20270105").expiry_date == "2027-01-05"
    assert parse_label("2026년 12월 3일 까지").expiry_date == "2026-12-03"


def test_latest_date_without_keyword_and_impossible_dates_dropped() -> None:
    assert parse_label("2026.10.01\n2026.10.20").expiry_date == "2026-10-20"
    assert parse_label("2026.13.40").expiry_date is None
    assert parse_label("2026.02.30").expiry_date is None


def test_net_weight_line_only_kg_l_thousands() -> None:
    assert parse_label("1회 제공량 30g\n총 내용량 500g").weight_grams == 500
    assert parse_label("1회 제공량 30g\n탄수화물 79g").weight_text is None  # 내용량 줄이 없으면 추측하지 않음
    assert parse_label("당류 12g\n내용량 200g").weight_text == "200g"
    assert parse_label("중량 1.2kg").weight_grams == 1200
    assert parse_label("용량 1L").weight_text == "1L"
    assert parse_label("내용량 1,000g").weight_grams == 1000
    assert parse_label("나트륨 400mg").weight_text is None


def test_ocr_g_to_9_only_on_net_weight_lines_without_unit() -> None:
    assert parse_label("내용량 3009").weight_text == "300g"
    assert parse_label("중량 1.5k9").weight_grams == 1500
    assert parse_label("내용량 300g 3009").weight_text == "300g"
    assert parse_label("제품번호 3009").weight_text is None


def test_allergen_words_without_substring_false_positives() -> None:
    result = parse_label("알레르기 유발물질: 계란, 우유, 밀, 새우 함유\n밀봉하여 맛있게 드세요")
    assert result.allergens == ["알류", "우유", "밀", "새우"] and result.allergen_label_found
    assert parse_label("땅콩 함유 밀봉 맛있게").allergens == ["땅콩"]
    assert parse_label("알레르기: 계란과 대두를 함유 가게 하게").allergens == ["알류", "대두"]


def test_ignores_cross_contamination_notices() -> None:
    assert parse_label("밀,대두,우유 함유\n·땅콩,계란,돼지고기,쇠고기 혼입가능").allergens == ["우유", "대두", "밀"]
    missed = parse_label("이 제품은 땅콩, 토마토, 게, 메추리알, 새우, 메밀, 고등어를 사용한 제품과 같은 제조시설에서 제조하고 있습니다.")
    assert missed == LabelInfo()
    assert parse_label("닭고기, 우유, 대두, 밀, 쇠고기, 난류 함유\n이 제품은 땅콩, 새우를 사용한 제품과 같은 제조시설에서 제조").allergens \
        == ["알류", "우유", "대두", "밀", "닭고기", "쇠고기"]


def test_real_photo_ocr_output() -> None:
    choco = parse_label("제품명\n효코하임\n내용량\n1429\n소비기한\n측면표기일까지\n밀대두우유함유\n땅콩계란돼지고기쇠고기혼입가능")
    assert choco == LabelInfo("효코하임", None, "142g", 142, ["우유", "대두", "밀"], True)
    nugget = parse_label("제품명사파리에간공룡치킨너겠\n내용량\n-\n1k9\n닭고기우유대두밀쇠고기난류함유\n총내용량1%9[1009당245ka")
    assert nugget.item_name == "사파리에간공룡치킨너겠"
    assert nugget.weight_text == "1kg"
    assert nugget.allergens == ["알류", "우유", "대두", "밀", "닭고기", "쇠고기"]
    assert parse_label("제품명\n신라면\n밀대두돼지고기계라쇠고기함유").allergens == ["알류", "대두", "밀", "돼지고기", "쇠고기"]
    assert parse_label("제품명\n신라면").item_name == "신라면"
    assert parse_label("계라우유대두밀돼지고기쇠고기함유").allergens == ["알류", "우유", "대두", "밀", "돼지고기", "쇠고기"]
    assert parse_label("계라우유대두밀대지고기쇠고기함유").allergens == ["알류", "우유", "대두", "밀", "돼지고기", "쇠고기"]
    assert parse_label("내용량\n19\n총내용량1%9[1009당245ka").weight_text is None
    assert parse_label("총 내용량 142 g\n100 g당 538 kcal").weight_text == "142g"
    assert parse_label("제품명\n내용량\n300g").item_name is None


def test_unknown_allergen_status_instead_of_guessing() -> None:
    assert parse_label("원재료명 밀가루, 설탕, 버터") == LabelInfo()
    assert parse_label("") == LabelInfo()
