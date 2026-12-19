"""포장 사진 OCR 글자 → 음식 이름 후보 (2026-10-02, 사용자 선택 "포장 글자 읽어 후보 제시").

모델 없이 규칙만: 포장지에서 제품 이름은 보통 가장 큰 글자다. 표기 항목(원재료명·영양정보·소비기한 등)과
숫자 위주 줄은 뺀다. 결과는 후보일 뿐이고 앱에서 사용자가 고른다 (자동 입력 안 함).
정확도는 측정한 적 없음.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

# 제품 이름이 아닌 표기 항목에 자주 나오는 말 (한 단어라도 들어 있으면 뺀다)
NOISE_WORDS = (
    "원재료", "원산지", "영양", "열량", "칼로리", "kcal", "나트륨", "탄수화물", "단백질", "지방", "당류",
    "콜레스테롤", "기준치", "소비기한", "유통기한", "제조", "판매원", "수입원", "제조원", "보관", "냉장보관",
    "냉동보관", "내용량", "중량", "품목보고", "알레르기", "함유", "주의", "섭취", "개봉", "전자레인지", "반품",
    "교환", "고객", "상담", "소비자", "주소", "전화", "바코드", "www", "http", "까지", "이후", "부정", "불량",
    "신고", "1399", "재활용", "분리배출",
)

MAX_LEN = 20
SENTENCE_END = re.compile(r"(니다|세요|어요|아요|해요|십시오|있음|됩니다|드립니다|입니다)\s*$")
MAX_CANDIDATES = 5


@dataclass(frozen=True)
class OcrLine:
    text: str
    height: float  # 글자 상자 높이 (픽셀). 클수록 제목일 가능성
    score: float = 1.0


def clean(text: str) -> str:
    """기호 정리: 한글·영문·숫자·공백만 남기고 공백을 하나로."""
    text = re.sub(r"[^0-9A-Za-z가-힣\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def is_name_like(text: str) -> bool:
    if not text or len(text) > MAX_LEN:
        return False
    if len(re.findall(r"[가-힣]", text)) < 2:
        return False
    digits = len(re.findall(r"\d", text))
    if digits / len(text.replace(" ", "")) > 0.3:
        return False
    lowered = text.lower()
    if any(word in lowered for word in NOISE_WORDS):
        return False
    # 설명 문장은 이름이 아니다 ("맛있게 즐기실 수 있습니다", "꼭 확인하세요")
    return not SENTENCE_END.search(text)


def name_candidates(lines: Sequence[OcrLine]) -> list[str]:
    """큰 글자 순 (같으면 인식 점수 순), 중복 제거, 최대 5개."""
    ranked = sorted(lines, key=lambda line: (-line.height, -line.score))
    out: list[str] = []
    for line in ranked:
        text = clean(line.text)
        if is_name_like(text) and text not in out:
            out.append(text)
        if len(out) >= MAX_CANDIDATES:
            break
    return out


def known_foods_in(texts: Iterable[str], known: Sequence[str]) -> list[str]:
    """후보 글자 안에 들어 있는 아는 재료 이름 ('국산콩 부침두부' → '두부'). 긴 이름 먼저, 2글자 이상."""
    names = sorted({k for k in known if len(k) >= 2}, key=len, reverse=True)
    out: list[str] = []
    for text in texts:
        compact = text.replace(" ", "")
        hits: list[tuple[int, str]] = []
        for name in names:  # 긴 이름부터: '부침두부'를 잡으면 그 안의 '두부'는 건너뜀
            if name in compact and name not in out and not any(name in h for _, h in hits) \
                    and not any(name in found for found in out):
                hits.append((compact.index(name), name))
        out.extend(name for _, name in sorted(hits))  # 글자 안에서 나온 순서대로
    return out[:MAX_CANDIDATES]
