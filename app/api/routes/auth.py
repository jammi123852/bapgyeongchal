"""인증 라우트: 기기 자동 계정 / (앱에서 안 쓰는) 이메일 가입·로그인 / 로그아웃 / 내 정보."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.security import (
    create_access_token,
    hash_password,
    hash_recovery_code,
    new_recovery_code,
    normalize_recovery_code,
    verify_password,
)
from app.db.session import get_db
from app.models import User
from app.schemas.auth import (
    DeviceRequest,
    LoginRequest,
    RecoverRequest,
    RecoveryCodeResponse,
    RecoveryCodeStatus,
    SignupRequest,
    TokenResponse,
    UserResponse,
)
from app.services.recovery_limit import client_key, is_blocked, record_failure

router = APIRouter(tags=["auth"])


def _issue_token(user: User) -> TokenResponse:
    token, expires_in = create_access_token(user.id, user.token_version)
    return TokenResponse(access_token=token, expires_in=expires_in)


@router.post("/auth/device", response_model=TokenResponse)
def device(body: DeviceRequest, db: Session = Depends(get_db)) -> TokenResponse:
    """기기 키로 계정을 찾고, 없으면 만든다. 로그인 화면 없이 앱이 켜질 때 부른다.

    기기 키는 무작위 고엔트로피 값이라 sha256 으로 충분하다 (비밀번호와 달리 추측 불가).
    """
    key_hash = hashlib.sha256(body.device_key.encode("ascii")).hexdigest()
    user = db.scalar(sa.select(User).where(User.device_key_hash == key_hash))
    if user is None:
        user = User(device_key_hash=key_hash)
        db.add(user)
        try:
            db.flush()
        except IntegrityError:
            # 같은 키로 동시에 두 번 들어온 경우: 먼저 만들어진 계정을 쓴다
            db.rollback()
            user = db.scalar(sa.select(User).where(User.device_key_hash == key_hash))
            if user is None:
                raise
        db.refresh(user)
        db.commit()
    if user.is_deleted:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="사용할 수 없는 기기 계정입니다.")
    return _issue_token(user)


@router.get("/auth/recovery-code", response_model=RecoveryCodeStatus)
def recovery_code_status(user: User = Depends(get_current_user)) -> RecoveryCodeStatus:
    """복구 코드를 만들어 뒀는지 (원문은 저장하지 않아 다시 보여줄 수 없다)."""
    return RecoveryCodeStatus(exists=user.recovery_code_hash is not None, created_at=user.recovery_code_created_at)


@router.post("/auth/recovery-code", response_model=RecoveryCodeResponse, status_code=status.HTTP_201_CREATED)
def create_recovery_code(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> RecoveryCodeResponse:
    """새 복구 코드를 만든다. 예전 코드는 더 이상 쓸 수 없다. 원문은 이 응답에서만 보인다."""
    if user.demo_session_id is not None:  # FINAL-1: 데모 계정은 다른 기기로 옮기지 않는다
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="데모 계정에서는 복구 코드를 만들 수 없어요.")
    for _ in range(3):  # 80비트라 겹칠 일은 사실상 없지만 unique 위반이면 다시 만든다
        code = new_recovery_code()
        normalized = normalize_recovery_code(code)
        assert normalized is not None
        user.recovery_code_hash = hash_recovery_code(normalized)
        user.recovery_code_created_at = datetime.now(UTC)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            continue
        return RecoveryCodeResponse(recovery_code=code, created_at=user.recovery_code_created_at)
    raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="잠시 후 다시 시도해 주세요.")


@router.post("/auth/recover", response_model=TokenResponse)
def recover(body: RecoverRequest, request: Request, db: Session = Depends(get_db)) -> TokenResponse:
    """복구 코드로 계정을 이 기기로 옮긴다: 새 기기 키를 계정에 연결하고 예전 기기의 토큰은 무효로 만든다.

    예전 기기는 다음 요청에서 401 → 예전 키로 다시 연결 → 그 키는 이제 어느 계정에도 없으므로 빈 새 계정이 된다.
    코드가 틀린 경우와 삭제된 계정은 같은 404 로 답한다 (어느 쪽인지 드러내지 않는다).

    brute-force 제한(§8-2): 클라이언트(IP)별 15분 안 실패 5번을 넘으면 429. 다른 클라이언트의
    실패는 이 요청을 막지 않고, 코드가 맞으면(이 요청이 성공하면) 실패 횟수와 무관하게 통과한다.
    """
    key = client_key(request)
    now = datetime.now(UTC)
    if is_blocked(db, key, now):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="복구 코드 시도가 너무 많아요. 15분 후 다시 시도해 주세요.",
        )

    normalized = normalize_recovery_code(body.recovery_code)
    not_found = HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="복구 코드가 맞지 않아요.")
    if normalized is None:
        record_failure(db, key, now)
        db.commit()
        raise not_found
    user = db.scalar(sa.select(User).where(User.recovery_code_hash == hash_recovery_code(normalized)))
    if user is None or user.is_deleted:
        record_failure(db, key, now)
        db.commit()
        raise not_found
    user.device_key_hash = hashlib.sha256(body.device_key.encode("ascii")).hexdigest()
    user.token_version += 1
    try:
        db.commit()
    except IntegrityError:
        # 새 기기 키가 이미 다른 계정에 쓰이고 있다 (앱은 매번 새 키를 만들어 보내므로 정상이라면 안 생긴다)
        # 코드 자체는 맞았으므로 brute-force 실패로 세지 않는다.
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="이 기기 키는 이미 쓰이고 있어요.") from None
    db.refresh(user)
    return _issue_token(user)


@router.post("/auth/signup", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def signup(body: SignupRequest, db: Session = Depends(get_db)) -> TokenResponse:
    user = User(email=body.email, password_hash=hash_password(body.password))
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="이미 가입된 이메일입니다."
        ) from None
    db.refresh(user)
    db.commit()
    return _issue_token(user)


@router.post("/auth/login", response_model=TokenResponse)
def login(body: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    user = db.scalar(sa.select(User).where(User.email == body.email))
    password_hash = user.password_hash if user is not None and not user.is_deleted else None
    if not verify_password(body.password, password_hash) or user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="이메일 또는 비밀번호가 올바르지 않습니다.",
        )
    return _issue_token(user)


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> Response:
    """이 사용자에게 발급된 모든 토큰을 무효화한다 (모든 기기에서 로그아웃)."""
    user.token_version += 1
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", response_model=UserResponse)
def me(user: User = Depends(get_current_user)) -> UserResponse:
    return UserResponse(
        id=user.id, email=user.email, timezone=user.timezone, created_at=user.created_at
    )
