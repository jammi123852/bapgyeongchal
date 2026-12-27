"""공개 데모(정적 웹)용 데이터 내보내기 → mobile/src/demo/demo-data.json

    .venv/bin/python scripts/export_demo_data.py

담는 것: 밥경찰 자체 레시피(data/own_recipes, 팀 작성)와 재료 키·기본 양념 여부·빼도 되는 양념·사는 개수 안내,
재료 이름 정규화 표(동의어·앞 수식어), 분류 칩 목록, 알레르기 항목.
담지 않는 것: 식약처 레시피·참가격 가격(공개 재배포 조건 미확인), 사용자 데이터. DB 없이 동작한다.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.services.buy_units import buy_hint_for  # noqa: E402
from app.services.food_knowledge import ALLERGENS  # noqa: E402
from app.services.ingredients import MODIFIERS, PANTRY, SYNONYMS  # noqa: E402
from app.services.recipe_tags import STYLES, recipe_tags  # noqa: E402
from app.services.recipes import EASY_MAX_INGREDIENTS, EASY_MAX_STEPS, build_ingredients, is_optional_missing  # noqa: E402

OUT = ROOT / "mobile" / "src" / "demo" / "demo-data.json"


def main() -> None:
    own = json.loads((ROOT / "data" / "own_recipes" / "easy_v1.json").read_text(encoding="utf-8"))
    recipes = []
    for item in own:
        ingredients = build_ingredients([(i["name"], i.get("amount", "")) for i in item["ingredients"]])
        for ing in ingredients:
            ing["optional"] = is_optional_missing(ing["key"], ing["amount"])
            ing["buy_hint"] = buy_hint_for(ing["key"], ing["amount"])
        recipes.append({
            "id": item["id"], "name": item["name"], "steps": item["steps"], "ingredients": ingredients,
            "tags": recipe_tags(item["name"], None, None),
            "easy": len(ingredients) <= EASY_MAX_INGREDIENTS and len(item["steps"]) <= EASY_MAX_STEPS,
        })
    data = {
        "note": "scripts/export_demo_data.py 로 만든 파일. 직접 고치지 말 것.",
        "recipes": recipes,
        "styles": list(STYLES),
        "pantry": sorted(PANTRY),
        "synonyms": SYNONYMS,
        "modifiers": list(MODIFIERS),
        "allergens": [{"code": code, "label": label, "words": list(words)} for code, (label, words) in ALLERGENS.items()],
    }
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({"out": str(OUT.relative_to(ROOT)), "recipes": len(recipes), "styles": len(STYLES),
                      "bytes": OUT.stat().st_size}, ensure_ascii=False))


if __name__ == "__main__":
    main()
