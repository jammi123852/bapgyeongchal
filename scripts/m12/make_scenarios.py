"""M1.2 모의 시나리오: 완전한 가상 식사 이력 → 일부를 가린 앱 기록. val 20 · test 60 (Q5~Q8 구현·결과 확인 전 고정).

    .venv/bin/python scripts/m12/make_scenarios.py   → docs/m12/eval/{scenarios_val,scenarios_test,truth_val,truth_test}.json + LOCK.txt

구성 (작성 기준 docs/m12/eval/SCENARIO_RULES.md)
- 섭취(intake) = 실제로 먹은 한 번. 각 섭취는 recorded(앱에 남았는지) · recall(질문받으면 기억하는 정도) 를 가진다.
  recall: full(이름·시각) / date(이름·날짜) / name(이름만) / late(처음엔 이름만, 시각을 따로 물으면 기억) / none(기억 못 함)
- 구매(purchase)·조리(cook)는 앱 기록 여부(recorded)를 따로 가진다. 조리의 실제 섭취는 기본적으로 앱에 확인 기록이 없다.
- 정답 섭취 시각 = 이야기 원인의 식약처 전체 잠복기 안 고정 시드 균등 추출(또는 상황 정의). 일반 범위는 쓰지 않는다.
- 유형 A~T(요청서 11절) 템플릿을 사람이 정의하고, 음식·시각은 시드로 바꾼다. val 은 유형마다 1개(시드 val-*),
  test 는 유형마다 3개(시드 test-*·다른 음식 조합). 같은 템플릿의 변형이므로 '완전히 다른 사례 60개'가 아니다(한계).
- 질문 엔진은 이 파일과 정답 파일을 읽지 않는다. 평가 스크립트(eval_m12.py)와 모의 사용자(sim_user.py)만 읽는다.
"""

from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs/m12/eval"

FULL = {"SA": (0.5, 8), "BCE": (1, 5), "BCD": (8, 15), "CP": (6, 24), "SAL": (6, 72), "VP": (4, 96),
        "NORO": (10, 50), "CAMPY": (24, 240), "EHEC": (24, 216)}
# 이야기용 음식: (이름, 원인 이야기, 종류)
HOME = [("계란말이", "SAL", "HOME"), ("제육볶음", "CP", "HOME"), ("잡채", "SA", "HOME"), ("된장국", "BCD", "HOME"),
        ("김치볶음밥", "BCE", "HOME"), ("두부조림", "SA", "HOME"), ("콩나물국", "BCD", "HOME"), ("감자조림", "CP", "HOME")]
OUTS = [("치킨", "CAMPY", "DELIVERY"), ("초밥", "VP", "EAT_OUT"), ("수제 버거", "EHEC", "EAT_OUT"), ("짜장면", "BCD", "DELIVERY"),
        ("회덮밥", "VP", "EAT_OUT"), ("굴국밥", "NORO", "EAT_OUT"), ("떡볶이", "SA", "DELIVERY"), ("순대국", "CP", "EAT_OUT"),
        ("육회비빔밥", "EHEC", "EAT_OUT"), ("쌀국수", "SAL", "EAT_OUT")]
SNACKS = [("편의점 김밥", "SA", "SNACK"), ("크림빵", "SA", "SNACK"), ("아이스라떼", "SAL", "SNACK"), ("햄 샌드위치", "SA", "SNACK"),
          ("컵과일", "NORO", "SNACK"), ("요거트 스무디", "SAL", "SNACK")]
FRIDGE = [("우유", "SAL"), ("요거트", "SAL"), ("훈제연어", "VP"), ("계란", "SAL"), ("닭가슴살", "CAMPY"), ("치즈", "SAL"),
          ("햄", "CP"), ("두부", "SA")]
SAFE = [("바나나", "NORO"), ("사과", "NORO"), ("귤", "NORO"), ("토스트", "BCE"), ("라면", "BCE"), ("시리얼", "BCE")]
COOKS = [("닭볶음탕", "CP", ["닭볶음탕용 닭", "감자"], ["닭", "감자", "당근", "양파"]),
         ("카레라이스", "CP", ["돼지고기 앞다리", "감자", "당근"], ["돼지고기", "감자", "당근", "양파", "밥"]),
         ("계란볶음밥", "BCE", ["계란", "햇반"], ["계란", "밥", "대파"]),
         ("미역국", "EHEC", ["국거리 소고기", "미역"], ["소고기", "미역", "마늘"]),
         ("김밥", "SA", ["햄", "계란", "단무지"], ["김", "밥", "햄", "계란", "단무지", "시금치"]),
         ("닭죽", "SAL", ["닭가슴살", "쌀"], ["닭", "쌀", "대파"])]


