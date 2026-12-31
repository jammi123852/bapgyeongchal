"""기능 켜기·끄기 관문 (M6). 화면에서 숨기는 것만으로 두지 않고 API 에서도 막는다.

공동 섭취자 기능(M2 공동 식사·초대 코드·참여자 증상 공유·M5 웹 확인 링크·비회원 참여)은 2026-11-29 사용자 요청으로
활성 기능에서 제외했다(코드·저장된 데이터는 보존). 이미 저장된 자기 데이터의 삭제·참여 취소·건강정보 공유 끄기·
웹 응답 삭제·건강정보 철회는 계속 허용한다(개인정보 권리).
"""

from fastapi import HTTPException, status

from app.core.config import get_settings

DISABLED_MSG = "함께 먹은 사람 기능은 현재 제공하지 않아요. 이미 저장한 기록을 지우거나 공유를 끄는 것은 계속 할 수 있어요."


def shared_enabled() -> bool:
    return bool(get_settings().shared_meal_enabled)


def require_shared() -> None:
    if not shared_enabled():
        raise HTTPException(status_code=status.HTTP_410_GONE, detail=DISABLED_MSG)
