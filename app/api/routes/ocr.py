"""사진 → 소비기한 후보 / 음식 이름 후보. 로그인한 사용자만 쓸 수 있게 백엔드가 OCR 서버로 전달한다.

결과는 후보일 뿐이다. 앱은 사용자가 확인한 뒤에만 expiry_source=OCR 로 저장한다.
"""

from __future__ import annotations

import httpx
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.db.session import get_db
from app.models import User
from app.services.food_names import common_names
from app.services.name_candidates import known_foods_in

router = APIRouter(prefix="/ocr", tags=["ocr"])

MAX_BYTES = 8 * 1024 * 1024
ALLOWED_TYPES = {"image/jpeg", "image/png", "image/heic", "image/heif", "image/webp"}


async def _forward(image: UploadFile, path: str, unavailable: str) -> dict:
    if image.content_type not in ALLOWED_TYPES:
        raise HTTPException(status_code=415, detail="사진 파일만 올릴 수 있어요.")
    data = await image.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="사진이 너무 커요 (최대 8MB).")

    settings = get_settings()
    try:
        async with httpx.AsyncClient(timeout=settings.ocr_timeout_seconds) as client:
            response = await client.post(
                f"{settings.ocr_service_url}{path}",
                files={"image": (image.filename or "photo.jpg", data, image.content_type)},
            )
    except httpx.HTTPError:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=unavailable) from None
    if response.status_code != 200:
        detail = response.json().get("detail", "사진을 읽지 못했어요.") if response.content else "사진을 읽지 못했어요."
        raise HTTPException(status_code=response.status_code, detail=detail)
    return response.json()


@router.post("/expiry")
async def read_expiry(
    image: UploadFile = File(...),
    _: User = Depends(get_current_user),
) -> dict:
    return await _forward(image, "/expiry", "사진 읽기 서버에 연결할 수 없어요. 날짜를 직접 입력해 주세요.")


@router.post("/name")
async def read_name(
    image: UploadFile = File(...),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """포장 사진 → 이름 후보. 글자 후보 + 그 안에 든 아는 재료 이름(예: '국산콩 부침두부' → '두부')."""
    result = await _forward(image, "/name", "사진 읽기 서버에 연결할 수 없어요. 이름을 직접 입력해 주세요.")
    texts = result.get("candidates", [])
    return {**result, "foods": known_foods_in(texts, common_names(db))}