class B:
    """시나리오 하나를 만드는 도우미."""

    def __init__(self, sid: str, typ: str, rng: random.Random):
        self.r = rng
        self.s = {"id": sid, "type": typ, "onset_ago_h": 2, "precision": "EXACT", "symptoms": ["DIARRHEA", "STOMACH_PAIN"],
                  "absent": [], "contact_with_sick": None, "purchases": [], "cooks": [], "intakes": [],
                  "user": {"confident": True}, "truth": [], "expected_abstain": None, "note": ""}
        self.n = 0
        self.used: set[str] = set()

    def pick(self, pool):
        free = [x for x in pool if x[0] not in self.used] or pool
        x = self.r.choice(free)
        self.used.add(x[0])
        return x

    def draw(self, cause: str) -> float:
        lo, hi = FULL[cause]
        return round(self.r.uniform(lo, hi), 1)

    def other_h(self, lo=3, hi=150) -> float:
        return round(self.r.uniform(lo, hi), 1)

    def intake(self, name, h, src="meal", origin="HOME", recorded=True, recall="full", **kw) -> str:
        self.n += 1
        iid = f"{self.s['id']}-I{self.n:02d}"
        self.s["intakes"].append({"iid": iid, "name": name, "h": h, "src": src, "origin": origin, "recorded": recorded,
                                  "recall": recall, **kw})
        return iid

    def purchase(self, name, expiry=None) -> str:
        pid = f"P{len(self.s['purchases']) + 1}"
        self.s["purchases"].append({"pid": pid, "name": name, **({"expiry": expiry} if expiry is not None else {})})
        return pid

    def cook(self, recipe, h, uses, planned, recorded=True) -> str:
        cid = f"C{len(self.s['cooks']) + 1}"
        pids = [self.purchase(u) for u in uses]
        self.s["cooks"].append({"cid": cid, "recipe": recipe, "h": h, "uses": pids, "planned": planned, "recorded": recorded})
        return cid

    def fridge(self, name, h, cause=None, recorded=True, record_delay=0.0, recall="full", expiry=None) -> str:
        pid = self.purchase(name, expiry)
        return self.intake(name, h, src=f"fridge:{pid}", origin="HOME", recorded=recorded, recall=recall,
                           record_h=round(h - record_delay, 1))

    def fillers(self, k, recorded=True):
        for _ in range(k):
            x = self.pick(self.r.choice([HOME, SAFE, SNACKS]))
            self.intake(x[0], self.other_h(), origin=x[2] if len(x) > 2 else "HOME", recorded=recorded)


def t_A(b):  # 완전 기록
    name, cause, _ = b.pick(OUTS)
    b.s["truth"] = [b.intake(name, b.draw(cause), origin="EAT_OUT")]
    b.fillers(3)


def t_B(b):  # 일부 누락(원인 아님 1)
    name, cause, origin = b.pick(OUTS)
    b.s["truth"] = [b.intake(name, b.draw(cause), origin=origin)]
    b.fillers(3)
    n, _, o = b.pick(SNACKS)
    b.intake(n, b.other_h(5, 60), origin=o, recorded=False, recall="full")


def t_C(b):  # 정답 누락
    name, cause, origin = b.pick(OUTS)
    b.s["truth"] = [b.intake(name, b.draw(cause), origin=origin, recorded=False, recall=b.r.choice(["full", "date"]))]
    b.fillers(3)


def t_D(b):  # 원인 아닌 식사 누락
    name, cause, origin = b.pick(HOME)
    b.s["truth"] = [b.intake(name, b.draw(cause), origin=origin)]
    b.fillers(2)
    for _ in range(2):
        n, _, o = b.pick(OUTS)
        b.intake(n, b.other_h(), origin=o, recorded=False, recall="full")


def t_E(b):  # 모든 식사 누락
    name, cause, origin = b.pick(OUTS)
    b.s["truth"] = [b.intake(name, b.draw(cause), origin=origin, recorded=False, recall="full")]
    for _ in range(2):
        n, _, o = b.pick(HOME + SNACKS)
        b.intake(n, b.other_h(), origin=o, recorded=False, recall=b.r.choice(["full", "name"]))


