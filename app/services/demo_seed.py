"""FINAL-1 데모 모드: 체험 계정 하나를 가상 기록으로 채운다.

원칙
- 모든 기록은 가상이다. 실제 사용자·개발 계정 기록을 복사하지 않는다.
- 결과 화면을 미리 만들어 두지 않는다. 기존 API(라우트)를 서버 안에서 그대로 불러 기록을 남기고,
  보관 상태·원인 비교·질문·회수 대조·통계는 화면을 열 때 기존 알고리즘이 계산한다.
- 과거 시각이 필요한 기록은 API 가 받는 시각(when·times·onset_at)을 쓰고, API 가 '지금'으로만 남기는 값
  (음식 등록 시각, 요리·직접 섭취 기록 시각, 남은 음식 보관 시각)만 DB 에서 그 시각으로 옮긴다(기존 검증 준비 스크립트와 같은 방식).
- 시각은 데모를 만든 때를 기준으로 계산한다(며칠 뒤 열어도 새 데모·초기화 때 다시 기준을 잡는다).
- 공용 레시피 표(recipes)는 읽기만 한다(새 레시피를 만들지 않음).
- 같은 이름의 다른 구매분은 서로 다른 재고 행으로 둔다(이름이 같다고 연결하지 않음).
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.models import User

TZ = ZoneInfo("Asia/Seoul")

SCENARIOS: dict[str, str] = {
    "full": "전체 서비스 체험",
    "mech_rice": "원인별 발생 기전 비교 — 볶음밥을 실온에 둔 뒤 다시 먹은 사례",
    "mech_soup": "원인별 발생 기전 비교 — 고깃국을 끓인 뒤 오래 실온에 둔 사례",
    "mech_poultry": "원인별 발생 기전 비교 — 닭고기 익힘 상태를 모르는 사례",
    "redflag": "위험 신호가 있어 진료 안내가 먼저인 사례",
    "direct": "조리하지 않고 바로 먹은 식품 사례",
    "sparse": "식사 기록이 부족한 사례",
}


class DemoSeedError(RuntimeError):
    pass


class _Seeder:
    """한 데모 계정에 기존 API 로 기록을 남기는 도우미."""

    def __init__(self, client, db: Session, user: User, now: datetime):
        self.c = client
        self.db = db
        self.user = user
        self.uid = user.id
        self.now = now
        from app.core.security import create_access_token

        token, _ = create_access_token(user.id, user.token_version)
        self.h = {"Authorization": f"Bearer {token}"}
        self.ids: dict[str, Any] = {}
        self.counts: dict[str, int] = {"items": 0, "cooks": 0, "meals": 0, "symptoms": 0, "storage_events": 0, "leftover_events": 0}

    # ── 시각 ──
    # QA-02: 데모 전체의 기준 시각을 하나로 둔다. 시나리오는 '기준 시각 = 현지 12:00'인 표준 시간표(FINAL-2 설계·시험이 맞춘 시간표)로
    # 쓰여 있고, 실제 데모 시작 시각(now)에 같은 이동량(now - 표준 기준)을 모든 사건에 똑같이 더한다.
    # 예전 방식은 사건마다 '아직 오지 않은 시각이면 하루 앞으로'를 따로 적용하고, 일부 사건은 now 기준(ago)이라
    # 자정~새벽에 사건 사이 순서가 바뀌었다(햄 샌드위치 섭취가 증상 앞으로 옮겨져 기본 질문이 사라짐).
    # 소비기한(day)은 달력 날짜 의미라 오늘 날짜 기준 그대로 둔다.
    REF_HOUR = 12

    def at(self, days_ago: int, hh: int, mm: int = 0) -> datetime:
        """표준 시간표의 'days_ago 일 전 현지 hh:mm'을 실제 데모 시작 시각으로 옮긴 시각(모든 사건에 같은 이동량)."""
        local_now = self.now.astimezone(TZ)
        ref = datetime(local_now.year, local_now.month, local_now.day, self.REF_HOUR, 0, tzinfo=TZ)
        d = ref.date() - timedelta(days=days_ago)
        offset = datetime(d.year, d.month, d.day, hh, mm, tzinfo=TZ) - ref
        if offset > -timedelta(minutes=5):
            raise DemoSeedError(f"데모 시간표 오류: 표준 기준 시각 이후 사건({days_ago}일 전 {hh:02d}:{mm:02d})")
        return self.now + offset

    def ago(self, hours: float) -> datetime:
        return self.now - timedelta(hours=hours)

    def day(self, offset: int) -> str:
        return (self.now.astimezone(TZ).date() + timedelta(days=offset)).isoformat()

    # ── 호출 ──
    def call(self, method: str, path: str, body: Any = None, ok=(200, 201), headers: dict | None = None) -> Any:
        r = self.c.request(method, path, json=body, headers={**self.h, **(headers or {})})
        if r.status_code not in ok:
            raise DemoSeedError(f"{method} {path} → {r.status_code}: {r.text[:300]}")
        return r.json() if r.content else None

    def sql(self, q: str, **kw) -> Any:
        res = self.db.execute(sa.text(q), kw)
        self.db.commit()
        return res

    # ── 재고·보관 ──
    def item(self, key: str, name: str, bought: datetime | None, storage: str | None, expiry: int | None = None, **kw) -> str:
        body = {"custom_name": name, **kw}
        if storage:
            body["storage_type"] = storage
        if expiry is not None:
            body["expiry_date"] = self.day(expiry)
        if bought is not None:
            body["purchase_date"] = bought.astimezone(TZ).date().isoformat()
        iid = self.call("POST", "/inventory", body)["id"]
        if bought is not None:  # 등록 시각 = 산 뒤 넣은 때 (API 는 지금으로 남김)
            self.sql("update inventory_items set created_at=:t where id=:i", t=bought, i=iid)
            self.sql("update inventory_item_events set created_at=:t where inventory_item_id=:i", t=bought, i=iid)
        self.ids[key] = iid
        self.counts["items"] += 1
        return iid

    def ev(self, iid: str, event: str, loc: str | None = None, t: datetime | None = None, unknown_time=False, temp: float | None = None):
        body: dict = {"event": event}
        if loc:
            body["location"] = loc
        if unknown_time:
            body["when"] = {"precision": "UNKNOWN"}
        elif t is not None:
            body["when"] = {"precision": "EXACT", "at": t.isoformat()}
        if temp is not None:
            body["measured_temp_c"] = temp
        self.call("POST", f"/storage/items/{iid}/events", body)
        self.counts["storage_events"] += 1

    def act(self, iid: str, action: str, t: datetime, ratio: str | None = None):
        body: dict = {"action_type": action}
        if ratio is not None:
            body["remaining_ratio"] = ratio
        r = self.call("POST", f"/inventory/{iid}/actions", body)
        aid = r.get("action_id") or r.get("id")
        self.sql("update user_actions set created_at=:t where id=:a", t=t, a=aid)
        return aid

    # ── 요리·섭취·남은 음식 ──
    def recipe_id(self, name: str) -> str:
        rid = self.db.scalar(sa.text("select id from recipes where name=:n order by source desc limit 1"), {"n": name})
        if rid is None:
            raise DemoSeedError(f"레시피 없음: {name}")
        return str(rid)

    def cook(self, key: str, recipe: str, uses: list[dict], cooked: datetime, eaten: datetime | None,
             choice: str = "ALL", leftover_storage: str | None = None, stored: datetime | None = None) -> str:
        r = self.call("POST", f"/recipes/{self.recipe_id(recipe)}/cooked", {"uses": uses})
        ref = r["cook_ref"]
        # 요리 기록 시각 = 실제로 요리를 마친 무렵 (같은 요청에서 생긴 행을 함께 옮긴다)
        at = self.db.scalar(sa.text("select created_at from user_actions where id=:i"), {"i": ref})
        self.sql("update user_actions set created_at=:t where user_id=:u and created_at=:a", t=cooked, u=self.uid, a=at)
        body: dict = {"choice": choice, "cooked": {"precision": "EXACT", "at": cooked.isoformat()}}
        if eaten is not None:
            body["when"] = {"precision": "EXACT", "at": eaten.isoformat()}
        if choice == "PARTIAL" and leftover_storage:
            body["leftover"] = {"storage": leftover_storage, "scope": "WHOLE", "amount": "HALF"}
        out = self.call("POST", f"/cooks/{ref}/outcome", body)
        if out.get("leftover"):
            lid = out["leftover"]["id"]
            st = stored or (cooked + timedelta(minutes=30))
            self.sql("update leftovers set cooked_at=:c, stored_at=:s where id=:l", c=cooked, s=st, l=lid)
            self.sql("update leftover_events set at_earliest=:s, at_latest=:s, time_basis='USER_GIVEN' where leftover_id=:l and event in ('CREATE','STORE')",
                     s=st, l=lid)
            self.ids[f"{key}_leftover"] = lid
        self.ids[key] = ref
        self.counts["cooks"] += 1
        return ref

    def leftover(self, key: str, event: str, t: datetime, storage: str | None = None, reheated: str | None = None):
        body: dict = {"event": event, "when": {"precision": "EXACT", "at": t.isoformat()}}
        if storage:
            body["storage"] = storage
        if reheated:
            body["reheated"] = reheated
        self.call("POST", f"/leftovers/{self.ids[key + '_leftover']}/events", body)
        self.counts["leftover_events"] += 1

    def meal(self, name: str, t: datetime | None, origin: str, precision: str = "EXACT"):
        m: dict = {"name": name, "origin": origin, "precision": precision}
        if precision == "EXACT":
            m["eaten_at"] = t.isoformat()
        self.call("POST", "/meal-facts/meals?force_duplicate=true", [m])
        self.counts["meals"] += 1

    def symptom(self, key: str, symptoms: list[str], onset: datetime, severity: int = 3, ongoing: bool | None = None, extra: dict | None = None) -> str:
        body = {"symptoms": symptoms, "severity": severity, "severity_scale": 5, "onset_at": onset.isoformat(), "onset_precision": "EXACT"}
        if ongoing is not None:
            body["ongoing"] = ongoing
        body.update(extra or {})
        sid = self.call("POST", "/symptoms", body)["symptom"]["id"]
        # 기록한 시각도 증상 무렵으로 (화면 '지난 기록' 순서가 자연스럽게)
        self.sql("update symptom_logs set created_at=:t where id=:i", t=onset + timedelta(minutes=40), i=sid)
        self.ids[key] = sid
        self.counts["symptoms"] += 1
        return sid


def _neighbors(client, db: Session, owner: User, session_id: uuid.UUID, now: datetime) -> dict:
    """같은 데모 세션 안에서만 보이는 가상 이웃 2명 + 나눔 게시물·채팅. 좌표는 쓰지 않는다(동네 이름으로만 보임)."""
    from app.core.security import create_access_token

    out = {"neighbors": 0, "posts": 0}
    hood = "체험동(가상)"
    tokens = []
    for nick in ("가상이웃 감자", "가상이웃 두부"):
        u = User(device_key_hash=hashlib.sha256(secrets.token_hex(32).encode()).hexdigest(), demo_session_id=session_id,
                 demo_role="NEIGHBOR", demo_scenario=owner.demo_scenario, demo_seeded_at=now)
        db.add(u)
        db.flush()
        db.commit()
        t, _ = create_access_token(u.id, u.token_version)
        h = {"Authorization": f"Bearer {t}"}
        r = client.put("/share/me", json={"nickname": nick, "neighborhood_name": hood}, headers=h)
        if r.status_code != 200:
            raise DemoSeedError(f"이웃 프로필 {r.status_code}")
        tokens.append(h)
        out["neighbors"] += 1
    today = now.astimezone(TZ).date()
    posts = [
        (tokens[0], {"item_name": "감자 1kg (가상)", "expiry_date": (today + timedelta(days=10)).isoformat(), "description": "가상 데모 게시물이에요. 많이 사서 나눠요.", "place_name": "체험동 공원 앞(가상)", "weight_grams": 1000}),
        (tokens[0], {"item_name": "양배추 반 통 (가상)", "expiry_date": (today + timedelta(days=4)).isoformat(), "description": "가상 데모 게시물이에요.", "place_name": "체험동 편의점 앞(가상)", "weight_grams": 600}),
        (tokens[1], {"item_name": "두부 1모 (가상)", "expiry_date": (today + timedelta(days=2)).isoformat(), "trade_type": "SHARE", "description": "가상 데모 게시물이에요. 오늘 저녁에 가능해요.", "place_name": "체험동 놀이터(가상)", "allergens": ["SOY"], "weight_grams": 300}),
    ]
    post_ids = []
    for h, body in posts:
        r = client.post("/share/posts", json=body, headers=h)
        if r.status_code != 201:
            raise DemoSeedError(f"이웃 게시물 {r.status_code}: {r.text[:200]}")
        post_ids.append(r.json()["id"])
        out["posts"] += 1
    out["post_ids"] = post_ids
    out["tokens"] = tokens
    return out


def seed_scenario(db: Session, owner: User, scenario: str, now: datetime | None = None) -> dict:
    """owner(빈 데모 계정)를 시나리오에 맞게 채운다. 반환: 만든 기록 수·주요 id."""
    from fastapi.testclient import TestClient

    from app.main import app

    if scenario not in SCENARIOS:
        raise DemoSeedError("알 수 없는 시나리오")
    now = now or datetime.now(UTC)
    client = TestClient(app, raise_server_exceptions=True)
    s = _Seeder(client, db, owner, now)
    s.call("POST", "/symptoms/consent")
    {"full": _full, "mech_rice": _mech_rice, "mech_soup": _mech_soup, "mech_poultry": _mech_poultry, "redflag": _redflag,
     "direct": _direct, "sparse": _sparse}[scenario](s)
    return {"counts": s.counts, "ids": {k: str(v) for k, v in s.ids.items()}}


# ───────────────────────── 전체 서비스 체험 ─────────────────────────
def _full(s: _Seeder) -> None:
    from app.api.routes.m4 import recall_demo  # noqa: F401  (경로 존재 확인용)

    a = s.at
    # ── 냉장고: 산 때·넣은 곳·기한이 다른 구매분 ──
    chicken = s.item("chicken", "생닭", a(2, 18, 30), "FRIDGE", 1, quantity=1, quantity_unit="마리")
    s.ev(chicken, "STORE", "FRIDGE", a(2, 18, 40))                                           # A 산 뒤 바로 냉장
    breast = s.item("breast", "닭가슴살", a(5, 19), "FRIDGE", 25, quantity=4, quantity_unit="팩")
    s.ev(breast, "STORE", "FRIDGE", a(5, 19, 10))
    s.ev(breast, "MOVE", "FREEZER", a(4, 21))                                                 # B 냉장 → 냉동
    s.ev(breast, "THAW_START", "FRIDGE_THAW", s.ago(20))                                     # C 냉장 해동 중
    pork = s.item("pork", "돼지고기 앞다리", a(3, 18), "FRIDGE", 1, quantity=600, quantity_unit="g")
    s.ev(pork, "STORE", "FRIDGE", a(3, 18, 20))
    s.item("beef_mince", "다진 소고기", a(6, 18), "FREEZER", 40, quantity=300, quantity_unit="g")  # L 냉동 품질 유지 기간
    soup_beef = s.item("soup_beef", "소고기 국거리", a(4, 18), "FRIDGE", 2, quantity=300, quantity_unit="g")
    s.item("mackerel", "고등어", a(1, 19), "FRIDGE", 1, quantity=1, quantity_unit="손")
    e1 = s.item("egg1", "계란", a(9, 18), "FRIDGE", 12, quantity=10, quantity_unit="개")          # 구매분 E001
    e2 = s.item("egg2", "계란", a(2, 18, 30), "FRIDGE", 18, quantity=10, quantity_unit="개")      # 같은 이름 다른 구매분 E002
    milk = s.item("milk1", "우유", a(4, 18), "FRIDGE", 3, quantity=1, quantity_unit="개")
    s.ev(milk, "OPEN", t=a(3, 8))                                                             # D 개봉 후 보관
    s.item("milk2", "우유", a(1, 19), "FRIDGE", 9, quantity=1, quantity_unit="개")              # 미개봉 다른 구매분
    cheese = s.item("cheese", "슬라이스 치즈", a(7, 18), "FRIDGE", 20)
    s.ev(cheese, "OPEN", t=a(6, 8))
    s.item("tofu", "두부", a(3, 18), "FRIDGE", 1)
    s.item("onion", "양파", a(8, 18), "PANTRY", None, quantity=3, quantity_unit="개")
    s.item("scallion", "대파", a(8, 18), "FRIDGE", 4)
    s.item("carrot", "당근", a(8, 18), "FRIDGE", 10)
    s.item("cabbage", "양배추", a(6, 18), "FRIDGE", 6)
    s.item("lettuce", "상추", a(6, 18), "FRIDGE", -1)                                         # 소비기한 지남
    s.item("cucumber", "오이", a(2, 18, 30), "FRIDGE", 4, quantity=2, quantity_unit="개")
    s.item("potato", "감자", a(10, 18), "PANTRY", None, quantity=5, quantity_unit="개")
    rice = s.item("rice", "쌀", a(40, 18), "PANTRY", None)                                    # K 상온 보관 가능
    s.ev(rice, "OPEN", t=a(30, 19))
    s.item("noodle", "소면", a(20, 18), "PANTRY", 200)
    s.item("apple", "사과", a(5, 18), "FRIDGE", 10, quantity=4, quantity_unit="개")
    s.item("mandu", "냉동만두", a(12, 18), "FREEZER", 60)
    s.item("bread", "식빵", a(2, 18, 30), "PANTRY", 3)
    s.item("kimchi", "김치", a(15, 18), "FRIDGE", 25)
    s.item("instant_rice", "즉석밥", a(9, 18), "PANTRY", 150, quantity=3, quantity_unit="개")
    s.item("anchovy", "멸치볶음", a(2, 20), "FRIDGE", 3, food_kind="STIR_FRY")                 # 반찬
    wing = s.item("wing", "닭봉", None, None, None)                                           # I 보관 위치 모름
    _ = wing
    fishcake = s.item("fishcake", "어묵", a(3, 18), "FRIDGE", 5)
    s.ev(fishcake, "STORE", "FRIDGE", unknown_time=True)                                      # H 넣은 때 모름
    sausage = s.item("sausage", "소시지", a(9, 18), "FRIDGE", 14)
    s.ev(sausage, "MOVE", "ROOM", a(8, 12))                                                   # J 여러 번 옮김
    s.ev(sausage, "MOVE", "FRIDGE", a(8, 13))
    s.ev(sausage, "MOVE", "FREEZER", a(6, 20))
    s.item("ham_recall", "시연용 슬라이스 햄", a(3, 18), "FRIDGE", 20, barcode="8800000000024")   # 가상 회수: 제품 식별 일치
    s.item("egg_similar", "무항생제 계란", a(4, 18), "FRIDGE", 10)                              # 가상 회수: 비슷한 이름(같은 제품인지 불확실)
    doenjang = s.item("doenjang_soup", "된장국", a(1, 21), "FRIDGE", 2, food_kind="SOUP")
    s.ev(doenjang, "STORE", "FRIDGE", a(1, 21, 10), temp=12)                                  # 직접 잰 냉장 온도 12℃ → 재가열·조리 권고 보류
    sandwich = s.item("sandwich", "햄 샌드위치", s.ago(11), "FRIDGE", 1)
    s.ev(sandwich, "MOVE", "ROOM", s.ago(9))                                                  # F/G 실온에 오래 둔 뒤 다시 냉장
    s.ev(sandwich, "MOVE", "FRIDGE", s.ago(5))
    s.act(sandwich, "PARTIALLY_CONSUMED", s.ago(4), "0.50")                                   # 조리 안 하고 바로 먹음(직접 섭취)
    s.call("POST", "/recalls/demo")                                                          # 데모 전용 가상 회수 공고(실제 공고 아님)

    # ── 요리: 같은 계란 구매분 E001 을 세 요리에 나눠 씀, E002 는 다른 요리 ──
    s.cook("c_eggsoup", "계란국", [{"item_id": e1, "mode": "AMOUNT", "amount": 2, "unit": "개"}], a(6, 7, 50), a(6, 8, 10))
    s.cook("c_eggroll", "계란말이", [{"item_id": e1, "mode": "AMOUNT", "amount": 2, "unit": "개"}], a(5, 12, 10), a(5, 12, 30))
    s.cook("c_steamed", "계란찜", [{"item_id": e1, "mode": "AMOUNT", "amount": 2, "unit": "개"}], a(3, 18, 50), a(3, 19, 10))
    s.cook("c_toast", "길거리 계란 토스트", [{"item_id": e2, "mode": "AMOUNT", "amount": 1, "unit": "개"}], a(1, 7, 40), a(1, 7, 55))
    # 고깃국: 끓인 뒤 실온 4시간 → 냉장 → 다음 날 재가열해 다시 먹음
    s.cook("c_beefsoup", "소고기 무국", [{"item_id": soup_beef, "mode": "ALL"}], a(3, 12), a(3, 12, 30), "PARTIAL", "ROOM", a(3, 13))
    s.leftover("c_beefsoup", "STORE", a(3, 17), storage="FRIDGE")
    s.leftover("c_beefsoup", "EAT_PARTIAL", a(2, 8), reheated="YES")
    s.cook("c_jeyuk", "제육볶음", [{"item_id": pork, "mode": "AMOUNT", "amount": 300, "unit": "g"}], a(2, 18, 50), a(2, 19, 20))
    # 볶음밥 시계열: 12시 조리 → 13시 첫 섭취 → 15시 냉장으로 옮김 → 20시 두 번째 섭취 (첫 섭취 분석에는 15시 이후 사건이 들어가지 않음)
    s.cook("c_friedrice", "계란볶음밥", [{"item_id": e2, "mode": "AMOUNT", "amount": 2, "unit": "개"}], a(1, 12), a(1, 13), "PARTIAL", "ROOM", a(1, 13, 20))
    s.leftover("c_friedrice", "STORE", a(1, 15), storage="FRIDGE")
    s.leftover("c_friedrice", "EAT_PARTIAL", a(1, 20), reheated="DK")
    # 생닭 손질 → 같은 도마로 오이무침 (조리도구 접촉 경로 확인용)
    s.cook("c_chicken", "간장 닭볶음", [{"item_id": chicken, "mode": "AMOUNT", "amount": 0.5, "unit": "마리"}], a(1, 18, 30), a(1, 19))
    s.cook("c_cucumber", "오이무침", [{"item_id": s.ids["cucumber"], "mode": "AMOUNT", "amount": 1, "unit": "개"}], a(1, 18, 40), a(1, 19))
    s.cook("c_curry", "카레라이스", [{"item_id": s.ids["potato"], "mode": "AMOUNT", "amount": 2, "unit": "개"},
                                   {"item_id": s.ids["carrot"], "mode": "UNKNOWN"}], a(4, 18), a(4, 18, 30), "PARTIAL", "FREEZER", a(4, 19, 30))
    s.cook("c_ramen", "김치라면", [{"item_id": s.ids["kimchi"], "mode": "UNKNOWN"}], a(8, 22), a(8, 22, 15))

    # ── 외식·배달·직접 먹은 것 (재료를 모르면 재료를 채우지 않음) ──
    for name, d, hh, origin in (("김밥", 7, 12, "EAT_OUT"), ("치킨", 5, 19, "DELIVERY"), ("돈까스", 4, 12, "EAT_OUT"),
                                ("편의점 샌드위치", 2, 12, "EAT_OUT"), ("짜장면", 11, 12, "DELIVERY"), ("비빔밥", 13, 12, "EAT_OUT"),
                                ("떡볶이", 10, 16, "EAT_OUT"), ("순댓국", 12, 19, "EAT_OUT"), ("피자", 9, 19, "DELIVERY")):
        s.meal(name, a(d, hh, 30), origin)
    s.meal("된장찌개", None, "HOME", precision="UNKNOWN")                                      # 먹은 시각 모름
    s.act(s.ids["apple"], "PARTIALLY_CONSUMED", a(5, 15), "0.75")
    s.act(s.ids["milk1"], "PARTIALLY_CONSUMED", a(3, 8, 10), "0.50")

    # ── 다 먹음·버림·기한 지남 (성적표·폐기 기록) ──
    for name, d_buy, d_act, action in (("요거트", 12, 8, "CONSUMED"), ("시금치", 11, 6, "DISCARDED"), ("바나나", 10, 7, "CONSUMED"),
                                      ("콩나물", 9, 4, "MARKED_EXPIRED"), ("어묵탕용 어묵", 13, 9, "CONSUMED"), ("방울토마토", 8, 3, "CONSUMED")):
        iid = s.item(f"done_{name}", name, a(d_buy, 18), "FRIDGE", -1 if action == "MARKED_EXPIRED" else 3)
        s.act(iid, action, a(d_act, 20))

    # ── 증상(가상 기록) ──
    s.symptom("sym_old", ["DIARRHEA", "STOMACH_PAIN"], a(5, 2, 30), 3, ongoing=False)          # 계란말이·치킨 뒤
    s.symptom("sym_soup", ["DIARRHEA", "STOMACH_PAIN"], a(2, 18), 3, ongoing=False)            # 재가열 고깃국 뒤
    s.symptom("sym_rice", ["VOMITING", "NAUSEA"], a(1, 22, 30), 4, ongoing=True)               # 두 번째 볶음밥 섭취 뒤
    # 식후 상태
    try:
        # QA-03: 화면용 목록 API(/meal-checks/targets)는 최근 12개만 돌려줘 5~6일 전 계란말이·계란국이 빠져 식후 상태가 저장되지 않았다
        #        → 같은 섭취 단위 함수(intake_units)로 키를 직접 찾는다(저장은 그대로 POST /meal-checks).
        from app.services.m14_history import intake_units

        units = [u for u in intake_units(s.db, s.user, since=s.now - timedelta(days=10)) if u.confirmed]
        by: dict[str, str] = {}
        for u in sorted(units, key=lambda x: x.lo or x.hi or s.now):  # 같은 이름이면 앞선 섭취
            by.setdefault(u.name, u.key)
        for name, state in (("계란말이", "UNCOMFORTABLE"), ("계란국", "OK"), ("제육볶음", "OK"), ("길거리 계란 토스트", "DK")):
            if name in by:
                s.call("POST", "/meal-checks", {"intake_key": by[name], "state": state})
    except DemoSeedError:
        pass
    # 조리도구: 생닭을 손질한 도마를 씻었는지 모름 → '추가 확인이 필요한 연결'
    s.call("POST", f"/symptoms/{s.ids['sym_rice']}/contacts",
           {"source_name": "생닭", "source_cook_ref": s.ids["c_chicken"], "target_name": "오이무침", "target_cook_ref": s.ids["c_cucumber"],
            "tool": "BOARD", "contact": "CONFIRMED", "washed": "DK", "use_order": "SOURCE_FIRST"})
    # 이웃 나눔 내 프로필(좌표 없이 가상 동네 이름만)
    s.call("PUT", "/share/me", {"nickname": "체험자", "neighborhood_name": "체험동(가상)"})


# ───────────────────────── 원인별 비교 사례 (격리된 별도 데모) ─────────────────────────
def _mech_rice(s: _Seeder) -> None:
    a = s.at
    rice = s.item("rice", "쌀", a(20, 18), "PANTRY", None)
    egg = s.item("egg", "계란", a(4, 18), "FRIDGE", 14, quantity=10, quantity_unit="개")
    s.ev(rice, "OPEN", t=a(15, 19))
    s.cook("c_friedrice", "계란볶음밥", [{"item_id": egg, "mode": "AMOUNT", "amount": 2, "unit": "개"}], a(1, 11, 30), a(1, 12), "PARTIAL", "ROOM", a(1, 12, 20))
    s.leftover("c_friedrice", "EAT_PARTIAL", a(1, 19), reheated="DK")
    s.meal("편의점 김밥", a(1, 8), "EAT_OUT")
    s.symptom("sym", ["VOMITING", "NAUSEA"], a(1, 21), 4, ongoing=True)


def _mech_soup(s: _Seeder) -> None:
    a = s.at
    beef = s.item("beef", "소고기 국거리", a(3, 18), "FRIDGE", 2, quantity=300, quantity_unit="g")
    s.cook("c_soup", "소고기 무국", [{"item_id": beef, "mode": "ALL"}], a(2, 11), a(2, 11, 30), "PARTIAL", "ROOM", a(2, 12))
    s.leftover("c_soup", "STORE", a(2, 18), storage="FRIDGE")
    s.leftover("c_soup", "EAT_PARTIAL", a(1, 8), reheated="YES")
    s.meal("샐러드", a(1, 12, 30), "EAT_OUT")
    s.symptom("sym", ["DIARRHEA", "STOMACH_PAIN"], a(1, 19), 3, ongoing=True)


def _mech_poultry(s: _Seeder) -> None:
    a = s.at
    chicken = s.item("chicken", "생닭", a(5, 18), "FRIDGE", 1)
    s.ev(chicken, "STORE", "FRIDGE", a(5, 18, 10))
    s.cook("c_chicken", "간장 닭볶음", [{"item_id": chicken, "mode": "ALL"}], a(3, 19), a(3, 19, 30))
    s.meal("햄버거", a(2, 12, 30), "EAT_OUT")
    s.symptom("sym", ["DIARRHEA", "STOMACH_PAIN", "FEVER"], a(0, 9) if a(0, 9) > a(1, 0) else a(1, 9), 3, ongoing=True)


def _redflag(s: _Seeder) -> None:
    a = s.at
    s.meal("회덮밥", a(1, 12, 30), "EAT_OUT")
    s.meal("치킨", a(1, 19), "DELIVERY")
    s.symptom("sym", ["DIARRHEA", "BLOODY_STOOL", "FEVER"], a(0, 6) if a(0, 6) > a(1, 0) else a(1, 23), 5, ongoing=True)


def _direct(s: _Seeder) -> None:
    """편의점 샌드위치를 냉장 → 실온 4시간 → 냉장 → 조리 없이 먹음. 같은 날 다른 식사 하나."""
    a = s.at
    sw = s.item("sandwich", "햄 샌드위치", a(1, 7), "FRIDGE", 1)
    s.ev(sw, "STORE", "FRIDGE", a(1, 7, 10))
    s.ev(sw, "MOVE", "ROOM", a(1, 8))
    s.ev(sw, "MOVE", "FRIDGE", a(1, 12, 10))
    s.act(sw, "PARTIALLY_CONSUMED", a(1, 13), "0.50")
    s.meal("라면", a(1, 19), "HOME")
    s.symptom("sym", ["VOMITING", "NAUSEA", "STOMACH_PAIN"], a(1, 16, 30), 3, ongoing=False)


def _sparse(s: _Seeder) -> None:
    """먹은 시각을 모르는 식사 하나뿐 — 억지로 음식·원인을 고르지 않는지 확인."""
    s.meal("된장찌개", None, "HOME", precision="UNKNOWN")
    s.symptom("sym", ["DIARRHEA"], s.at(0, 9) if s.at(0, 9) > s.at(1, 0) else s.at(1, 9), 2, ongoing=True)
