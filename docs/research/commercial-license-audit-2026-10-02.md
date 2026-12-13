# SoloSafe 상업적 이용 라이선스 점검 (2026-10-02, 읽기 전용 조사)

| # | 구성요소 | 사용 위치 | 라이선스/약관 (확인 근거) | 상업 이용 | 의무 |
|---|---|---|---|---|---|
| 1 | ExpDate 데이터셋 (KIST) | data/expdate/, 학습 | CC BY 4.0 (공식 데이터셋 페이지: "research and commercial purposes") | 가능 | 출처·논문 인용, KIST 명시, 라이선스 링크, 변경 여부 표시. 상품 포장 상표 등 제3자 권리는 미포함 |
| 1b | 우리 YOLOX ROI 모델 | outputs/roi_det/yolox_s_full_e80/best.onnx | CC BY 4.0 데이터로 학습 + YOLOX Apache-2.0 | 조건부 가능 (출처 표시) | 앱 정보 화면의 ExpDate 출처 유지 + "이 데이터로 학습함(변경)" 문구 |
| 1c | yolox_s.pth 사전학습 가중치 | weights/yolox_s.pth | YOLOX 저장소 Apache-2.0, COCO 학습 | 가능 (COCO 원본 이미지 권리는 확인 필요, 업계 관행상 위험 낮음) | Apache 고지 |
| 2 | 식약처 조리식품 레시피 DB (COOKRCP01) | scripts/import_recipes_foodsafety.py, 이미지 URL 표시 | data.go.kr 15060073: "이용허락범위 제한 없음", 무료. 식품안전나라 사이트 하단: "All Rights Reserved". 식약처 저작권정책: 공공누리 미표시 자료는 "담당자와 사전에 협의한 이후에 이용", 출처표시 의무 | **조건부 가능 (확인 필요)** — 텍스트는 가능 판단, 레시피 사진(ATT_FILE_NO_MAIN)의 상업적 이용·핫링크는 서면 확인 필요 | 출처 표시(이미 InfoScreen에 있음) |
| 3 | 한국소비자원 참가격 생필품 가격 | scripts/import_prices_kca.py, data/prices/ | data.go.kr 15083256: "이용허락범위 제한 없음", 무료 | 가능 | 법적 의무 없음, 출처 표기 권장(이미 있음) |
| 4 | YouTube 검색 결과 링크 | mobile/src/components/RecipeCard.tsx | YouTube 약관: 단순 링크 제한 조항 없음 | 가능 | 없음 |
| 4b | YOUTUBE 레시피 경로 (영상 ID·설명란 재료, i.ytimg 썸네일, youtube_api_key) | app/core/enums.py, app/core/config.py, recipes.py | 현재 API 호출 코드 없음(googleapis grep 0건). 켜면 YouTube API 정책 적용 | 확인 필요 (켜기 전 정책 검토) | 설명란 파생 데이터 저장 금지 가능성 |
| 5 | PaddleOCR 3.7.0 / PaddlePaddle 3.3.1 / PaddleX | .venv-ocr, ocr_service/server.py | Apache-2.0 (GitHub, pip 메타데이터) | 가능 | LICENSE·NOTICE 고지 |
| 5b | PP-OCRv5_mobile_det, PP-OCRv6_medium_rec 가중치 | ~/.paddlex/official_models | 모델 카드 license: apache-2.0 (HF 확인) | 가능 | Apache 고지 |
| 5c | YOLOX (Megvii) | third_party/YOLOX, .venv-det | Apache-2.0 (LICENSE 파일, GitHub) | 가능 | Apache 고지 |
| 5d | onnxruntime 1.30 / onnx 1.23 | .venv-ocr, .venv-det | MIT / Apache-2.0 (pip 메타데이터) | 가능 | 고지 |
| 5e | torch 2.14, torchvision, NVIDIA CUDA 휠 | .venv-det (학습 전용) | BSD계열·Apache / NVIDIA 독점 | 가능 (재배포 안 함) | 재배포 시에만 |
| 6 | FastAPI, Starlette, SQLAlchemy, alembic, pydantic, uvicorn, bcrypt, PyJWT, httpx 등 | .venv, app/ | MIT·BSD·Apache (pip 메타데이터) | 가능 | 고지 |
| 6b | psycopg / psycopg-binary 3.3.4 | .venv, pyproject.toml | **LGPL-3.0-only** (pip 메타데이터) | 조건부 가능 | 서버 내부 사용·미수정이면 사실상 의무 없음. 배포 시 LGPL 전문 고지, 수정 시 수정분 공개 |
| 6c | crc32c(LGPL-2.1+), python-bidi(LGPL) | .venv-ocr 간접 의존 | LGPL | 조건부 가능 | 6b와 동일 |
| 6d | certifi, tqdm | 양쪽 venv | MPL-2.0 | 가능 | 파일 수정 시에만 공개 |
| 7 | expo 57, react-native 0.86, react 19, expo-* | mobile/package.json | MIT (node_modules package.json) | 가능 | MIT 고지 |
| 7b | node_modules 전체 489개 | mobile/node_modules | MIT 425·ISC 29·Apache 12 등. 예외: node-forge(BSD-3 또는 GPL-2.0 → BSD 선택), lightningcss(MPL-2.0, 빌드 도구), caniuse-lite(CC BY 4.0, 빌드 데이터) | 가능 | GPL·AGPL 단독 0건 |
| 8 | PostgreSQL (postgres:16-alpine) | docker-compose.yml | PostgreSQL License | 가능 | 배포 시 저작권 고지. 이미지 내 OS 패키지 라이선스는 확인 필요(자체 서버 운영만 하면 의무 없음) |
| 8b | Docker | 개발 환경 | Docker Desktop: 250명 미만 **그리고** 연매출 1천만 달러 미만 무료. Engine은 별도 오픈소스 | 가능 (규모 조건) | 성장 시 유료 전환 |
| 9 | 앱 아이콘·스플래시 | mobile/assets/*.png | 출처 확인 필요 (create-expo-app 기본 템플릿 이미지로 보임) | 확인 필요 | 출시 전 자체 아이콘으로 교체 |
| 9b | 글꼴 | mobile/src | 번들 글꼴 없음(시스템 글꼴) | 가능 | 없음 |
| — | Ultralytics (AGPL) | — | 3개 venv pip list 0건, 소스·설정 grep 0건 | 미사용 확인 | — |

## 결론: 부분 통과

- 라이브러리·모델: 통과. GPL·AGPL 0건, LGPL는 서버 내부 사용이라 문제 없음.
- 데이터: ExpDate·참가격 통과. **식약처 레시피 사진·본문만 조건부.** data.go.kr은 "제한 없음"이지만 식약처 저작권정책상 공공누리 미표시 자료는 사전 협의 대상.

## 상용 출시 전 필수 조치

1. **식약처 서면 확인(최우선)**: 식품안전나라 데이터활용서비스 문의 게시판 또는 식약처 담당 부서에 "COOKRCP01 레시피 본문·조리 사진 URL을 상업 앱에서 표시해도 되는지, 출처 표기 문구"를 질의하고 답변을 보관한다. 답변 전까지는 사진 숨기기를 대안으로 둔다.
2. **오픈소스 고지 화면**: Apache-2.0(PaddleOCR·Paddle·YOLOX·PP-OCR 가중치·onnx), MIT(Expo·RN·onnxruntime), LGPL(psycopg), PostgreSQL 고지를 담은 NOTICE·라이선스 화면을 추가한다(현재 InfoScreen에는 일부만 있음).
3. **ExpDate 출처 문구 보강**: "ExpDate(KIST, CC BY 4.0)로 학습한 모델, 원본 데이터 미포함·학습 목적 변경"과 라이선스 링크를 넣는다(대부분 이미 있음).
4. **YOUTUBE 경로**: 꺼진 상태를 유지한다. 켜기 전에 YouTube API 서비스 약관·개발자 정책을 검토한다.
5. **아이콘·스플래시 교체**.
6. psycopg 등 LGPL 패키지는 수정하지 않는다.
7. Docker Desktop은 회사 규모 조건을 넘기 전까지 무료이며, 넘으면 유료 전환이 필요하다.

## 실제 확인한 출처

- https://felizang.github.io/expdate/ , https://felizang.github.io/expdate/index_expdate.html
- https://www.data.go.kr/data/15060073/openapi.do
- https://www.data.go.kr/data/15083256/fileData.do
- https://www.data.go.kr/ugs/selectPortalPolicyView.do
- https://www.foodsafetykorea.go.kr/api/openApiInfo.do?svc_no=COOKRCP01 , https://www.foodsafetykorea.go.kr/api/main.do
- https://www.mfds.go.kr/wpge/m_34/de010803l001.do (식약처 저작권정책)
- https://www.youtube.com/t/terms
- https://github.com/PaddlePaddle/PaddleOCR , https://huggingface.co/PaddlePaddle/PP-OCRv5_mobile_det
- https://github.com/Megvii-BaseDetection/YOLOX (+ 로컬 third_party/YOLOX/LICENSE)
- https://www.postgresql.org/about/licence/ , https://hub.docker.com/_/postgres (라이선스 절 없음)
- https://docs.docker.com/subscription/desktop-license/
- 로컬 메타데이터: .venv / .venv-ocr / .venv-det importlib.metadata, mobile/node_modules/*/package.json, ~/.paddlex/official_models/*/README.md
