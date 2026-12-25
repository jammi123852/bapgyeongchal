"""실사용 기록 요약 표 출력 (읽기 전용, DB 에 쓰지 않는다).

    .venv/bin/python scripts/usage_summary.py                       # 전체 기간
    .venv/bin/python scripts/usage_summary.py --since 2026-11-13    # 그날 0시(한국 시간)부터
    .venv/bin/python scripts/usage_summary.py --since 2026-11-13 --until 2026-11-24 --out 요약.md

예시 냉장고를 채운 계정은 빠진다. 건수·비율만 나오고 음식 이름·기기 정보는 나오지 않는다.
개발 DB 에는 자동 시험으로 만든 계정이 섞여 있으니, 실사용 기간을 --since 로 잘라서 쓴다.
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.db.session import SessionLocal  # noqa: E402
from app.services.usage_summary import summarize, to_markdown  # noqa: E402

SEOUL = ZoneInfo("Asia/Seoul")


def _day(value: str | None) -> datetime | None:
    return None if value is None else datetime.combine(datetime.strptime(value, "%Y-%m-%d").date(), time.min, SEOUL)


def main() -> None:
    parser = argparse.ArgumentParser(description="실사용 기록 요약 표")
    parser.add_argument("--since", help="YYYY-MM-DD (이 날 0시부터, 한국 시간)")
    parser.add_argument("--until", help="YYYY-MM-DD (이 날 0시 전까지, 한국 시간)")
    parser.add_argument("--out", help="표를 저장할 파일 (없으면 화면에만 출력)")
    args = parser.parse_args()
    with SessionLocal() as db:
        summary = summarize(db, _day(args.since), _day(args.until))
        db.rollback()
    period = f"{args.since or '처음'} ~ {args.until or '지금'}"
    text = to_markdown(summary, period)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    print(text, end="")


if __name__ == "__main__":
    main()