def t_F(b):  # 같은 음식 반복 섭취(이름 같음, 시각 다름)
    name, cause, origin = b.pick(SNACKS)
    h = b.draw(cause)
    first = b.intake(name, round(h + b.r.uniform(30, 60), 1), origin=origin)
    second = b.intake(name, h, origin=origin)
    b.s["truth"] = [second if b.r.random() < 0.5 else first]
    if b.s["truth"] == [first]:  # 정답을 앞 섭취로 바꾸면 그 시각을 원인 범위에서 다시 뽑는다
        b.s["intakes"][-2]["h"] = b.draw(cause)
        b.s["intakes"][-1]["h"] = round(max(1.0, b.s["intakes"][-2]["h"] - b.r.uniform(20, 40)), 1)
    b.fillers(2)


def t_G(b):  # 같은 조리분 나눠 먹음
    recipe, cause, uses, planned = b.pick(COOKS)
    h_true = b.draw(cause)
    cook_h = round(h_true + b.r.uniform(20, 40), 1)
    cid = b.cook(recipe, cook_h, uses, planned)
    b.intake(recipe, round(cook_h - 0.5, 1), src=f"cook:{cid}", recorded=False, recall="full")
    b.s["truth"] = [b.intake(recipe, h_true, src=f"cook:{cid}", origin="LEFTOVER", recorded=False, recall="full")]
    b.fillers(2)


def t_H(b):  # 서로 다른 구매 단위(같은 이름)
    name, cause = b.pick(FRIDGE)
    a = b.fridge(name, round(b.other_h(80, 140), 1), expiry=-1)  # 같은 이름, 다른 구매분
    t = b.fridge(name, b.draw(cause), expiry=5)
    b.s["truth"] = [t if b.r.random() < 0.6 else a]
    if b.s["truth"] == [a]:
        b.s["intakes"][-2]["h"] = b.draw(cause)
        b.s["intakes"][-2]["record_h"] = b.s["intakes"][-2]["h"]
        b.s["intakes"][-1]["h"] = b.s["intakes"][-1]["record_h"] = round(b.other_h(3, 10), 1)
    b.fillers(2)


def t_I(b):  # 조리했지만 먹지 않음
    recipe, _, uses, planned = b.pick(COOKS)
    b.cook(recipe, b.other_h(10, 40), uses, planned)
    name, cause, origin = b.pick(OUTS)
    b.s["truth"] = [b.intake(name, b.draw(cause), origin=origin)]
    b.fillers(2)


def t_J(b):  # 실제 섭취 시각 누락(냉장고 기록이 늦게 눌림, 날짜만 기억)
    name, cause = b.pick(FRIDGE)
    h = b.draw(cause)
    b.s["truth"] = [b.fridge(name, h, record_delay=min(h - 1, round(b.r.uniform(10, 30), 1)), recall="date")]
    b.fillers(3)


def t_K(b):  # 기록 안 된 외식·배달·간식(정답)
    name, cause, origin = b.pick(OUTS + SNACKS)
    b.s["truth"] = [b.intake(name, b.draw(cause), origin=origin, recorded=False, recall="full")]
    recipe, _, uses, planned = b.pick(COOKS)
    cid = b.cook(recipe, b.other_h(20, 60), uses, planned)
    b.intake(recipe, b.s["cooks"][-1]["h"] - 1, src=f"cook:{cid}", recorded=False, recall="full")
    b.fillers(2)


def t_L(b):  # 답변 불가
    name, cause, origin = b.pick(OUTS)
    b.s["truth"] = [b.intake(name, b.draw(cause), origin=origin, recorded=False, recall="none")]
    b.fillers(3)
    b.s["user"]["confident"] = False


def t_M(b):  # 부분 답변(이름만)
    name, cause, origin = b.pick(OUTS)
    b.s["truth"] = [b.intake(name, b.draw(cause), origin=origin, recorded=False, recall="name")]
    b.fillers(3)


def t_N(b):  # 음식 이외 원인
    b.s["contact_with_sick"] = "YES"
    b.s["symptoms"] = ["VOMITING", "DIARRHEA"]
    b.fillers(3)
    n, _, o = b.pick(SNACKS)
    b.intake(n, b.other_h(), origin=o, recorded=False, recall="full")
    b.s["expected_abstain"] = True


def t_O(b):  # 조회 기간 밖 식사 기록 존재
    b.intake(b.pick(HOME)[0], round(b.r.uniform(260, 400), 1))
    name, cause, origin = b.pick(OUTS)
    b.s["truth"] = [b.intake(name, b.draw(cause), origin=origin)]
    b.fillers(2)


