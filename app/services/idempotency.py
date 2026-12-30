"""같은 요청 중복 저장 방지 (M1.4). 앱은 저장 버튼을 누를 때마다 키 하나를 만들고, 네트워크 실패 뒤 다시 보낼 때 같은 키를 쓴다.

- 키가 없으면(예전 앱) 예전처럼 처리한다.
- 같은 키가 이미 처리됐으면 아무것도 저장하지 않고 처음 응답을 그대로 돌려준다(replayed=True).
- 동시에 같은 키가 두 번 오면 unique 제약(user_id, key)으로 하나만 통과한다 — 키 행을 작업보다 먼저 넣고(flush),
  늦게 온 요청은 IntegrityError 후 rollback 하고 먼저 처리된 응답을 돌려준다.
"""

from __future__ import annotations

import sqlalchemy as sa
from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import RequestKey, User


class Claim:
    def __init__(self, row: RequestKey | None, replay: dict | None):
        self.row, self.replay = row, replay

    def done(self, response: dict) -> dict:
        if self.row is not None:
            self.row.response = response
        return response


def claim(db: Session, user: User, key: str | None, route: str) -> Claim:
    if not key:
        return Claim(None, None)
    if len(key) > 80:
        raise HTTPException(status_code=422, detail="요청 키가 너무 길어요.")

    def _existing() -> Claim:
        row = db.scalar(sa.select(RequestKey).where(RequestKey.user_id == user.id, RequestKey.key == key))
        if row.route != route:
            raise HTTPException(status_code=409, detail="다른 기록에 쓴 요청 키예요.")
        return Claim(None, {**(row.response or {}), "replayed": True})

    if db.scalar(sa.select(sa.func.count()).select_from(RequestKey).where(RequestKey.user_id == user.id,
                                                                          RequestKey.key == key)):
        return _existing()
    row = RequestKey(user_id=user.id, key=key, route=route)
    db.add(row)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        return _existing()
    return Claim(row, None)
