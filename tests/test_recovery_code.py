"""복구 코드로 기기 옮기기 (migration 0011).

확인: 코드 원문은 저장하지 않음(sha256) / 다시 만들면 예전 코드 무효 / 새 기기에서 같은 냉장고 /
예전 기기 토큰 무효 + 예전 키로 다시 연결하면 빈 새 계정 / 입력 오타(하이픈·소문자·O/I/L) 허용 /
틀린 코드·삭제된 계정은 같은 404 / 형식 검사.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime, timedelta

import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import RECOVERY_ALPHABET, new_recovery_code, normalize_recovery_code
from app.models import RecoveryCodeAttempt, User
from app.services.recovery_limit import MAX_ATTEMPTS


def new_key() -> str:
    return secrets.token_urlsafe(32)


def device_headers(api: TestClient, key: str) -> dict[str, str]:
    response = api.post("/auth/device", json={"device_key": key})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def make_code(api: TestClient, headers: dict[str, str]) -> str:
    response = api.post("/auth/recovery-code", headers=headers)
    assert response.status_code == 201, response.text
    return response.json()["recovery_code"]


def item_names(api: TestClient, headers: dict[str, str]) -> list[str]:
    response = api.get("/inventory", headers=headers)
    assert response.status_code == 200, response.text
    return [i["custom_name"] for i in response.json()]


def test_code_format_and_normalize() -> None:
    code = new_recovery_code()
    groups = code.split("-")
    assert [len(g) for g in groups] == [4, 4, 4, 4]
    assert all(ch in RECOVERY_ALPHABET for ch in "".join(groups))
    raw = "".join(groups)
    assert normalize_recovery_code(code) == raw
    assert normalize_recovery_code(f"  {raw.lower()} ") == raw
    assert normalize_recovery_code("0O1I-L000-0000-0000") == "0011100000000000"  # O→0, I·L→1
    assert normalize_recovery_code("ABCD-EFGH") is None  # 길이
    assert normalize_recovery_code("UUUU-UUUU-UUUU-UUUU") is None  # 없는 글자


def test_status_and_hash_only(api: TestClient, db: Session) -> None:
    key = new_key()
    headers = device_headers(api, key)
    assert api.get("/auth/recovery-code", headers=headers).json() == {"exists": False, "created_at": None}
    code = make_code(api, headers)
    status = api.get("/auth/recovery-code", headers=headers).json()
    assert status["exists"] is True and status["created_at"] is not None

    user = db.scalar(sa.select(User).where(User.device_key_hash == hashlib.sha256(key.encode()).hexdigest()))
    assert user is not None
    raw = normalize_recovery_code(code)
    assert raw is not None
    assert user.recovery_code_hash == hashlib.sha256(raw.encode()).hexdigest()
    assert raw not in user.recovery_code_hash and code not in user.recovery_code_hash


def test_requires_auth(api: TestClient) -> None:
    assert api.post("/auth/recovery-code").status_code == 401
    assert api.get("/auth/recovery-code").status_code == 401


def test_recover_moves_account_to_new_device(api: TestClient) -> None:
    old_key = new_key()
    old = device_headers(api, old_key)
    assert api.post("/inventory", json={"custom_name": "두부"}, headers=old).status_code == 201
    code = make_code(api, old)

    # 새 폰: 앱이 켜지며 빈 자동 계정이 생긴 상태에서 복구 코드를 입력한다 (새 기기 키와 함께)
    fresh = device_headers(api, new_key())
    assert item_names(api, fresh) == []
    moved_key = new_key()
    response = api.post("/auth/recover", json={"recovery_code": code.lower(), "device_key": moved_key})
    assert response.status_code == 200, response.text
    moved = {"Authorization": f"Bearer {response.json()['access_token']}"}
    assert item_names(api, moved) == ["두부"]
    # 이후 새 기기 키로 다시 연결해도 같은 냉장고
    assert item_names(api, device_headers(api, moved_key)) == ["두부"]

    # 예전 기기: 기존 토큰 무효, 예전 키로 다시 연결하면 빈 새 계정
    assert api.get("/inventory", headers=old).status_code == 401
    assert item_names(api, device_headers(api, old_key)) == []

    # 복구 코드는 그대로 유효 (다시 옮길 수 있다)
    again = api.post("/auth/recover", json={"recovery_code": code, "device_key": new_key()})
    assert again.status_code == 200


def test_regenerate_invalidates_old_code(api: TestClient) -> None:
    headers = device_headers(api, new_key())
    first = make_code(api, headers)
    second = make_code(api, headers)
    assert first != second
    assert api.post("/auth/recover", json={"recovery_code": first, "device_key": new_key()}).status_code == 404
    assert api.post("/auth/recover", json={"recovery_code": second, "device_key": new_key()}).status_code == 200


def test_wrong_or_deleted_is_same_404(api: TestClient, db: Session) -> None:
    key = new_key()
    headers = device_headers(api, key)
    code = make_code(api, headers)
    wrong = api.post("/auth/recover", json={"recovery_code": "0000-0000-0000-0000", "device_key": new_key()})
    bad_format = api.post("/auth/recover", json={"recovery_code": "UUUU-UUUU-UUUU-UUUU", "device_key": new_key()})
    user = db.scalar(sa.select(User).where(User.device_key_hash == hashlib.sha256(key.encode()).hexdigest()))
    assert user is not None
    user.deleted_at = datetime.now(UTC)
    db.flush()
    deleted = api.post("/auth/recover", json={"recovery_code": code, "device_key": new_key()})
    assert wrong.status_code == bad_format.status_code == deleted.status_code == 404
    assert wrong.json() == deleted.json()


def test_device_key_in_use_is_409(api: TestClient) -> None:
    code = make_code(api, device_headers(api, new_key()))
    taken = new_key()
    device_headers(api, taken)  # 다른 계정이 쓰는 키
    assert api.post("/auth/recover", json={"recovery_code": code, "device_key": taken}).status_code == 409


def test_request_validation(api: TestClient) -> None:
    assert api.post("/auth/recover", json={"recovery_code": "short", "device_key": new_key()}).status_code == 422
    assert api.post("/auth/recover", json={"recovery_code": "0000-0000-0000-0000", "device_key": "x"}).status_code == 422


# --- brute-force 제한 (§8-2, 2026-10-02) ---

def _wrong_attempt(api: TestClient) -> "object":
    return api.post("/auth/recover", json={"recovery_code": "0000-0000-0000-0000", "device_key": new_key()})


def test_blocked_after_max_failed_attempts(api: TestClient) -> None:
    for _ in range(MAX_ATTEMPTS):
        assert _wrong_attempt(api).status_code == 404
    blocked = _wrong_attempt(api)
    assert blocked.status_code == 429
    assert "너무 많아요" in blocked.json()["detail"]


def test_blocked_even_with_correct_code(api: TestClient) -> None:
    """한도를 넘으면 코드가 맞아도 막힌다 (코드 자체가 맞는지 먼저 보지 않는다)."""
    code = make_code(api, device_headers(api, new_key()))
    for _ in range(MAX_ATTEMPTS):
        assert _wrong_attempt(api).status_code == 404
    response = api.post("/auth/recover", json={"recovery_code": code, "device_key": new_key()})
    assert response.status_code == 429


def test_successful_redeem_not_blocked_by_other_clients_failures(api: TestClient, db: Session) -> None:
    """다른 클라이언트(IP)의 실패 기록은 이 클라이언트를 막지 않는다."""
    now = datetime.now(UTC)
    for _ in range(MAX_ATTEMPTS + 3):
        db.add(RecoveryCodeAttempt(client_key="203.0.113.1", created_at=now))
    db.flush()

    code = make_code(api, device_headers(api, new_key()))
    response = api.post("/auth/recover", json={"recovery_code": code, "device_key": new_key()})
    assert response.status_code == 200, response.text


def test_successful_redeem_does_not_count_as_failure(api: TestClient) -> None:
    """성공한 시도는 기록되지 않는다 — 세였다면 아래 MAX_ATTEMPTS-1 번째 틀린 시도에서 이미 막혔을 것이다."""
    code = make_code(api, device_headers(api, new_key()))
    assert api.post("/auth/recover", json={"recovery_code": code, "device_key": new_key()}).status_code == 200
    for _ in range(MAX_ATTEMPTS - 1):
        assert _wrong_attempt(api).status_code == 404  # 성공이 안 세였으므로 아직 안 막힘
    assert _wrong_attempt(api).status_code == 404  # 틀린 시도 MAX_ATTEMPTS 번째도 통과(세는 중)
    assert _wrong_attempt(api).status_code == 429  # MAX_ATTEMPTS 번째 실패 이후에야 막힘


def test_device_key_conflict_does_not_count_as_failure(api: TestClient) -> None:
    """코드는 맞았는데 새 기기 키가 이미 쓰이는 409 는 brute-force 실패로 세지 않는다."""
    code = make_code(api, device_headers(api, new_key()))
    taken = new_key()
    device_headers(api, taken)
    for _ in range(MAX_ATTEMPTS - 1):
        assert api.post("/auth/recover", json={"recovery_code": code, "device_key": taken}).status_code == 409
    # 아직 한도(MAX_ATTEMPTS)에 안 걸려 있어야 한다 — 틀린 코드 한 번 더 시도해도 404
    assert _wrong_attempt(api).status_code == 404


def test_attempt_rows_do_not_store_raw_code(api: TestClient, db: Session) -> None:
    code = make_code(api, device_headers(api, new_key()))
    assert _wrong_attempt(api).status_code == 404
    rows = db.scalars(sa.select(RecoveryCodeAttempt)).all()
    assert len(rows) == 1
    raw = normalize_recovery_code(code)
    assert raw is not None
    for row in rows:
        assert raw not in row.client_key
        assert "0000" not in row.client_key  # 시도한(틀린) 코드도 안 남는다


def test_old_attempts_are_not_blocked_forever(api: TestClient, db: Session) -> None:
    """15분이 지난 실패는 한도에 안 들어간다."""
    old = datetime.now(UTC) - timedelta(minutes=16)
    for _ in range(MAX_ATTEMPTS):
        db.add(RecoveryCodeAttempt(client_key="testclient", created_at=old))
    db.flush()
    assert _wrong_attempt(api).status_code == 404  # 오래된 기록은 안 세므로 아직 안 막힘