def t_P(b):  # 같은 근거 여러 후보
    h = b.draw("VP")
    names = [b.pick(OUTS)[0] for _ in range(3)]
    ids = [b.intake(n, h, origin="EAT_OUT") for n in names]
    b.s["truth"] = [ids[0]]
    b.s["expected_abstain"] = True
    b.fillers(1)


def t_Q(b):  # 누락 없음, 기존 후보 확인(조리 섭취 시각)만 필요
    recipe, cause, uses, planned = b.pick(COOKS)
    h_true = b.draw(cause)
    cid = b.cook(recipe, round(h_true + b.r.uniform(24, 48), 1), uses, planned)
    b.s["truth"] = [b.intake(recipe, h_true, src=f"cook:{cid}", origin="LEFTOVER", recorded=False, recall="full")]
    b.fillers(3)


def t_R(b):  # 누락 식사 확인 하나로 충분(간식 정답, 기록 적음)
    name, cause, origin = b.pick(SNACKS)
    b.s["truth"] = [b.intake(name, b.draw(cause), origin=origin, recorded=False, recall="full")]
    b.fillers(1)


def t_S(b):  # 탐색 뒤 확인 필요(이름만 말하고 시각은 따로 물으면 기억)
    name, cause, origin = b.pick(OUTS)
    b.s["truth"] = [b.intake(name, b.draw(cause), origin=origin, recorded=False, recall="late")]
    recipe, _, uses, planned = b.pick(COOKS)
    cid = b.cook(recipe, b.other_h(20, 60), uses, planned)
    b.intake(recipe, b.s["cooks"][-1]["h"] - 2, src=f"cook:{cid}", recorded=False, recall="full")
    b.fillers(2)


def t_T(b):  # 기록 공백이 있지만 실제로 안 먹음(누락 없음)
    name, cause, origin = b.pick(HOME)
    b.s["truth"] = [b.intake(name, b.draw(cause), origin=origin)]
    for h in (b.other_h(3, 20), b.other_h(100, 150)):  # 중간 2~3일 공백
        b.intake(b.pick(SAFE)[0], h)


TEMPLATES = {k[2:]: v for k, v in globals().items() if k.startswith("t_") and callable(v)}


def finalize(s: dict) -> dict:
    window = [i for i in s["intakes"] if i["h"] <= 240]
    hidden = [i for i in window if not i["recorded"] and not i["src"].startswith("cook:")]
    total = [i for i in window if not i["src"].startswith("cook:")]
    ratio = len(hidden) / len(total) if total else 0
    s["missing_level"] = ("complete" if not hidden else "all" if len(hidden) == len(total)
                          else "low" if ratio <= 0.25 else "mid" if ratio <= 0.5 else "high")
    return s


def build(split: str, per_type: int) -> list[dict]:
    out = []
    for typ, fn in TEMPLATES.items():
        for k in range(per_type):
            sid = f"{'V' if split == 'val' else 'T'}{typ}{k + 1}"
            b = B(sid, typ, random.Random(f"m12-{split}-{typ}-{k}"))
            fn(b)
            out.append(finalize(b.s))
    return out


def dump(path: Path, obj) -> str:
    text = json.dumps(obj, ensure_ascii=False, indent=1)
    path.write_text(text, encoding="utf-8")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    if (OUT / "LOCK.txt").exists():
        raise SystemExit("이미 고정됨 — 새 버전으로 분리할 것")
    lines = []
    for split, per in (("val", 1), ("test", 3)):
        sc = build(split, per)
        truth = {s["id"]: {"truth": s.pop("truth"), "expected_abstain": s.pop("expected_abstain")} for s in sc}
        meta = {"version": "m12-v1", "frozen": "2026-11-28", "split": split, "rules": "docs/m12/eval/SCENARIO_RULES.md",
                "hours": "h = 증상 시작 기준 몇 시간 전에 실제로 먹었는지. record_h = 앱에 눌린 시각. cook.h = 조리 기록 시각"}
        lines.append(f"{dump(OUT / f'scenarios_{split}.json', {**meta, 'scenarios': sc})}  scenarios_{split}.json")
        lines.append(f"{dump(OUT / f'truth_{split}.json', truth)}  truth_{split}.json")
        print(split, len(sc), {lv: sum(s['missing_level'] == lv for s in sc) for lv in ('complete', 'low', 'mid', 'high', 'all')})
    for rel in ("docs/m12/EVAL_PROTOCOL.md",):
        lines.append(f"{hashlib.sha256((ROOT / rel).read_bytes()).hexdigest()}  {rel}")
    (OUT / "LOCK.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
