"""밥경찰 자체 제작 레시피(data/own_recipes/*.json) → recipes 테이블 (source=OWN).

    .venv/bin/python scripts/import_recipes_own.py            # data/own_recipes/*.json 전부
    .venv/bin/python scripts/import_recipes_own.py <파일...>   # 지정한 파일만

입력 스키마(배열, 코디네이터 작성):
    {"id": "own-easy-001", "name": "계란볶음밥", "servings": 1, "minutes": 10,
     "ingredients": [{"name": "밥", "amount": "1공기"}, ...],
     "steps": ["...", "..."], "tip": "optional string"}

- external_id = "id" 필드. 같은 (source, external_id) 는 upsert(재실행해도 안전, idempotent).
- 재료는 식약처(COOKRCP01) 레시피와 같은 app.services.recipes.build_ingredients 를 거쳐
  {name, key, pantry, amount} 구조로 저장한다 — 냉장고 매칭·기본 양념 제외·조금 쓰는 양념
  판단(app.services.recipes.is_optional_missing)·가격 조회가 전부 그대로 동작한다.
- 분류 칩은 app.services.recipe_tags.recipe_tags(name, None, None) — 요리 종류(RCP_PAT2)·
  조리법(RCP_WAY2) 정보가 없어 이름 규칙만 적용된다. '쉬운 요리' 칩은 다른 레시피와 같이
  조회 시점에 재료 수·조리 단계 수로 계산한다(app.services.recipes.is_easy, 저장 안 함).
- servings·minutes·tip 은 recipes 테이블에 저장하는 컬럼이 없어 지금은 가져오지 않는다
  (화면에 노출하려면 모델·스키마에 먼저 컬럼을 추가해야 한다 — 코디네이터 확인 필요).
- image_url·url(유튜브 전용) 은 OWN 레시피에 해당 없음 → None.
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sqlalchemy.dialects.postgresql import insert  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.core.enums import RecipeSource  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.models import Recipe  # noqa: E402
from app.services.recipe_tags import recipe_tags  # noqa: E402
from app.services.recipes import build_ingredients  # noqa: E402

DEFAULT_DIR = ROOT / "data/own_recipes"


def to_row(item: dict, fetched_at: datetime) -> dict | None:
    name = item["name"].strip()
    pairs = [(ing["name"], ing.get("amount", "")) for ing in item["ingredients"]]
    ingredients = build_ingredients(pairs)
    if not ingredients:
        return None
    return {
        "source": RecipeSource.OWN,
        "external_id": str(item["id"]),
        "name": name,
        "category": None,
        "image_url": None,
        "ingredients": ingredients,
        "steps": list(item.get("steps") or []) or None,
        "tags": recipe_tags(name, None, None),
        "channel_title": None,
        "fetched_at": fetched_at,
    }


def import_items(items: list[dict], db: Session, fetched_at: datetime | None = None) -> dict:
    """레시피 목록을 주어진 세션으로 upsert (commit 은 호출자 책임 — 테스트가 같은 트랜잭션에서 검증할 수 있게).

    source·external_id 가 같으면 덮어쓴다(idempotent). 재료를 하나도 못 뽑으면 건너뛴다.
    """
    fetched_at = fetched_at or datetime.now(UTC)
    values = [v for v in (to_row(item, fetched_at) for item in items) if v is not None]
    for v in values:
        stmt = insert(Recipe).values(**v)
        db.execute(stmt.on_conflict_do_update(
            constraint="uq_recipes_source_external_id",
            set_={k: stmt.excluded[k] for k in ("name", "category", "image_url", "ingredients", "steps", "tags", "fetched_at")},
        ))
    per = [len(v["ingredients"]) for v in values]
    return {
        "upserted": len(values),
        "skipped_no_ingredients": len(items) - len(values),
        "ingredients_mean": round(sum(per) / len(per), 1) if per else 0,
    }


def main() -> None:
    args = sys.argv[1:]
    paths = [Path(a) for a in args] if args else sorted(DEFAULT_DIR.glob("*.json"))
    if not paths:
        raise SystemExit(f"{DEFAULT_DIR} 에 json 파일이 없습니다.")

    items: list[dict] = []
    for path in paths:
        items += json.loads(path.read_text(encoding="utf-8"))

    with SessionLocal() as db:
        result = import_items(items, db)
        db.commit()
    print(json.dumps({"files": [str(p) for p in paths], **result}, ensure_ascii=False))


if __name__ == "__main__":
    main()
