"""참가격(한국소비자원 생필품 가격 정보) CSV → ingredient_prices (.venv, 무료·키 없음).

    .venv/bin/python scripts/import_prices_kca.py data/prices/kca_prices_20260828.csv

파일: 공공데이터포털 '한국소비자원_생필품 가격 정보' 파일데이터 (이용허락범위 제한 없음, 월간 갱신,
      https://www.data.go.kr/data/15083256/fileData.do). 인코딩 cp949, 컬럼 상품명·조사일·판매가격·판매업소·….
재료마다 app/services/price_map.py 에 적힌 상품별 매장 가격 중간값을 구해 가장 싼 ~ 비싼 범위를 저장한다
(모든 매장 가격을 한데 모은 중간값은 매장이 많은 고가 상품으로 쏠려서 쓰지 않는다).
표에 적힌 상품이 파일에 없으면(이름 변경·단종) 그 재료는 건너뛰고 보고한다 (조용히 틀린 값을 넣지 않는다).
"""

from __future__ import annotations

import csv
import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sqlalchemy.dialects.postgresql import insert  # noqa: E402

from app.db.session import SessionLocal  # noqa: E402
from app.models import IngredientPrice  # noqa: E402
from app.services.price_map import PRICE_MAP  # noqa: E402

SOURCE = "한국소비자원 참가격 생필품 가격 정보"


def main() -> None:
    path = Path(sys.argv[1])
    prices: dict[str, list[int]] = defaultdict(list)
    months: Counter[str] = Counter()
    with path.open(encoding="cp949", errors="strict", newline="") as f:
        for row in csv.DictReader(f):
            try:
                price = int(row["판매가격"])
            except ValueError:
                continue
            if price > 0:
                prices[row["상품명"].strip()].append(price)
                months[row["조사일"][:7]] += 1
    survey_month = months.most_common(1)[0][0]

    values, missing_products, skipped = [], {}, []
    for key, (unit, products) in PRICE_MAP.items():
        absent = [p for p in products if p not in prices]
        if absent:
            missing_products[key] = absent
        medians = [statistics.median(prices[p]) for p in products if p in prices]
        if not medians:
            skipped.append(key)
            continue
        values.append({
            "key": key, "unit": unit,
            "price_low": int(round(min(medians), -1)), "price_high": int(round(max(medians), -1)),
            "products": [p for p in products if p in prices],
            "observations": sum(len(prices[p]) for p in products if p in prices),
            "survey_month": survey_month, "source": SOURCE,
        })

    with SessionLocal() as db:
        for v in values:
            stmt = insert(IngredientPrice).values(**v)
            db.execute(stmt.on_conflict_do_update(
                index_elements=["key"],
                set_={k: stmt.excluded[k] for k in ("unit", "price_low", "price_high", "products", "observations",
                                             "survey_month", "source")},
            ))
        db.commit()
    print(json.dumps({
        "file": str(path), "months": dict(months), "upserted": len(values), "skipped": skipped,
        "missing_products": missing_products,
        "prices": {v["key"]: f'{v["unit"]} {v["price_low"]}~{v["price_high"]}원 (n={v["observations"]})' for v in values},
    }, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
