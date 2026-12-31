"""EXP-RECOVERY-02: 증상 경과(개별 증상 시간·현재/과거 위험 신호) + 상태별 식사 안내(실제 레시피 엔진·구매분 제외·외부 대안).

EXP-RECOVERY-01 연구 코드(~/sandbox/exp_recovery_01/scripts/recovery_core.py)를 제품용으로 다시 쓴 것. 진단·중증도 분류·치료 안내 아님.
고친 결함(BUG_FIX_AUDIT): ① 상태가 바뀌어도 후보가 그대로 → 상태마다 후보 구성 자체가 다름 ② 식욕 없음에도 음식 다수 → 음식 0·수분 먼저
③ 과거/현재 위험 신호 혼동 → 다시 확인한 기록으로만 '과거'가 되고, 의료진 확인 기록 없이는 안내 유지 ④ 설사 지속을 사건 시작부터 계산
→ 설사가 처음 관찰된 때(마지막 '없음' 확인 뒤)부터 ⑤ 잠복기 창 구매분 전부 제외 → 근거로 피하도록 안내된 구매분(C)만 제외, 시간상만(D)은 유지
⑥ 외부 메뉴 알레르기 고정 정보 의존 → 외부 메뉴는 항상 '실제 재료 미확인', 알레르기 등록 시 주문 전 확인 안내·안전 확정 안 함
⑨ 연구용 메뉴 16개 → 실제 레시피 엔진(recipes.match_recipe/_fridge, usable_items 결과) 재사용.

공식 근거(docs/exp_recovery_02/OFFICIAL_GUIDANCE_SOURCES.md): NIDDK 식중독·바이러스성 위장관염 식사·치료·증상, CDC 위험 신호(기존 앱 자료).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Sequence
from urllib.parse import quote

QUICK_KO = {"WORSE": "더 심해졌어요", "SAME": "비슷해요", "BETTER": "조금 나아졌어요", "RECOVERED": "괜찮아졌어요", "AGAIN": "다시 아파요"}
FLAG_KO = {"BLOODY_STOOL": "피 섞인 변", "HIGH_FEVER": "고열(약 38.9℃ 이상)", "DIARRHEA_OVER_3_DAYS": "3일 넘게 이어지는 설사",
           "LOOSE_6_PER_DAY": "하루 6번 이상 묽은 변", "SEVERE_PAIN": "심한 복통", "DEHYDRATION": "탈수 증상(소변 감소·어지러움)",
           "NEURO": "신경 증상(시야 흐림·말하기 어려움 등)"}
LOG_FLAG_CODES = {"BLOODY_STOOL"}  # 증상 기록(symptom_logs.symptoms) 안의 위험 신호 코드
STALE_H = 24.0  # 마지막 상태 확인이 이보다 오래되면 '지금 상태 모름'(기록 없는 날을 정상으로 보지 않음)
DIARRHEA_FLAG_H = 72.0  # CDC '3일 넘는 설사'


@dataclass
class Obs:
    """경과 기록 한 번. 기록 안 한 항목은 None = 모름('없음' 아님). red_check 가 None 이면 위험 신호를 이번에 다시 확인하지 않은 것."""
    observed_at: datetime
    entered_at: datetime
    quick: str | None = None
    pain: bool | None = None
    diarrhea: bool | None = None
    vomiting: bool | None = None
    loose_today: int | None = None
    appetite: bool | None = None
    can_drink: bool | None = None
    can_cook: bool | None = None
    red_check: tuple[str, ...] | None = None
    medical_checked: bool = False


@dataclass
class LogInfo:
    onset: datetime
    symptoms: tuple[str, ...]


@dataclass
class Timeline:
    as_of: datetime
    per_symptom: dict[str, dict]
    flags_now: list[str]
    flags_past: list[str]
    quick: str | None
    recovered_at: datetime | None
    recurred: bool
    last_obs_at: datetime | None
    appetite: bool | None
    can_drink: bool | None
    can_cook: bool | None
    vomiting_now: bool | None
    vomiting_obs_now: bool | None
    medical_checked: bool
    used_obs: int


def _visible(obs: Sequence[Obs], as_of: datetime) -> list[Obs]:
    """as_of 에 알 수 있었던 기록만(관찰·입력 모두 그 전) — 미래 정보 누출 방지. 관찰 시각 순."""
    return sorted([o for o in obs if o.observed_at <= as_of and o.entered_at <= as_of], key=lambda o: o.observed_at)


def _symptom(log: LogInfo, seen: list[Obs], attr: str, code: str, as_of: datetime, reset_at: datetime | None) -> dict:
    """개별 증상 시간. 시작 = (마지막 '없음' 확인·회복 기록 뒤) 처음 '있음'으로 관찰된 때. 사건 전체 시작으로 대신하지 않는다.
    observed_span_h = 처음~마지막 '있음' 관찰 사이(그 사이 기록이 없어도 '지속 확정'이 아니라 관찰된 최소 경과)."""
    pts: list[tuple[datetime, bool]] = []
    if code in log.symptoms and (reset_at is None or log.onset > reset_at):
        pts.append((log.onset, True))
    for o in seen:
        v = getattr(o, attr)
        if v is not None and (reset_at is None or o.observed_at > reset_at):
            pts.append((o.observed_at, v))
    pts.sort(key=lambda p: p[0])
    first = last = None
    last_absent = None
    for t, v in pts:
        if v:
            if first is None:
                first = t
            last = t
        else:
            last_absent, first, last = t, None, None
    latest = pts[-1] if pts else None
    if latest is None:
        status = "NONE_RECORDED"
    elif not latest[1]:
        status = "ABSENT"
    elif (as_of - latest[0]).total_seconds() / 3600 > STALE_H:
        status = "UNKNOWN_NOW"  # 마지막 '있음' 기록이 오래됨 — 지금도 있는지 모름(없다고 보지도 않음)
    else:
        status = "PRESENT"
    span = None if first is None else (last - first).total_seconds() / 3600
    return {"status": status, "first_seen": first, "last_seen": last, "last_absent": last_absent, "observed_span_h": span}


def timeline(log: LogInfo, obs: Sequence[Obs], as_of: datetime) -> Timeline:
    seen = _visible(obs, as_of)
    recovered_at, recurred = None, False
    for o in seen:
        if o.quick == "RECOVERED":
            recovered_at = o.observed_at
        elif o.quick == "AGAIN" and recovered_at is not None:
            recurred = True
    # 회복 기록 뒤 다시 아프면 그 뒤만 새 경과로 본다(같은 원인 확정 아님)
    reset = recovered_at if recurred else None
    per = {"DIARRHEA": _symptom(log, seen, "diarrhea", "DIARRHEA", as_of, reset),
           "VOMITING": _symptom(log, seen, "vomiting", "VOMITING", as_of, reset),
           "STOMACH_PAIN": _symptom(log, seen, "pain", "STOMACH_PAIN", as_of, reset)}
    # 위험 신호: 현재 = 마지막으로 다시 확인한 기록 이후에도 남은 것. 다시 확인하지 않았으면 이전 신호는 현재로 유지.
    now_flags: set[str] = set(c for c in log.symptoms if c in LOG_FLAG_CODES)
    past: set[str] = set()
    for o in seen:
        if o.red_check is not None:
            dropped = now_flags - set(o.red_check)
            past |= dropped
            now_flags = set(o.red_check) | (now_flags & set(o.red_check))
    loose = [(o.observed_at, o.loose_today) for o in seen if o.loose_today is not None]
    if loose:
        if loose[-1][1] >= 6:
            now_flags.add("LOOSE_6_PER_DAY")
        if any(v >= 6 for _, v in loose[:-1]) and loose[-1][1] < 6:
            past.add("LOOSE_6_PER_DAY")
    d = per["DIARRHEA"]
    if d["observed_span_h"] is not None and d["observed_span_h"] > DIARRHEA_FLAG_H:
        (now_flags if d["status"] == "PRESENT" else past).add("DIARRHEA_OVER_3_DAYS")
    past -= now_flags
    last = seen[-1] if seen else None
    latest = lambda a: next((getattr(o, a) for o in reversed(seen) if getattr(o, a) is not None), None)  # noqa: E731
    quick = next((o.quick for o in reversed(seen) if o.quick), None)
    return Timeline(as_of=as_of, per_symptom=per, flags_now=sorted(now_flags), flags_past=sorted(past), quick=quick,
                    recovered_at=recovered_at if not recurred else None, recurred=recurred, last_obs_at=last.observed_at if last else None,
                    appetite=latest("appetite"), can_drink=latest("can_drink"), can_cook=latest("can_cook"),
                    vomiting_now=per["VOMITING"]["status"] == "PRESENT", vomiting_obs_now=latest("vomiting"), medical_checked=any(o.medical_checked for o in seen),
                    used_obs=len(seen))


STATE_KO = {"A": "평상시", "B": "증상이 있지만 식사는 가능", "C": "식욕이 없거나 먹기 어려움", "D": "수분을 유지하기 어렵거나 구토가 이어짐",
            "E": "나아지는 중 · 식욕이 돌아옴", "F": "괜찮아졌다고 기록함", "G": "위험 신호 — 의료기관 확인이 먼저",
            "G_PAST": "이전에 기록한 위험 신호 — 의료진 확인 기록이 없어요", "H": "지금 상태 기록이 없어요"}


def service_state(tl: Timeline | None) -> str:
    """식사 안내용 서비스 상태(소비자용, 임상 중증도 아님). 점수·가중치 없음 — 순서대로 첫 조건."""
    if tl is None:
        return "A"
    if tl.flags_now:
        return "G"
    if tl.flags_past and not tl.medical_checked:
        return "G_PAST"
    if tl.last_obs_at is None or (tl.as_of - tl.last_obs_at).total_seconds() / 3600 > STALE_H:
        return "H"
    # 사후 수정(브라우저 확인 중 발견): 처음 증상 기록의 '구토'만으로 D 로 보지 않는다. 물을 마실 수 있다고 직접 답했으면 D 아님.
    # D = 물을 못 넘긴다고 기록 / 또는 경과 기록에서 구토가 다시 '있음'이고 악화·비슷·재발이며 마실 수 있다는 답이 없음
    if tl.can_drink is False or (tl.vomiting_obs_now and tl.quick in ("WORSE", "SAME", "AGAIN") and tl.can_drink is not True):
        return "D"
    if tl.quick == "RECOVERED":
        return "F"
    if tl.appetite is False:
        return "C"
    if tl.quick == "BETTER" and tl.appetite:
        return "E"
    return "B"


# ───────── 레시피 적합성(확인 가능한 재료만 — 영양 정보는 레시피 자료에 없어 '모름') ─────────
# 사후 수정(평가 run1 뒤): 김치(고춧가루 양념)·부침/전(기름에 지짐)을 놓쳐 증상 중 목록에 '김치전'이 남았음
SPICY = ("고춧가루", "고추장", "청양고추", "고추기름", "마라", "할라피뇨", "베트남고추", "와사비", "김치", "깍두기", "짬뽕")
FATTY = ("버터", "삼겹살", "베이컨", "마요네즈", "생크림", "휘핑크림", "라드", "돼지비계", "튀김가루")
CAFFEINE = ("커피", "에스프레소", "녹차가루", "말차")
FATTY_NAME = ("튀김", "까스", "커틀릿", "프라이드", "부침", "지짐")


def recipe_flags(recipe: Any) -> dict:
    keys = [str(i.get("key") or i.get("name") or "") for i in (recipe.ingredients or [])]
    has = lambda words: sorted({w for w in words for k in keys if w in k})  # noqa: E731
    nm = "".join((recipe.name or "").split())
    fat = has(FATTY) + [w for w in FATTY_NAME if w in nm] + (["전(지짐)"] if nm.endswith("전") and not nm.endswith("볶음전") else [])
    return {"spicy": has(SPICY), "fatty": fat, "caffeine": has(CAFFEINE)}


# 외부 메뉴: 메뉴 이름 + 일반 구성만 아는 상태. 실제 가게 재료·교차 접촉은 모른다(항상 UNVERIFIED).
EXTERNAL = [
    {"name": "흰죽", "typical": ("쌀",), "light": True},
    {"name": "계란죽", "typical": ("쌀", "계란"), "light": True},
    {"name": "닭죽", "typical": ("쌀", "닭고기"), "light": True},
    {"name": "맑은 미역국", "typical": ("미역", "간장"), "light": True},
    {"name": "바나나", "typical": ("바나나",), "light": True, "buy_only": True},
    {"name": "두부 백반", "typical": ("두부", "쌀", "대두"), "light": True},
    {"name": "김밥", "typical": ("쌀", "김", "계란", "햄"), "light": False},
    {"name": "비빔밥", "typical": ("쌀", "채소", "고추장", "계란"), "light": False, "spicy": True},
    {"name": "칼국수", "typical": ("밀가루", "멸치"), "light": False},
]


def external_options(state: str, allergies: Sequence[str]) -> list[dict]:
    light_only = state in ("B", "H")
    out = []
    for m in EXTERNAL:
        if light_only and (not m["light"] or m.get("spicy")):
            continue
        hit = [a for a in allergies if any(a in t or t in a for t in m["typical"])]
        if hit:
            continue  # 일반 구성에 등록한 알레르기 재료가 보통 들어가는 메뉴는 빼고, 나머지도 '확인 필요'로만
        routes = ["BUY"] if m.get("buy_only") else ["BUY", "DELIVERY"]
        out.append({"name": m["name"], "routes": routes, "search": m["name"],
                    "map_url": "https://map.naver.com/p/search/" + quote(m["name"]),
                    "allergen_status": "UNVERIFIED",
                    "check": ("주문 전 실제 원재료와 교차 접촉을 가게에 확인하세요(등록한 알레르기: " + ", ".join(allergies) + ")") if allergies
                    else "가게마다 재료가 달라요 — 실제 재료는 확인하지 않았어요",
                    "not_shown": "가게·가격·판매 여부·배달 가능 여부·위생은 확인하지 않아 표시하지 않아요"})
    return out


@dataclass
class Unit:
    """냉장고 구매분 하나와 공통 안전 정책 결과(food_policy). lot = 분석이 붙인 등급(C 근거로 피하도록 안내 · D 시간상만 관련 · None)."""
    item: Any
    policy: str  # NORMAL / PRIORITY / QUALITY / LABEL / RECALL / EXPIRED / DISCARD / VIOLATION / UNKNOWN
    lot: str | None = None


BLOCKED_POLICY = {"RECALL", "EXPIRED", "DISCARD", "VIOLATION"}
LOT_KO = {"A": "회수·공식 위험 확인", "B": "부적절한 보관 기록", "C": "이번 증상 분석에서 근거와 연결돼 증상이 있는 동안 피하도록 안내",
          "D": "시간상 관련될 수 있지만 구체적 근거 부족(추천에서 빼지 않음)", "E": "정보 부족 — 확인 필요", "F": "관련 근거 없음",
          "K": "이 구매분으로 만든 음식에서 조리 후 보관 문제가 확인됐어요. 남은 재료는 보관 상태와 소비기한을 따로 확인하세요"}


POST_COOK_AXES = {"H", "R"}


def lot_class(u: Unit) -> str:
    if u.policy == "RECALL":
        return "A"
    if u.policy in ("VIOLATION", "DISCARD", "EXPIRED"):
        return "B"
    if u.lot == "C":
        return "C"
    if u.policy == "UNKNOWN":
        return "E"
    if u.lot == "K":
        return "K"
    if u.lot == "D":
        return "D"
    return "F"


AUDIENCE_NOTE = ("이 식사 안내는 일반 성인 기준이에요. 영유아·어린이는 먼저 의사와 상의하세요. "
                 "배나 항문이 심하게 아프면 식중독이 아닌 다른 문제일 수도 있으니 바로 진료를 받으세요. "
                 "65세 이상·임신 중·면역이 약하거나 다른 질환이 있다면 증상이 있을 때 바로 진료를 받아 보세요(미국 NIDDK). "
                 "의료진에게 받은 식사 지침이 있으면 그 지침이 우선이에요.")


def meal_guide(state: str, tl: Timeline | None, recipes: Sequence[Any], units: Sequence[Unit], allergies: Sequence[str],
               today: date, limit: int = 5) -> dict:
    """상태별 식사 안내. 집 메뉴는 기존 레시피 엔진(match_recipe·_fridge)에 '쓸 수 있는 구매분'만 넣어 만든다 →
    같은 식재료의 다른 구매분이 있으면 자동으로 그 구매분을 쓰고, 없으면 '더 필요한 재료'가 된다(이름만 같아도 안전하다고 보지 않음)."""
    from app.services.recipes import _fridge, match_recipe

    guidance: list[str] = []
    fluids = None
    excluded = [{"unit": str(u.item.id), "name": u.item.custom_name, "class": lot_class(u), "why": LOT_KO[lot_class(u)]}
                for u in units if lot_class(u) in ("A", "B", "C", "E")]
    kept_d = [{"unit": str(u.item.id), "name": u.item.custom_name, "why": LOT_KO["D"]} for u in units if lot_class(u) == "D"]
    kept_k = [{"unit": str(u.item.id), "name": u.item.custom_name, "why": LOT_KO["K"]} for u in units if lot_class(u) == "K"]
    res = {"state": state, "state_ko": STATE_KO[state], "guidance": guidance, "fluids": None, "home": [], "external": [],
           "excluded_units": excluded, "kept_time_related_units": kept_d, "check_separately_units": kept_k, "allergies": list(allergies), "why_same": None,
           "nutrition_note": "레시피 자료에 영양 정보가 없어 지방·열량은 확인하지 않았어요. 재료 이름으로 확인할 수 있는 것만 봐요."}
    # FINAL-QA: 적용 범위. 나이·임신·면역 정보를 받지 않으므로 '고위험군 아님'으로 보지 않고 모든 상태에 같은 안내를 붙인다.
    # 근거: NIDDK Symptoms & Causes of Food Poisoning — 고령·임신부·면역저하·다른 질환이 있는 성인은 증상이 있으면 바로 진료,
    # 영아·어린이는 망설이지 말고 의사에게 연락(원문 사본 ~/sandbox/exp_recovery_01/docs/web/g4.txt).
    res["audience_note"] = AUDIENCE_NOTE
    if state == "G":
        guidance.append("위험 신호가 있어요 — 음식보다 의료기관 확인이 먼저예요")
        return res
    if state == "G_PAST":
        guidance.append("이전에 위험 신호를 기록했어요. 의료진에게 확인받지 않았다면 먼저 진료를 받아 보세요(지금 괜찮아도 안내를 유지해요)")
    if state == "D":
        guidance.append("물도 넘기기 어렵거나 구토가 이어지면 진료를 받아 보세요. 지금은 음식보다 수분이 먼저예요")
        res["fluids"] = "물·이온음료·맑은 국물을 한 모금씩 자주. 그래도 넘기지 못하면 의료기관으로"
        return res
    if state == "H":
        guidance.append("지금 상태를 아직 기록하지 않았어요. 아래 위험 신호가 있으면 먼저 진료를 받고, 상태를 기록하면 더 맞게 보여 드려요")
    if state in ("B", "C", "E", "H", "G_PAST"):
        fluids = "물·이온음료·맑은 국물로 수분을 조금씩 자주 보충하세요. 심한 설사·탈수 증상이 있거나 고령·면역저하면 경구수분보충액도 방법이에요"
    res["fluids"] = fluids
    if state == "C":
        guidance.append("먹기 어려우면 억지로 드시지 않아도 돼요. 수분을 먼저 챙기고, 식욕이 돌아오면 다시 보여 드려요")
        return res
    if state == "G_PAST" and (tl is None or tl.quick not in ("RECOVERED", "BETTER")):
        return res
    # 집에서 만들기: 실제 레시피 엔진
    usable = [u.item for u in units if lot_class(u) in ("D", "F", "K")]
    fridge = _fridge(usable, today)
    symptomatic = state in ("B", "H")
    home = []
    removed = 0
    cook_ok = not (tl is not None and tl.can_cook is False)
    if cook_ok and fridge:
        for r in recipes:
            s = match_recipe(r, fridge)
            if not s.uses:
                continue
            names = [str(i.get("key") or i.get("name") or "") for i in (r.ingredients or [])]
            if any(a and any(a in n for n in names) for a in allergies):
                continue
            fl = recipe_flags(r)
            if symptomatic and (fl["spicy"] or fl["fatty"] or fl["caffeine"]):
                removed += 1
                continue
            need = [m for m in s.missing if not m.optional]
            home.append({"recipe_id": str(r.id), "name": r.name, "uses": [{"unit": str(u.item.id), "name": u.item.custom_name} for u in s.uses],
                         "missing": [m.name for m in need], "fully_owned": not need, "flags": fl,
                         "time_related_units": [str(u.item.id) for u in s.uses if any(str(u.item.id) == k["unit"] for k in kept_d)]})
        home.sort(key=lambda h: (len(h["missing"]), -len(h["uses"]), h["name"]))
        res["pool"] = {"candidates": len(home), "removed_by_symptom_filter": removed,
                       "why": ("증상이 있는 동안 매운 양념·기름진 재료가 확인되는 메뉴 " + str(removed) + "개를 뺐어요" if symptomatic else
                               "증상 때문에 빼는 메뉴는 없어요 — 위쪽 메뉴가 그대로라면 원래 부담이 적은 메뉴라서예요")}
        home = home[:limit]
    res["home"] = home
    res["external"] = external_options(state, allergies)
    reason = {"A": "평소 추천 — 공통 안전 정책을 지난 구매분만 써요",
              "B": "먹을 수 있는 만큼 — 매운 양념·기름진 재료가 들어간 메뉴는 증상이 있는 동안 뺐어요(일부 사람에게 설사를 악화시킬 수 있음, NIDDK). 제한식을 권하는 건 아니에요",
              "E": "식욕이 돌아오면 설사가 조금 남아 있어도 대개 평소 식사로 돌아갈 수 있어요(NIDDK). 기름진·매운 음식이 불편하면 피하세요",
              "F": "괜찮아졌다고 기록했어요 — 평소 식사. 이번 증상과 연결돼 피하도록 안내한 구매분은 계속 빼요",
              "H": "상태 기록 전이라 증상이 있다고 보고 매운·기름진 메뉴는 뺐어요",
              "G_PAST": "괜찮아졌다고 기록했지만 이전 위험 신호 확인이 먼저예요"}.get(state, "")
    res["reason"] = reason
    if not home:
        res["home_empty_reason"] = ("조리하기 어렵다고 기록했어요" if not cook_ok else
                                    "지금 쓸 수 있는 구매분으로 만들 수 있는 메뉴가 없어요 — 사서 먹기·배달 메뉴를 보세요")
    return res


def lots_from_overview(meals: Sequence[dict]) -> dict[str, str]:
    """배 아파요 결과(symptom_overview meals)에서 구매분 등급. 발생 조건까지 기록과 맞은(SPECIFIC) 섭취에 실제로 쓴 구매분 = C,
    시간상 비교 대상인 그 밖 섭취의 구매분 = D. 이름이 같아도 다른 구매분은 등급이 없다."""
    out: dict[str, str] = {}
    for m in meals:
        tr = m.get("trace") or {}
        ids = {str(x.get("item_id")) for x in tr.get("raw", []) if x.get("item_id")}
        if tr.get("direct") and tr["direct"].get("item_id"):
            ids.add(str(tr["direct"]["item_id"]))
        grade = "C" if m.get("status") == "SPECIFIC" or m.get("specific") else "D"
        # FINAL-IMPROVEMENT: 맞은 조건이 조리 후 단계(H·R)뿐이면 그 음식의 문제 — 원재료 구매분은 빼지 않고 '따로 확인'(K).
        # 원재료 보관·덜 익힘·조리도구(P·C·X)가 하나라도 맞으면 C 그대로. 단계 정보가 없는 예전 결과는 C 그대로(보수적).
        axes = set(m.get("handling_axes") or [])
        if grade == "C" and axes and axes <= POST_COOK_AXES:
            grade = "K"
        for i in ids:
            rank = {"C": 3, "K": 2, "D": 1}
            if rank[grade] > rank.get(out.get(i), 0):
                out[i] = grade
    return out
