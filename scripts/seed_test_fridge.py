"""개발 DB 테스트용 냉장고 채우기 — 기능을 한 번에 다 눌러볼 수 있게 가상 재료를 넣는다.

    .venv/bin/python scripts/seed_test_fridge.py                 # 가장 최근에 만든 기기 계정
    .venv/bin/python scripts/seed_test_fridge.py --user <UUID>   # 지정 계정
    .venv/bin/python scripts/seed_test_fridge.py --user <UUID> --replace  # 기존 재고를 지우고(soft delete) 다시 채움

- 앱의 '예시 재료로 채워 보기'(app/services/demo.py, 12개)는 그대로 두고, 이 스크립트는 개발 확인용으로
  기한 지남·오늘까지·임박·여유·기한 모름·보관 위치 안 고름·반쯤 씀·개수·먹음/버림 기록까지 넣는다.
- 기한은 '오늘(계정 시간대) 기준 며칠' 로 넣어 언제 실행해도 같은 모양이 된다.
- users.demo_seeded_at 을 남겨 실사용 기록 요약(app/services/usage_summary.py)에서 빠지게 한다.
- 재고가 있는 계정은 --replace 없이는 건드리지 않는다.
"""

from __future__ import annotations

import argparse
import sys
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import sqlalchemy as sa  # noqa: E402

from app.core.enums import ExpirySource, InventoryStatus, StorageType  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.models import InventoryItem, User  # noqa: E402
from app.services.inventory import apply_changes, create_item, soft_delete_item  # noqa: E402

F, Z, P = StorageType.FRIDGE, StorageType.FREEZER, StorageType.PANTRY

# (이름, 오늘부터 며칠 / None=기한 모름, 보관 위치 / None=안 고름, 남은 비율, 개수, 단위, 개봉일(며칠 전))
ITEMS: tuple[tuple, ...] = (
    # 기한 지남
    ("요거트", -2, F, None, None, None, None),
    ("상추", -1, F, None, None, None, None),
    # 오늘까지
    ("두부", 0, F, "0.5", None, None, 1),
    # 임박 1~3일
    ("콩나물", 1, F, None, None, None, None),
    ("우유", 1, F, "0.5", None, None, 2),
    ("돼지고기", 2, F, None, "300", "g", None),
    ("식빵", 2, P, None, None, None, None),
    ("버섯", 3, F, None, None, None, None),
    # 4~7일
    ("애호박", 4, F, None, None, None, None),
    ("어묵", 5, F, None, None, None, None),
    ("대파", 6, F, None, None, None, None),
    ("양파", 7, F, None, "3", "개", None),
    # 여유
    ("계란", 12, F, None, "10", "개", None),
    ("치즈", 20, F, None, None, None, None),
    ("김치", 30, F, "0.7", None, None, 10),
    # 냉동
    ("만두", 90, Z, None, None, None, None),
    ("냉동새우", 60, Z, None, None, None, None),
    # 실온·기한 모름·보관 안 고름
    ("감자", None, P, None, "4", "개", None),
    ("참치캔", 400, P, None, "2", "개", None),
    ("라면", 120, P, None, None, None, None),
    ("마늘", None, None, None, None, None, None),
)
# 먹음/버림 기록(먹은 것·성적표 확인용): (이름, 기한 며칠, 보관, 바꿀 상태)
HISTORY: tuple[tuple, ...] = (
    ("바나나", -1, P, InventoryStatus.CONSUMED),
    ("시금치", -3, F, InventoryStatus.DISCARDED),
    ("닭가슴살", 1, F, InventoryStatus.CONSUMED),
)


def pick_user(db, user_id: str | None) -> User:
    if user_id:
        user = db.get(User, uuid.UUID(user_id))
    else:
        user = db.scalar(sa.select(User).where(User.email.is_(None), User.deleted_at.is_(None))
                         .order_by(User.created_at.desc()).limit(1))
    if user is None:
        sys.exit("계정을 찾지 못했어요. 앱을 한 번 열어 계정을 만든 뒤 다시 실행하세요.")
    return user


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--user", help="users.id (없으면 가장 최근 기기 계정)")
    ap.add_argument("--replace", action="store_true", help="기존 재고를 soft delete 후 채움")
    args = ap.parse_args()
    if args.replace and not args.user:
        ap.error('--replace 는 --user 와 함께만 쓸 수 있어요 (다른 계정 재고 삭제 방지)')

    with SessionLocal() as db:
        user = pick_user(db, args.user)
        existing = db.scalars(sa.select(InventoryItem).where(
            InventoryItem.user_id == user.id, InventoryItem.deleted_at.is_(None))).all()
        if existing and not args.replace:
            sys.exit(f"계정 {user.id} 에 재고 {len(existing)}개가 있어요. 지우고 다시 채우려면 --replace")
        for item in existing:
            soft_delete_item(db, item)

        today: date = datetime.now(UTC).astimezone(ZoneInfo(user.timezone)).date()

        def day(n):
            return None if n is None else today + timedelta(days=n)

        for name, d, storage, ratio, qty, unit, opened in ITEMS:
            item = create_item(db, user, {
                "custom_name": name, "expiry_date": day(d), "expiry_source": ExpirySource.MANUAL,
                "storage_type": storage,
                "quantity": Decimal(qty) if qty else None, "quantity_unit": unit,
                "opened_date": None if opened is None else today - timedelta(days=opened),
            })
            if ratio:
                apply_changes(db, item, {"remaining_ratio": Decimal(ratio)})
        for name, d, storage, status in HISTORY:
            item = create_item(db, user, {
                "custom_name": name, "expiry_date": day(d), "expiry_source": ExpirySource.MANUAL,
                "storage_type": storage,
            })
            apply_changes(db, item, {"status": status, "remaining_ratio": Decimal("0")})

        user.demo_seeded_at = user.demo_seeded_at or datetime.now(UTC)
        db.commit()
        print(f"계정 {user.id}: 재고 {len(ITEMS)}개 + 먹음/버림 기록 {len(HISTORY)}개 넣음"
              f" (기존 {len(existing)}개 지움, 기준일 {today})")


if __name__ == "__main__":
    main()
