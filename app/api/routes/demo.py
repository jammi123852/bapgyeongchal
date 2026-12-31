"""FINAL-1 데모 모드 라우트.

- POST /demo/start   회원가입 없이 새 데모 계정(체험자)을 만들고 가상 기록을 채운다. 기기 키·토큰을 돌려준다.
                     이 계정은 데모 세션(demo_session_id)에 묶여, 같은 세션의 가상 이웃만 보인다.
- GET  /demo/me      지금 계정이 데모인지·시나리오·만든 때
- POST /demo/reset   지금 데모 계정을 끝내고(토큰 무효) 같은 시나리오의 새 데모 계정을 만든다. 다른 계정은 건드리지 않는다.
- POST /demo/end     지금 데모 계정을 끝낸다(토큰 무효). 일반 계정에서는 403.

일반 계정 데이터는 읽지도 지우지도 않는다. 초기화·종료는 '요청한 토큰의 데모 계정'만 대상으로 하고 다른 id 를 받지 않는다.
"""

from __future__ import annotations

import hashlib
import secrets
import threading
import time
import uuid
from collections import deque
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.security import create_access_token
from app.db.session import get_db
from app.models import User
from app.services.demo_seed import SCENARIOS, DemoSeedError, seed_scenario
from app.services.recovery_limit import client_key

router = APIRouter(prefix="/demo", tags=["demo"])

NOTICE = "데모 모드예요. 모든 식재료·식사·증상 기록은 체험용 가상 기록이고, 실제 사람의 기록이 아니에요."

_lock = threading.Lock()
_starts: deque[tuple[float, str]] = deque()


def _rate_ok(ip: str) -> bool:
    s = get_settings()
    now = time.monotonic()
    with _lock:
        while _starts and now - _starts[0][0] > 3600:
            _starts.popleft()
        if len(_starts) >= s.demo_starts_per_hour or sum(1 for _, k in _starts if k == ip) >= s.demo_starts_per_ip_hour:
            return False
        _starts.append((now, ip))
        return True


class StartIn(BaseModel):
    scenario: str = Field(default="full", max_length=40)


class StartOut(BaseModel):
    device_key: str
    access_token: str
    scenario: str
    scenario_label: str
    seconds: float
    counts: dict
    notice: str


def _create_demo(db: Session, scenario: str) -> StartOut:
    t0 = time.monotonic()
    key = secrets.token_hex(32)
    now = datetime.now(UTC)
    user = User(device_key_hash=hashlib.sha256(key.encode("ascii")).hexdigest(), demo_seeded_at=now,
                demo_session_id=uuid.uuid4(), demo_scenario=scenario, demo_role="OWNER")
    db.add(user)
    db.commit()
    db.refresh(user)
    try:
        res = seed_scenario(db, user, scenario, now)
        if scenario == "full":
            from fastapi.testclient import TestClient

            from app.main import app
            from app.services.demo_seed import _neighbors

            res["counts"].update({k: v for k, v in _neighbors(TestClient(app), db, user, user.demo_session_id, now).items() if k in ("neighbors", "posts")})
    except Exception as e:  # noqa: BLE001 — 시드 실패 시 그 데모 계정만 닫는다
        # 만들다 실패한 데모 계정은 쓰지 못하게 닫는다(일반 계정과 무관)
        user.token_version += 1
        user.deleted_at = datetime.now(UTC)
        db.commit()
        raise HTTPException(status_code=500, detail=f"데모를 만들지 못했어요: {e}") from None
    token, _ = create_access_token(user.id, user.token_version)
    return StartOut(device_key=key, access_token=token, scenario=scenario, scenario_label=SCENARIOS[scenario],
                    seconds=round(time.monotonic() - t0, 2), counts=res["counts"], notice=NOTICE)


def _check_enabled(request: Request) -> None:
    if not get_settings().demo_mode_enabled:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="데모 모드가 꺼져 있어요.")
    if not _rate_ok(client_key(request)):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="데모를 너무 자주 만들었어요. 잠시 뒤 다시 해 주세요.")


@router.get("/scenarios")
def scenarios() -> dict:
    return {"enabled": get_settings().demo_mode_enabled, "scenarios": [{"key": k, "label": v} for k, v in SCENARIOS.items()], "notice": NOTICE}


@router.post("/start", response_model=StartOut, status_code=status.HTTP_201_CREATED)
def start(body: StartIn, request: Request, db: Session = Depends(get_db)) -> StartOut:
    if body.scenario not in SCENARIOS:
        raise HTTPException(status_code=422, detail="알 수 없는 체험 시나리오예요.")
    _check_enabled(request)
    return _create_demo(db, body.scenario)


def _require_demo_owner(user: User) -> None:
    if user.demo_session_id is None or user.demo_role != "OWNER":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="데모 계정에서만 쓸 수 있어요.")


@router.get("/me")
def me(user: User = Depends(get_current_user)) -> dict:
    is_demo = user.demo_session_id is not None
    return {"is_demo": is_demo, "scenario": user.demo_scenario if is_demo else None,
            "scenario_label": SCENARIOS.get(user.demo_scenario or "", None) if is_demo else None,
            "seeded_at": user.demo_seeded_at if is_demo else None, "notice": NOTICE if is_demo else None}


def _end(db: Session, user: User) -> None:
    """이 데모 세션(체험자 + 가상 이웃)의 토큰을 모두 무효로 한다. 기록 행은 정리 정책(scripts/final1/demo_cleanup.py)이 지운다."""
    from sqlalchemy import select

    for u in db.scalars(select(User).where(User.demo_session_id == user.demo_session_id)):
        u.token_version += 1
        u.deleted_at = u.deleted_at or datetime.now(UTC)
    db.commit()


@router.post("/reset", response_model=StartOut, status_code=status.HTTP_201_CREATED)
def reset(request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> StartOut:
    _require_demo_owner(user)
    _check_enabled(request)
    scenario = user.demo_scenario or "full"
    _end(db, user)
    return _create_demo(db, scenario)


@router.post("/end")
def end(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    _require_demo_owner(user)
    _end(db, user)
    return {"ended": True}
