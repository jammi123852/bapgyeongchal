"""오픈소스 고지 화면용 라이선스 목록을 만든다 → mobile/src/licenses.json

- 앱(mobile): `npm ls --omit=dev --all --parseable` 로 받은 패키지마다 package.json 의 license 와
  LICENSE 파일 전문(같은 전문은 한 번만 저장)을 담는다. 앱에 함께 배포되므로 전문 고지가 필요하다.
- 서버(.venv 백엔드, .venv-ocr OCR 서버): 이름·버전·라이선스만 담는다(서버 내부 사용, 배포 안 함).
- 모델·가중치(YOLOX, PP-OCR)는 pip 메타데이터에 없어 MODELS 표로 직접 적는다.

다시 만들기 (네트워크 사용 없음):
  1) 앱 묶음에 실제로 들어가는 패키지만 고르려면 먼저 source map 을 만든다 (CPU 1~3분, 출력은 임시 폴더):
     cd mobile && npx expo export -p web --output-dir /tmp/x/web --source-maps
                && npx expo export -p ios --output-dir /tmp/x/ios --source-maps --no-bytecode
  2) python3 scripts/collect_licenses.py --bundle-maps "/tmp/x/*/_expo/static/js/*/*.map"
  --bundle-maps 없이 돌리면 운영 의존성 전체(빌드 도구 포함, 약 470개)를 담는다.
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MOBILE = ROOT / "mobile"
OUT = MOBILE / "src" / "licenses.json"
SERVER_VENVS = {"백엔드 서버": ROOT / ".venv", "OCR 서버": ROOT / ".venv-ocr"}
LICENSE_NAMES = ("LICENSE", "LICENCE", "LICENSE.md", "LICENSE.txt", "LICENCE.md", "license", "license.md", "LICENSE-MIT")

# pip 메타데이터에 없는 모델·소스 (docs/research/commercial-license-audit-2026-10-02.md 기준)
MODELS = [
    {"name": "YOLOX (소스·yolox_s 사전학습 가중치)", "version": "Megvii", "license": "Apache-2.0",
     "url": "https://github.com/Megvii-BaseDetection/YOLOX"},
    {"name": "PP-OCRv5_mobile_det, PP-OCRv6_medium_rec, korean_PP-OCRv5_mobile_rec", "version": "PaddleOCR 3.7",
     "license": "Apache-2.0", "url": "https://github.com/PaddlePaddle/PaddleOCR"},
    {"name": "PostgreSQL", "version": "16", "license": "PostgreSQL", "url": "https://www.postgresql.org/about/licence/"},
]

# pip 메타데이터 공통 분류자 → SPDX 비슷한 짧은 이름
CLASSIFIER_SHORT = {
    "MIT License": "MIT",
    "BSD License": "BSD",
    "Apache Software License": "Apache-2.0",
    "Python Software Foundation License": "PSF-2.0",
    "Mozilla Public License 2.0 (MPL 2.0)": "MPL-2.0",
    "GNU Lesser General Public License v3 (LGPLv3)": "LGPL-3.0",
    "GNU Library or Lesser General Public License (LGPL)": "LGPL",
    "ISC License (ISCL)": "ISC",
}

PY_DUMP = r"""
import importlib.metadata as m, json
rows = []
for d in m.distributions():
    md = d.metadata
    rows.append({
        "name": md.get("Name"),
        "version": d.version,
        "expr": md.get("License-Expression"),
        "license": md.get("License"),
        "classifiers": [c for c in (md.get_all("Classifier") or []) if c.startswith("License ::")],
    })
