"""B단계: 음식 사진 → 무슨 요리인지, 학습 없이(zero-shot) 얼마나 맞히나 (SigLIP2, CPU).

질문: 공개 가중치 SigLIP2 를 학습 없이 쓰면, 한국 요리 사진에서 요리 이름 후보 5개 안에 정답이 드는가?
데이터: 식약처 COOKRCP01 레시피 대표 사진 (data/recipes/foodsafety_*.json 의 ATT_FILE_NO_MAIN, 요리 이름 = 정답).
        내부 시험용으로만 내려받는다 (앱에 넣지 않음). seed 20261002 로 200장.
평가 (정답 후보 공간을 두 가지로):
  A. 전체 요리 이름 1,152 개 중 top-1 / top-5  (실제보다 어려움: 비슷한 이름의 변형 요리가 많다)
  B. 분류 칩 12종(국·탕·찌개, 조림 …) 중 top-1 / top-3  (분류가 하나뿐인 요리만)
주의: 식약처 사진은 연출된 깔끔한 사진이라 사용자 폰 사진보다 쉬울 수 있다 → 실제 정확도의 상한 쪽 추정.
출력: outputs/food_zeroshot/{predictions.csv, summary.json}
실행: CUDA_VISIBLE_DEVICES= .venv-det/bin/python scripts/eval_food_zeroshot.py
"""

from __future__ import annotations

import csv
import io
import json
import os
import random
import sys
import time
import urllib.request
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "4")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import torch  # noqa: E402
from PIL import Image  # noqa: E402
from transformers import AutoModel, AutoProcessor  # noqa: E402

from app.services.recipe_tags import STYLES, recipe_tags  # noqa: E402

MODEL = os.environ.get("FOOD_MODEL", "google/siglip2-base-patch16-224")
SEED = 20261002
N = 200
IMG_DIR = ROOT / "data/food_zeroshot/images"
OUT = ROOT / "outputs/food_zeroshot"
PROMPT = "{}"  # SigLIP2 는 다국어 — 요리 이름 그대로 (프롬프트 비교는 하지 않는다: 결과를 보고 고르면 부풀림)

torch.set_num_threads(int(os.environ["OMP_NUM_THREADS"]))


def _vec(out) -> torch.Tensor:  # noqa: ANN001
    """transformers 5 는 get_*_features 가 출력 객체를 돌려준다 → pooler_output 을 쓴다."""
    return out.pooler_output if hasattr(out, "pooler_output") else out


def load_recipes() -> list[dict]:
    rows = []
    for name in ("foodsafety_1_1000.json", "foodsafety_1001_1156.json"):
        rows += json.loads((ROOT / "data/recipes" / name).read_text(encoding="utf-8"))["COOKRCP01"]["row"]
    out = []
    for r in rows:
        url = (r.get("ATT_FILE_NO_MAIN") or "").strip().replace("http://", "https://")
        name = r["RCP_NM"].strip()
        if url and name:
            out.append({"name": name, "url": url,
                        "tags": recipe_tags(name, r.get("RCP_PAT2") or None, r.get("RCP_WAY2") or None)})
    return out


def fetch(url: str, path: Path) -> Image.Image | None:
    if not path.exists():
        try:
            with urllib.request.urlopen(url, timeout=20) as resp:
                path.write_bytes(resp.read())
            time.sleep(0.2)  # 공공 서버에 부담 주지 않게
        except Exception as exc:  # noqa: BLE001
            print("fetch fail", url, exc, flush=True)
            return None
    try:
        return Image.open(io.BytesIO(path.read_bytes())).convert("RGB")
    except Exception as exc:  # noqa: BLE001
        print("decode fail", path.name, exc, flush=True)
        return None


@torch.no_grad()
def text_features(model, processor, texts: list[str]) -> torch.Tensor:
    feats = []
    for i in range(0, len(texts), 64):
        batch = processor(text=[PROMPT.format(t) for t in texts[i:i + 64]], padding="max_length", max_length=64,
                          truncation=True, return_tensors="pt")
        f = _vec(model.get_text_features(**batch))
        feats.append(torch.nn.functional.normalize(f, dim=-1))
    return torch.cat(feats)


@torch.no_grad()
def image_features(model, processor, image: Image.Image) -> torch.Tensor:
    f = _vec(model.get_image_features(**processor(images=image, return_tensors="pt")))
    return torch.nn.functional.normalize(f, dim=-1)[0]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    IMG_DIR.mkdir(parents=True, exist_ok=True)
    recipes = load_recipes()
    names = sorted({r["name"] for r in recipes})
    sample = random.Random(SEED).sample(recipes, N)
    print(f"recipes={len(recipes)} unique_names={len(names)} sample={len(sample)} model={MODEL}", flush=True)

    started = time.perf_counter()
    model = AutoModel.from_pretrained(MODEL).eval()
    processor = AutoProcessor.from_pretrained(MODEL)
    print(f"model loaded {time.perf_counter() - started:.1f}s", flush=True)
    name_feats = text_features(model, processor, names)
    style_feats = text_features(model, processor, list(STYLES))
    print(f"text features {time.perf_counter() - started:.1f}s", flush=True)

    rows = []
    for i, r in enumerate(sample):
        image = fetch(r["url"], IMG_DIR / f"{i:03d}.jpg")
        if image is None:
            rows.append({"idx": i, "name": r["name"], "status": "no_image"})
            continue
        t0 = time.perf_counter()
        f = image_features(model, processor, image)
        top5 = [names[j] for j in (name_feats @ f).topk(5).indices.tolist()]
        style_rank = [STYLES[j] for j in (style_feats @ f).topk(3).indices.tolist()]
        rows.append({
            "idx": i, "name": r["name"], "status": "ok", "seconds": round(time.perf_counter() - t0, 3),
            "top1_hit": top5[0] == r["name"], "top5_hit": r["name"] in top5, "top5": "|".join(top5),
            "single_style": r["tags"][0] if len(r["tags"]) == 1 else "",
            "style_top1_hit": len(r["tags"]) == 1 and style_rank[0] == r["tags"][0],
            "style_top3_hit": len(r["tags"]) == 1 and r["tags"][0] in style_rank, "style_top3": "|".join(style_rank),
        })
        if (i + 1) % 20 == 0:
            print(f"{i + 1}/{N}", flush=True)

    ok = [r for r in rows if r["status"] == "ok"]
    styled = [r for r in ok if r["single_style"]]

    def rate(xs: list[dict], key: str) -> float | None:
        return round(sum(bool(x[key]) for x in xs) / len(xs), 4) if xs else None

    summary = {
        "model": MODEL, "seed": SEED, "n_sampled": N, "n_ok": len(ok), "n_no_image": len(rows) - len(ok),
        "label_space_names": len(names),
        "A_name_top1": rate(ok, "top1_hit"), "A_name_top5": rate(ok, "top5_hit"),
        "B_n_single_style": len(styled), "B_style_top1": rate(styled, "style_top1_hit"),
        "B_style_top3": rate(styled, "style_top3_hit"),
        "image_seconds_mean": round(sum(r["seconds"] for r in ok) / len(ok), 3) if ok else None,
        "device": "cpu", "threads": torch.get_num_threads(),
        "caveat": "식약처 연출 사진 (사용자 폰 사진보다 쉬울 수 있음), 프롬프트 1종 고정, 결과 보고 설정 변경 안 함",
    }
    with (OUT / "predictions.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=sorted({k for r in rows for k in r}))
        writer.writeheader()
        writer.writerows(rows)
    (OUT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False), flush=True)
    print("DONE", flush=True)


if __name__ == "__main__":
    main()
