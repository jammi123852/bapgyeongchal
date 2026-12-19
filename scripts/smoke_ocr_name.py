"""A단계 스모크: 포장 사진 → 이름 후보 (ocr_service /name 과 같은 코드 경로, 서버 없이 직접 호출).

입력: ExpDate Products-Real **train** 이미지 무작위 5장 (seed 20261002). evaluation 은 쓰지 않는다 (§2-2).
출력: outputs/ocr_name_smoke/result.json (사진별 후보·줄 수·시간). CPU 전용.
실행: .venv-ocr/bin/python scripts/smoke_ocr_name.py
"""

from __future__ import annotations

import json
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ocr_service.server import decode_image, get_name_engine, read_lines_with_size, shrink  # noqa: E402
from app.services.name_candidates import name_candidates  # noqa: E402

IMAGES = ROOT / "data/expdate/Products-Real/train/images"
OUT = ROOT / "outputs/ocr_name_smoke" / f"result_{__import__('os').environ.get('OCR_NAME_REC_MODEL', 'korean_PP-OCRv5_mobile_rec')}.json"


def main() -> None:
    files = sorted(p for p in IMAGES.iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png"})
    picked = random.Random(20261002).sample(files, 5)
    engine = get_name_engine()
    rows = []
    for path in picked:
        started = time.perf_counter()
        lines = read_lines_with_size(engine, shrink(decode_image(path.read_bytes())))
        rows.append({
            "image": path.name,
            "seconds": round(time.perf_counter() - started, 2),
            "n_lines": len(lines),
            "candidates": name_candidates(lines),
            "top_lines_by_height": [l.text for l in sorted(lines, key=lambda l: -l.height)[:8]],
            "has_height": any(l.height > 0 for l in lines),
        })
        print(json.dumps(rows[-1], ensure_ascii=False), flush=True)
    OUT.write_text(json.dumps({"seed": 20261002, "split": "train", "rows": rows}, ensure_ascii=False, indent=2), encoding="utf-8")
    print("DONE", OUT, flush=True)


if __name__ == "__main__":
    main()