print(json.dumps(rows))
"""


def short_python_license(row: dict) -> str:
    if row.get("expr"):
        return row["expr"]
    names = []
    for c in row.get("classifiers") or []:
        tail = c.split("::")[-1].strip()
        names.append(CLASSIFIER_SHORT.get(tail, tail))
    if names:
        return " / ".join(dict.fromkeys(names))
    text = (row.get("license") or "").strip()
    # 라이선스 칸에 전문을 넣은 패키지가 있어 첫 줄만 쓴다
    first = text.splitlines()[0][:60] if text else ""
    return first or "확인 필요"


def bundled_packages(pattern: str) -> set[str]:
    """source map 의 sources 경로에서 node_modules 패키지 이름을 뽑는다."""
    names: set[str] = set()
    maps = glob.glob(pattern)
    if not maps:
        raise SystemExit(f"source map 없음: {pattern}")
    for m in maps:
        for src in json.loads(Path(m).read_text(encoding="utf-8"))["sources"]:
            i = src.rfind("node_modules/")
            if i < 0:
                continue
            parts = src[i + len("node_modules/"):].split("/")
            names.add("/".join(parts[:2]) if parts[0].startswith("@") else parts[0])
    return names


def collect_npm(texts: dict[str, str], only: set[str] | None) -> list[dict]:
    out = subprocess.run(
        ["npm", "ls", "--omit=dev", "--all", "--parseable"], cwd=MOBILE, capture_output=True, text=True
    ).stdout
    rows: dict[tuple[str, str], dict] = {}
    for line in out.splitlines():
        pkg_dir = Path(line.strip())
        if pkg_dir == MOBILE or not (pkg_dir / "package.json").exists():
            continue
        meta = json.loads((pkg_dir / "package.json").read_text(encoding="utf-8"))
        name, version = meta.get("name"), meta.get("version")
        if not name or (name, version) in rows or (only is not None and name not in only):
            continue
        lic = meta.get("license")
        if isinstance(lic, dict):
            lic = lic.get("type")
        if not lic and isinstance(meta.get("licenses"), list):
            lic = " / ".join(x.get("type", "") for x in meta["licenses"] if isinstance(x, dict))
        text_id = None
        for fname in LICENSE_NAMES:
            f = pkg_dir / fname
            if f.is_file():
                body = f.read_text(encoding="utf-8", errors="replace").strip()
                text_id = hashlib.sha1(body.encode()).hexdigest()[:10]
                texts.setdefault(text_id, body)
                break
        repo = meta.get("repository")
        repo = repo.get("url") if isinstance(repo, dict) else repo
        rows[(name, version)] = {
            "name": name,
            "version": version,
            "license": lic or "확인 필요",
            "text": text_id,
            # LICENSE 파일이 패키지에 없으면(모노레포 패키지 등) 전문은 저장소에서 확인
            "repo": None if text_id else repo,
        }
    return sorted(rows.values(), key=lambda r: r["name"].lower())


def collect_python(label: str, venv: Path) -> list[dict]:
    py = venv / "bin" / "python"
    if not py.exists():
        print(f"[건너뜀] {label}: {py} 없음", file=sys.stderr)
        return []
    raw = json.loads(subprocess.run([str(py), "-c", PY_DUMP], capture_output=True, text=True, check=True).stdout)
    rows = {}
    for r in raw:
        if not r["name"] or r["name"].lower() == "solosafe":  # 우리 서버 패키지 자신은 빼고
            continue
        key = r["name"].lower()
        rows[key] = {"name": r["name"], "version": r["version"], "license": short_python_license(r), "where": label}
    return list(rows.values())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle-maps", help="앱 묶음 source map glob (없으면 운영 의존성 전체)")
    args = ap.parse_args()
    only = bundled_packages(args.bundle_maps) if args.bundle_maps else None
    texts: dict[str, str] = {}
    app = collect_npm(texts, only)
    if only is not None:
        missing = sorted(only - {r["name"] for r in app})
        if missing:
            print(f"[주의] 묶음에는 있으나 npm ls 에 없는 패키지: {', '.join(missing)}", file=sys.stderr)
    server: dict[str, dict] = {}
    for label, venv in SERVER_VENVS.items():
        for r in collect_python(label, venv):
            key = (r["name"].lower(), r["version"])
            if key in server:
                server[key]["where"] += f", {label}"
            else:
                server[key] = r
    data = {
        "generated": date.today().isoformat(),
        "app_scope": "앱 묶음(web·ios source map)에 들어간 패키지" if only is not None else "운영 의존성 전체",
        "app": app,
        "server": sorted(server.values(), key=lambda r: r["name"].lower()),
        "models": MODELS,
        "texts": texts,
    }
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    unknown = [r["name"] for r in app + list(server.values()) if r["license"] == "확인 필요"]
    print(f"앱 {len(app)}개(전문 {len(texts)}종) / 서버 {len(server)}개 / 모델 {len(MODELS)}개 → {OUT}")
    print(f"라이선스 확인 필요 {len(unknown)}개: {', '.join(unknown) if unknown else '-'}")


if __name__ == "__main__":
    main()
