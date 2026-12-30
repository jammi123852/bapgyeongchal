"""M4 — 식품 회수·판매중지 공고 조회(식품안전나라 I0490)와 냉장고·과거 구매·조리·섭취 대조. 안전 판정 아님.

조회
- 인증키는 .env FOODSAFETY_API_KEY(코드·로그에 쓰지 않음). 키가 없거나 서비스 활용신청이 안 됐거나 실패하면 상태를 기록하고
  '회수 정보 없음'으로 보이지 않게 한다. 마지막 성공 시각을 함께 보여 준다(캐시).
- 공식 필드에 없는 값(예: 제조번호·로트)은 만들지 않는다. I0490 출력에는 로트 칸이 없어 범위는 제조일자·유통/소비기한으로만 본다.

일치 수준
- A: 바코드가 같고, 공고의 제조일자·소비기한이 내 기록(소비기한·제조번호)과 맞음 → 회수 대상 범위와 일치
- B: 바코드가 같지만 범위(제조일·소비기한)를 확인해야 함 / 또는 제품명과 제조사가 같음
- C: 제품명만 비슷함 — 같은 제품인지 확인 안 됨
- D: 비교할 정보 부족(바코드·제조사 없음) — 별도로 표시
제품명이 비슷하다는 이유만으로 회수 대상이라고 하지 않는다. 일치가 없어도 안전하다는 뜻이 아니다.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
import urllib.request
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import InventoryItem, RecallFetch, RecallNotice, User
from app.services.ingredients import normalize

URL = "http://openapi.foodsafetykorea.go.kr/api/{key}/I0490/json/{start}/{end}"
FIELDS = {"seq": "RTRVLDSUSE_SEQ", "product_name": "PRDTNM", "maker": "BSSHNM", "barcode": "BRCDNO", "mnf_date": "MNFDT",
          "expiry": "DISTBTMLMT", "reason": "RTRVLPRVNS", "food_type": "PRDLST_CD_NM", "grade": "RTRVL_GRDCD_NM", "unit": "FRMLCUNIT",
          "method": "RTRVLPLANDOC_RTRVLMTHD", "registered": "CRET_DTM"}
SOURCE_LABEL = {"I0490": "식품안전나라 회수·판매중지 정보(식품의약품안전처)", "MOCK": "시연용 모의 공고(실제 회수 공고 아님)"}
OFFICIAL_URL = "https://www.foodsafetykorea.go.kr/portal/fooddanger/foodDirectRecall.do"
LEVEL_KO = {"A": "제품 식별정보와 회수 대상 범위가 일치", "B": "같은 제품일 수 있음 — 제조일·소비기한(대상 범위) 확인 필요",
            "C": "제품명이 비슷함 — 같은 제품인지 확인 안 됨", "D": "비교할 정보 부족"}


def _http_get(url: str, timeout: int = 15) -> dict:
    with urllib.request.urlopen(url, timeout=timeout) as r:  # noqa: S310 — 고정된 공식 http 주소
        return json.loads(r.read().decode("utf-8"))


EMPTY = {"", "데이터없음", "데이터 없음", "없음", "-", "해당없음", "해당 없음", "null", "none"}  # 공식 응답의 '값 없음' 표기


def _clean(v) -> str | None:
    if v is None:
        return None
    t = str(v).strip()
    return None if t.lower() in EMPTY else t


def refresh(db: Session, fetch=_http_get, rows: int = 500, cap: int = 3000) -> RecallFetch:
    """공고 전체(total_count, 최대 cap 건)를 rows 건씩 나눠 받아 사본을 갱신한다. 결과 상태를 recall_fetches 에 남긴다(실패해도)."""
    key = get_settings().foodsafety_api_key
    now = datetime.now(UTC)
    if not key:
        f = RecallFetch(source="I0490", status="NO_KEY", message="인증키가 설정되지 않았어요.")
    else:
        try:
            data = fetch(URL.format(key=key, start=1, end=rows))
            body = data.get("I0490", data)
            res = body.get("RESULT", {}) or {}
            code = res.get("CODE", "")
            if code == "INFO-110" or "활용신청" in str(res.get("MSG", "")):
                f = RecallFetch(source="I0490", status="NOT_ENABLED", message="식품안전나라에서 이 서비스(I0490) 활용신청이 필요해요.")
            elif code == "INFO-200":
                f = RecallFetch(source="I0490", status="OK", count=0, message="공식 공고가 0건이에요.")
            elif code not in ("INFO-000", "") or "row" not in body:
                f = RecallFetch(source="I0490", status="ERROR", message=f"조회 실패({code or '응답 형식 다름'})")
            else:
                all_rows = list(body.get("row", []))
                total = min(int(str(body.get("total_count") or len(all_rows)) or 0), cap)
                start = rows + 1
                while len(all_rows) < total:
                    more = fetch(URL.format(key=key, start=start, end=min(start + rows - 1, total))).get("I0490", {})
                    if (more.get("RESULT") or {}).get("CODE") not in ("INFO-000", None) or not more.get("row"):
                        raise RuntimeError("다음 쪽 조회 실패")
                    all_rows += more["row"]
                    start += rows
                n = 0
                for r in all_rows:
                    vals = {k: _clean(r.get(v)) for k, v in FIELDS.items()}
                    if not vals["seq"] or not vals["product_name"]:
                        continue
                    old = db.scalar(sa.select(RecallNotice).where(RecallNotice.source == "I0490", RecallNotice.seq == vals["seq"]))
                    if old is None:
                        db.add(RecallNotice(source="I0490", raw=r, fetched_at=now, **vals))
                    else:
                        for k, v in vals.items():
                            setattr(old, k, v)
                        old.raw, old.fetched_at = r, now
                    n += 1
                f = RecallFetch(source="I0490", status="OK", count=n)
        except Exception as e:  # noqa: BLE001 — 네트워크·형식 오류는 상태로만 남긴다(키가 들어간 주소는 남기지 않음)
            f = RecallFetch(source="I0490", status="ERROR", message=f"조회 실패({type(e).__name__})")
    f.at = datetime.now(UTC)  # 같은 트랜잭션 안 여러 번 조회해도 순서가 분명하도록 실제 시각을 넣는다
    db.add(f)
    db.flush()
    return f


def status(db: Session) -> dict:
    last = db.scalar(sa.select(RecallFetch).where(RecallFetch.source == "I0490").order_by(RecallFetch.at.desc()))
    ok = db.scalar(sa.select(RecallFetch).where(RecallFetch.source == "I0490", RecallFetch.status == "OK").order_by(RecallFetch.at.desc()))
    n = db.scalar(sa.select(sa.func.count()).select_from(RecallNotice).where(RecallNotice.source == "I0490"))
    text = {"OK": "공식 정보를 가져왔어요.", "NOT_ENABLED": "공식 회수 정보 서비스 활용신청이 안 돼 있어 가져오지 못했어요.",
            "NO_KEY": "공식 회수 정보 인증키가 없어 가져오지 못했어요.", "ERROR": "공식 회수 정보를 가져오지 못했어요."}
    return {"source": SOURCE_LABEL["I0490"], "official_url": OFFICIAL_URL,
            "last_try": last.at.isoformat() if last else None, "last_status": last.status if last else "NEVER",
            "last_message": (last.message or text[last.status]) if last else "아직 조회하지 않았어요.",
            "last_success": ok.at.isoformat() if ok else None, "cached_notices": n,
            "fresh": bool(last and last.status == "OK" and last.at > datetime.now(UTC) - timedelta(hours=24)),
            # QA-01: 인증키 값이 아니라 설정 여부만(체험판처럼 키가 없으면 앱이 의미 없는 재시도 버튼을 숨긴다)
            "key_configured": bool(get_settings().foodsafety_api_key),
            "notice": "최신 정보로 확인되지 않았으면 '회수 정보 없음'이 아니라 '확인하지 못함'이에요. 회수 공고와 일치하지 않아도 안전하다는 뜻은 아니에요."}


_DATE_RE = re.compile(r"(\d{4})[.\-/년\s]*(\d{1,2})[.\-/월\s]*(\d{1,2})")


_YY_RE = re.compile(r"[‘'’](\d{2})\.\s*(\d{1,2})\.\s*(\d{1,2})")  # '26.12.24 (실제 공고 표기)


def _dates(text: str | None) -> list[date]:
    """공고 날짜 표기에서 날짜만. '제조일로부터 3개월'처럼 상대 표기는 날짜로 만들지 않는다(범위 확인 필요로 남김)."""
    out = []
    for m in _YY_RE.finditer(text or ""):
        try:
            out.append(date(2000 + int(m.group(1)), int(m.group(2)), int(m.group(3))))
        except ValueError:
            continue
    for m in _DATE_RE.finditer(text or ""):
        try:
            out.append(date(int(m.group(1)), int(m.group(2)), int(m.group(3))))
        except ValueError:
            continue
    return out


def _digits(s: str | None) -> str:
    return re.sub(r"\D", "", s or "")


def _codes(s: str | None) -> set[str]:
    """바코드 칸의 코드들(쉼표·공백으로 여러 개, 영문 섞인 코드 그대로). 8자 미만 조각은 버린다 — 부분 일치로 맞추지 않는다."""
    return {t.upper() for t in re.findall(r"[A-Za-z0-9]{8,}", s or "")}


def _norm_name(s: str) -> str:
    return re.sub(r"[\s()\[\]·,._\-]", "", normalize(s) or s).lower()


@dataclass
class Match:
    level: str
    notice: RecallNotice
    matched: list[str]
    to_check: list[str]


@lru_cache(maxsize=8192)
def _notice_keys(product_name: str, maker: str | None, barcode: str | None, expiry: str | None, mnf_date: str | None):
    """QA-03: 공고마다 정규화한 이름·제조사·코드·날짜. 공고 글자에만 의존하는 순수 계산이라 글자를 열쇠로 재사용
    (식품 1,000개 × 공고 393건마다 다시 계산하던 것이 먼저 먹을 것·보관 점검 응답 시간의 대부분). 결과는 같음."""
    return (frozenset(_codes(barcode)), _norm_name(product_name), _norm_name(maker or ""), tuple(_dates(expiry)), tuple(_dates(mnf_date)))


def match_item(item: InventoryItem, notices: list[RecallNotice]) -> list[Match]:
    out = []
    iname = _norm_name(item.custom_name)
    imaker = _norm_name(item.manufacturer or "")
    ibar = (_codes(item.barcode) or {""}).pop() if item.barcode else ""
    for n in notices:
        ncodes, nname, nmaker, n_exp, n_mnf = _notice_keys(n.product_name, n.maker, n.barcode, n.expiry, n.mnf_date)
        nbar = "x" if ncodes else ""
        scope = list(n_exp) + list(n_mnf)
        if ibar and ibar in ncodes:  # 정확히 같은 코드만(여러 개면 그중 하나와 정확히 같음)
            got, need = ["바코드"], []
            if not scope:
                need.append("공고에 대상 기간이 없어요. 원문을 확인해 주세요.")
            elif item.expiry_date and item.expiry_date in n_exp:
                got.append("소비기한")
            else:
                need.append(f"대상: 제조일 {n.mnf_date or '없음'} · 기한 {n.expiry or '없음'}")
            out.append(Match("A" if len(got) >= 2 else "B", n, got, need))
            continue
        if ibar and nbar:  # 둘 다 바코드가 있고 다르면 다른 제품으로 본다
            continue
        if iname and nname and iname == nname and imaker and nmaker and (imaker in nmaker or nmaker in imaker):
            out.append(Match("B", n, ["제품명", "제조사"], [f"대상: 제조일 {n.mnf_date or '없음'} · 기한 {n.expiry or '없음'} (포장 바코드도 확인)"]))
        elif iname and nname and len(iname) >= 2 and (iname in nname or nname in iname):
            if imaker and nmaker and not (imaker in nmaker or nmaker in imaker):
                continue  # 제조사가 확실히 다르면 같은 제품 아님
            out.append(Match("C", n, ["제품명 일부"], ["제조사·바코드가 없어 같은 제품인지 알 수 없어요 — 포장의 제조사·바코드를 확인해 주세요"]))
    return sorted(out, key=lambda m: m.level)


def visible_notices(db: Session, user: User) -> list[RecallNotice]:
    """실제 공고(I0490)는 모두에게, 모의 공고(MOCK)는 시연 계정에만."""
    q = sa.select(RecallNotice)
    if user.demo_seeded_at is None:
        q = q.where(RecallNotice.source == "I0490")
    return list(db.scalars(q))


def notice_dict(n: RecallNotice) -> dict:
    return {"source": SOURCE_LABEL[n.source], "mock": n.source == "MOCK", "product_name": n.product_name, "maker": n.maker,
            "barcode": n.barcode, "mnf_date": n.mnf_date, "expiry": n.expiry, "reason": n.reason, "food_type": n.food_type,
            "grade": n.grade, "registered": n.registered, "method": n.method,
            "url": None if n.source == "MOCK" else OFFICIAL_URL, "fetched_at": n.fetched_at.isoformat()}
