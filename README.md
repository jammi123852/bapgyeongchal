# 밥경찰 (구 SoloSafe) — v0.1

> 2026-10-02 앱 이름을 밥경찰로 변경. 코드·DB·저장소 키(`solosafe.*`)의 내부 이름은 기존 기기 계정을 지키기 위해 그대로 둔다.

1인 가구가 냉장고에 넣어둔 식품을 잊어 소비기한을 넘기고 버리는 문제를 다루는 서비스입니다.

**현재: v0.1 MUST 6개 구현 완료 (백엔드 Step 1~8 + 모바일 앱 `mobile/`).**
Step 9(2~3명 2주 실사용 검증)는 사람이 진행해야 하는 단계라 아직 하지 않았습니다.
v0.1 이후 추가(2026-09-30): 사진 → 소비기한 OCR(아래 6-1), 임박 재료 요리 추천(식약처 레시피 1,152개, 분류 칩·재료 양·장보기 가격),
'이 요리 했어요' 원탭, 음식 이름 자동완성, 냉장고 성적표, 매일 아침 알림(폰 로컬 알림, 기본 꺼짐), 출처 정보 화면,
요리 추천 노출·펼침·유튜브·요리했어요 기록(Eat-First 와 같은 로깅 계약), 복구 코드로 기기 옮기기.
2026-10-02: 식후 불편감 기록(별도 동의) → 그 전 3일 안에 먹은 음식 중 확인해 볼 만한 음식(기한·종류·내 기록 반복, 진단 아님).
2026-11-24: **이웃 나눔** — 팀원 프로젝트 [이웃냉장고(NeighborFridge)](https://github.com/minu2246/NeighborFridge, 만든 사람: minu2246)의 핵심 기능(나눔 게시물·동네 거리 조회·1:1 채팅·거래 약속)을 밥경찰 서버·앱으로 옮겨 합쳤습니다. 냉장고 음식에서 바로 이웃에게 나눔을 올릴 수 있습니다. 2단계(같은 날): 거래 후기·매너 온도·받은 칭찬, 찜, 사진(위치 등 메타데이터는 지우고 저장), 앱 안 알림 배지. 3단계(같은 날): 포장지 사진으로 이름·소비기한·내용량·알레르기 표시 채우기(원작 규칙·시험 사례 그대로 이식), 무게와 탄소 절감 추정, 내 알레르기와 겹치면 경고, 이번 나눔만 지금 위치 기준, 새 후기 배지 끄기, 나눔 기록 모두 지우기. 원작의 이메일·소셜 로그인은 기기 자동 계정 방식과 맞지 않아 옮기지 않았고, 푸시 알림은 원작에도 구현돼 있지 않습니다.
바코드 / 회수제품은 **구현되어 있지 않습니다.**

| 기능 | API |
|---|---|
| 기기 자동 계정 (앱은 로그인 화면 없음) | `POST /auth/device` (기기 키 → 토큰, 없으면 계정 생성) |
| 복구 코드 (앱 삭제·폰 교체 시 같은 냉장고 이어쓰기, 서버는 해시만 저장) | `GET/POST /auth/recovery-code`, `POST /auth/recover` |
| 이메일 가입 / 로그인 (앱 미사용, 서버에만 남김) / 로그아웃 / 내 정보 | `POST /auth/signup`, `POST /auth/login`, `POST /auth/logout`, `GET /me` |
| 음식 등록 · 목록(임박순, 보관위치 필터) · 상세 · 수정 · 삭제(soft) | `POST/GET /inventory` (`?storage=FRIDGE|FREEZER|PANTRY|NONE`), `GET/PATCH/DELETE /inventory/{id}` |
| 원탭 기록 (다 먹음 / 일부 / 버림 / 기한 지남) | `POST /inventory/{id}/actions` |
| 오늘 먼저 먹을 것 (baseline1 + 이유) + 기록 | `POST /eat-first`, `POST /eat-first/{batch_id}/shown` |
| 임박 재료 요리 추천 (분류 칩 12종, 재료 양, 장보기 가격) + 카드별 순위·당시 상태 기록 | `POST /recipes/suggest?style=` (앱), `GET /recipes/suggest` (기록 없는 조회), `GET /recipes/styles` |
| 요리 추천 노출 / 펼침·유튜브 버튼 기록 | `POST /recipes/batches/{batch_id}/shown`, `POST /recipes/recommendations/{id}/events` |
| '이 요리 했어요' (쓴 재료 한 번에 다 먹음, 추천 카드 귀속) | `POST /recipes/{id}/cooked` (`recommendation_id` 선택) |
| 음식 이름 자동완성 (내 기록 → 레시피 재료 이름, 지난번 기한 간격) | `GET /foods/suggest?q=` |
| 냉장고 성적표 (이번 달·지난달) | `GET /stats/month?month=YYYY-MM` |
| 매일 아침 알림 문구 (앱이 로컬 알림으로 예약) | `GET /reminders/upcoming?days=7` |
| 사진 → 소비기한 (OCR 서버로 전달) | `POST /ocr/expiry` |
| 이웃 나눔 프로필 (닉네임·동네·위치는 약 100m 단위로만, 반경 1·3·5km) | `GET/PUT /share/me` |
| 나눔 게시물 (냉장고 음식에서 바로, 기한 지난 음식 불가) · 동네 목록(가까운 순·기한 임박 순, 종류 필터) · 내 나눔 · 상태 변경 | `POST/GET /share/posts`, `GET /share/posts/mine`, `GET/PATCH /share/posts/{id}` |
| 1:1 채팅 (새 메시지 폴링·읽음) · 거래 약속 제안/수락 | `POST /share/posts/{id}/chat`, `GET /share/chats`, `GET/POST /share/chats/{id}/messages`, `POST /share/chats/{id}/read`, `PUT /share/chats/{id}/appointment`, `POST /share/chats/{id}/appointment/accept` |
| 찜 · 찜한 나눔 목록 / 사진 1장(JPG·PNG 5MB, 메타데이터 제거) | `PUT/DELETE /share/posts/{id}/like`, `GET /share/posts/liked`, `POST /share/posts/{id}/photo`, `GET /share/photos/{name}` |
| 거래 후기(나눔 완료 때 받은 사람 지정) · 매너 온도 · 이웃 프로필 · 알림 배지 | `PATCH /share/posts/{id}`(`completed_room_id`), `GET /share/reviews/{options,pending,received}`, `POST /share/reviews`, `POST /share/reviews/seen`, `GET /share/users/{id}/profile`, `GET /share/badges` |
| 포장지 사진 → 나눔 칸 채우기 (OCR 서버 /name 글자 + 규칙 해석, 사진 저장 안 함) | `POST /share/label` |
| 나눔 기록 모두 지우기 (냉장고·식사 기록은 유지) | `DELETE /share/me` |
| 식후 불편감 기록 + 3일 내 확인해 볼 음식 (별도 동의, 끄면 전부 삭제, 진단 아님) | `GET/POST/DELETE /symptoms/consent`, `POST/GET /symptoms`, `GET /symptoms/{id}/check`, `DELETE /symptoms/{id}` |

데이터 적재 (한 번, 무료 공공데이터):

```bash
.venv/bin/python scripts/import_recipes_foodsafety.py                              # .env FOODSAFETY_API_KEY (식품안전나라). data/recipes/foodsafety_*.json 캐시가 있으면 API 를 다시 부르지 않음 (분류 규칙만 바뀌었을 때 재적재용)
.venv/bin/python scripts/import_prices_kca.py data/prices/kca_prices_YYYYMMDD.csv  # 참가격 파일데이터 (키 없음, 월간)
```

전체 API 문서: 서버 실행 후 http://127.0.0.1:8000/docs

설계 근거 문서:


---

## 1. 필요 환경

| 항목 | 버전 | 확인됨 |
|---|---|---|
| Python | 3.12.3 | ✅ 실행 확인 |
| Docker / Docker Compose | PostgreSQL 16 컨테이너 실행용 | ⚠ **현재 개발 환경에 미설치 — 아래 3-2 참고** |
| PostgreSQL | 16 (Docker) | ⚠ 미기동 |

SQLite 로 대체할 수 없습니다. JSONB, `timestamptz`, CHECK 제약을 그대로 검증해야 하기 때문입니다.

---

## 2. 가상환경 + 의존성 설치

```bash
cd bapgyeongchal
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -e ".[dev]"
```

설치 확인:

```bash
.venv/bin/pip list | grep -Ei 'fastapi|SQLAlchemy|alembic|psycopg|pydantic|pytest'
```

---

## 3. 환경변수 설정

### 3-1. `.env` 작성

`.env.example` 을 복사해 값을 채웁니다. **`.env` 는 커밋하지 않습니다** (`.gitignore` 처리됨).

```bash
cp .env.example .env
```

필요한 값:

```
POSTGRES_USER=solosafe
POSTGRES_PASSWORD=<로컬 전용 비밀번호>
POSTGRES_DB=solosafe
POSTGRES_HOST=localhost
POSTGRES_PORT=5432

DATABASE_URL=postgresql+psycopg://solosafe:<비밀번호>@localhost:5432/solosafe
TEST_DATABASE_URL=postgresql+psycopg://solosafe:<비밀번호>@localhost:5432/solosafe_test
```

- `TEST_DATABASE_URL` 은 `DATABASE_URL` 과 **반드시 다른 DB** 여야 합니다.
  테스트는 시작할 때 대상 스키마를 초기화하며, 같은 값이면 실행을 거부합니다.
- `DATABASE_URL` 에 기본값을 두지 않았습니다. 잘못된 DB 에 조용히 연결되는 것을 막기 위해서입니다.

---

## 4. PostgreSQL 실행

```bash
docker compose up -d
docker compose ps          # health 상태가 healthy 인지 확인
```

테스트용 DB 를 한 번 만들어 둡니다:

```bash
docker compose exec db psql -U solosafe -d solosafe -c "CREATE DATABASE solosafe_test;"
```

> **주의:** 이 명령들은 아직 실행 검증되지 않았습니다(작성 시점 개발 환경에 Docker 미설치).
> Docker 설치 후 실행해 확인이 필요합니다.

---

## 5. Migration

```bash
.venv/bin/alembic upgrade head          # 스키마 생성
.venv/bin/alembic current                # 현재 리비전 확인
.venv/bin/alembic downgrade base         # 되돌리기
.venv/bin/alembic upgrade head           # 다시 적용
```

DB 없이 생성될 SQL 만 확인하려면(실행 검증 완료):

```bash
.venv/bin/alembic upgrade head --sql
```

---

## 6. 애플리케이션 실행

```bash
.venv/bin/uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

확인:

```bash
curl http://127.0.0.1:8000/health        # {"status":"ok"}
curl -i http://127.0.0.1:8000/health/db  # DB 정상: 200 / DB 불가: 503
```

### 6-1. OCR 서버 (사진 → 소비기한, 선택)

별도 venv `.venv-ocr` (PaddleOCR + onnxruntime, CPU). 흐름: 날짜 영역 검출(YOLOX-s ONNX) → 크롭 OCR → 회전 재시도 → 전체 사진 OCR.
ONNX 파일(`outputs/roi_det/yolox_s_full_e80/best.onnx`)은 git 에 없으므로 체크포인트에서 한 번 만든다 (`.venv-det`).
파일이 없으면 서버는 전체 사진 OCR 만 한다 (`/health` 의 `roi_model`).

```bash
.venv-det/bin/python scripts/export_roi_onnx.py      # ckpt sha256 확인 후 best.onnx 생성
.venv-ocr/bin/uvicorn ocr_service.server:app --host 127.0.0.1 --port 8001
curl http://127.0.0.1:8001/health
```

백엔드는 `POST /ocr/expiry` 로 이 서버에 넘긴다. 응답의 `stage` = `roi` / `roi_rotate` / `full`.
데이터 출처: ExpDate (Seker & Ahn 2022, CC BY 4.0) https://felizang.github.io/expdate/

- `/health` 는 DB 를 건드리지 않습니다(앱 자체 생존 확인).
- `/health/db` 는 DB 연결만 확인하며 버전·호스트 등 내부 정보를 노출하지 않습니다.
- DB 가 죽어 있어도 앱은 기동됩니다. 기동 시 연결 실패는 경고 로그로만 남습니다.

---

## 7. 테스트

```bash
.venv/bin/python -m pytest
```

- 테스트는 `TEST_DATABASE_URL` 의 **스키마를 초기화한 뒤 alembic migration 으로 재생성**합니다.
  즉 테스트가 migration 자체도 함께 검증합니다.
- 각 테스트는 트랜잭션 안에서 실행되고 끝나면 rollback 되어 서로 간섭하지 않습니다.

---

## 8. 프로젝트 구조

```
changUp/
├─ app/
│  ├─ main.py                    FastAPI 앱
│  ├─ core/config.py             환경변수 설정 (secret 은 코드에 두지 않음)
│  ├─ core/enums.py              상태/행동 enum (분리 원칙)
│  ├─ db/base.py                 Declarative Base, 공통 Mixin, soft delete 헬퍼
│  ├─ db/session.py              엔진/세션, DB 연결 확인
│  ├─ models/                    User, Product, InventoryItem,
│  │                             InventoryItemEvent, Recommendation, UserAction
│  ├─ core/security.py           비밀번호 해시(bcrypt), JWT
│  ├─ schemas/                   요청/응답, feature_snapshot 계약(eat_first.py)
│  ├─ services/                  inventory / actions / eat_first(정렬 규칙) / recommendations(기록)
│  └─ api/routes/                health, auth, inventory, eat_first
├─ alembic/versions/             0001 초기 스키마, 0002 인증, 0003 추천 노출 시각
├─ tests/
├─ mobile/                       Expo(React Native) 앱
├─ docs/                         감사·설계 문서 (수정하지 않음)
├─ docker-compose.yml            로컬 PostgreSQL 전용
└─ .env.example
```

`repositories/` 계층은 두지 않았습니다. 조회가 단순해 service 에서 직접 쿼리합니다.

---

## 8-1. 모바일 앱 실행 (`mobile/`)

```bash
# 1) 백엔드 먼저 (위 6절)
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000

# 2) 앱 — 브라우저로 보기
cd mobile && npm install && npx expo start --web

# 2') 앱 — 내 폰으로 보기 (Expo Go 앱 설치, PC 와 같은 와이파이)
#     localhost 는 폰에서 PC 를 가리키지 않으므로 PC 의 LAN IP 를 넣는다.
EXPO_PUBLIC_API_URL=http://<PC의 LAN IP>:8000 npx expo start
```

- 화면: 로그인/가입 → 홈(오늘 먼저 먹을 것 상위 3개 + 이유, 나머지 목록, 원탭 기록) → 음식 추가
- 음식 추가: 이름 + 소비기한 버튼(오늘/내일/3일 뒤/7일 뒤/모름) 한 번. 개봉·보관은 '더 입력하기' 안에
- 추천은 화면에 그려진 뒤에만 `/shown` 으로 노출 기록된다
- WSL 에서 폰 연결 시 Windows 방화벽/포트 포워딩 설정이 필요할 수 있다 (확인 필요)
- `eas build` 등 EAS 클라우드 빌드는 과금 가능성이 있어 사용하지 않았다

---

## 9. 보안

- 비밀번호·API key 를 코드나 문서에 적지 않습니다. 전부 `.env`(git 제외) 또는 환경변수로 읽습니다.
- `alembic.ini` 에 `sqlalchemy.url` 을 적지 않고 `alembic/env.py` 가 환경변수를 읽습니다.
- `docker-compose.yml` 은 값을 직접 쓰지 않고 `${...}` 로 주입받습니다.
