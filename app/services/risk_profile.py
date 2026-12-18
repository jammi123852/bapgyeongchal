"""밥경찰 개인 위험 프로필 + 먹기 전 경고.

프로필: 지금까지의 불편감 기록마다 원인 후보 TOP3 의 특징(종류·매움/기름짐·체크한 특징)을 모아,
여러 번 반복된 특징을 보여준다. "음식 불내증" 같은 진단 표현을 쓰지 않는다 — '반복해서 후보에 올랐어요' 까지.
먹기 전 경고: 알레르기 재료 / 반복된 특징 / 최근 3일 안 불편감(회복 중)일 때 자극적인 음식.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.models import SymptomLog, User
from app.services.food_knowledge import ALLERGENS, IRRITANTS, allergens_in, irritants_in
from app.services.symptom_check import TOP_N, categories_of, check

REPEAT_MIN = 2
RECOVERY_DAYS = 3


@dataclass(frozen=True)
class ProfileItem:
    label: str
    count: int  # 이 특징이 원인 후보 TOP3 에 든 불편감 기록 수
    total: int  # 전체 불편감 기록 수


def profile(db: Session, user: User) -> list[ProfileItem]:
    logs = list(db.scalars(sa.select(SymptomLog).where(SymptomLog.user_id == user.id)))
    counts: dict[str, int] = {}
    for log in logs:
        labels: set[str] = set()
        for s in check(db, user, log).suspects[:TOP_N]:
            for r in s.reasons:
                if r.code.startswith("category:"):
                    labels.add(r.code.split(":", 1)[1])
                elif r.code.startswith("irritant:"):
                    labels.add(IRRITANTS[r.code.split(":", 1)[1]][0])
        for label in labels:
            counts[label] = counts.get(label, 0) + 1
    items = [ProfileItem(label, n, len(logs)) for label, n in counts.items()]
    return sorted(items, key=lambda i: (-i.count, i.label))


def food_labels(name: str, ingredients: list[str] | None = None, features: list[str] | None = None) -> set[str]:
    text = " ".join([name, *(ingredients or [])])
    labels = set(categories_of(text))
    labels |= {IRRITANTS[c][0] for c in irritants_in(text)}
    labels |= {IRRITANTS[f][0] for f in (features or []) if f in IRRITANTS}
    return labels


def warnings_for(db: Session, user: User, name: str, ingredients: list[str] | None = None,
                 features: list[str] | None = None, now: datetime | None = None) -> list[dict[str, str]]:
    """[{code, text}] 고정 문구. 불편감 기록 동의가 없으면 알레르기 경고만."""
    now = now or datetime.now(UTC)
    text = " ".join([name, *(ingredients or [])])
    out: list[dict[str, str]] = []
    for code in allergens_in(text):
        if code in set(user.allergens or []):
            out.append({"code": f"allergy:{code}",
                        "text": f"알레르기로 고른 재료({ALLERGENS[code][0]})가 들어 있을 수 있어요. 성분을 확인하세요."})
    if user.symptom_consent_at is None:
        return out
    labels = food_labels(name, ingredients, features)
    repeated = {p.label: p for p in profile(db, user) if p.count >= REPEAT_MIN}
    for label in sorted(labels & set(repeated)):
        p = repeated[label]
        out.append({"code": f"profile:{label}",
                    "text": f"지난 불편감 기록 {p.total}번 중 {p.count}번, {label}이 원인 후보에 올랐어요."})
    latest = db.scalar(sa.select(sa.func.max(SymptomLog.occurred_at)).where(SymptomLog.user_id == user.id))
    irritating = labels & {v[0] for v in IRRITANTS.values()}
    if latest is not None and now - latest <= timedelta(days=RECOVERY_DAYS) and (irritating or labels & set(repeated)):
        out.append({"code": "recovery",
                    "text": "최근 3일 안에 불편감 기록이 있어요. 회복 중에는 맵고 기름지거나 자극적인 음식은 피하는 편이 좋아요."})
    return out
