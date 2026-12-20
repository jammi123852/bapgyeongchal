"""복구 코드 brute-force 제한 (migration 0015, §8-2 "시도 횟수 제한 없음" 보완).

클라이언트(IP)별로 최근 15분 안의 실패 시도가 5번을 넘으면 더 시도하지 못하게 막는다.
- 성공한 시도는 남기지 않는다: 다른 사람(다른 IP)의 실패가 내 성공을 막지 않고,
  성공 직후엔 더 막을 이유가 없다.
- 원문 코드는 절대 저장하지 않는다 — '실패했다' 는 사실과 시각만 남긴다.
- DB 테이블이라 서버 재시작·여러 worker 에서도 그대로 유지된다 (메모리 카운터가 아니다).
"""

from __future__ import annotations

from datetime import datetime, timedelta

import sqlalchemy as sa
from fastapi import Request
from sqlalchemy.orm import Session

from app.models import RecoveryCodeAttempt

MAX_ATTEMPTS = 5
WINDOW = timedelta(minutes=15)
# 오래된 시도는 다음 확인 때 함께 지운다 (별도 배치 없이 테이블이 무한히 커지지 않게).
RETENTION = timedelta(days=1)


def client_key(request: Request) -> str:
    """요청 클라이언트 식별자. 로그인 전이라 사용자로 묶을 수 없어 IP 를 쓴다."""
    return request.client.host if request.client is not None else "unknown"


def failed_attempts(db: Session, key: str, now: datetime) -> int:
    return (
        db.scalar(
            sa.select(sa.func.count())
            .select_from(RecoveryCodeAttempt)
            .where(RecoveryCodeAttempt.client_key == key, RecoveryCodeAttempt.created_at >= now - WINDOW)
        )
        or 0
    )


def is_blocked(db: Session, key: str, now: datetime) -> bool:
    return failed_attempts(db, key, now) >= MAX_ATTEMPTS


def record_failure(db: Session, key: str, now: datetime) -> None:
    db.execute(sa.delete(RecoveryCodeAttempt).where(RecoveryCodeAttempt.created_at < now - RETENTION))
    db.add(RecoveryCodeAttempt(client_key=key))
    db.flush()
