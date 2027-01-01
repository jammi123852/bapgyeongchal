"""M6.1 효과 검증 — 고정 사례 v2(docs/m61/eval/scenarios_v2.json, LOCK 확인)를 실제 서비스 함수로 실행한다.

python scripts/m61/eval_v2.py dev    # 개발용 사례(스크립트 점검)
python scripts/m61/eval_v2.py final  # 최종 평가(1회). 결과를 본 뒤 규칙·사례를 고치지 않는다.

방식(같은 사례 기록에서 각 방식이 쓰는 정보만 꺼내 비교):
  B0  기존 소비기한·식품 관리 규칙 — 원인 근거 없음(구분 0)
  B1  잠복기(T) / B2 T+증상(S) / B3 T+S+식품군(F)          ← m6_mechanism.compare 의 축
  BC8 기존 C8 실제 코드(symptom_m11.analyze, mode C8·base C6·증상 비교 켬)의 원인별 근거(잠복기 단계·증상·식품군)
  B4  B3 + 원인별 발생 조건(생식·덜 익힘 C, 조리도구·조리 후 취급 X — 기록에서). 보관 이력 없음
  B5  B4 + 구매·조리·보관·섭취 시간 이력(조리 후 보관 H·남은 음식 R·조리 전 원재료 P, 섭취 시점 기준으로 자름)
  B6  B5 + 원인 쌍 중심 질문(사례의 oracle 답, 없으면 '모르겠어요')  /  B6S B5 + M6 원래 질문 정책(전체 후보 분할) — 질문 정책 비교용
  BC8M BC8 근거 + B5 의 발생 조건 축(C·H·R·X·P)을 실험적으로 붙인 것(기존 C8 순위는 바꾸지 않음)
'구분됨' = 두 원인의 근거 방향(지지 + / 상충 x / 근거 없음 -)이 한 축 이상에서 다름. 원인을 맞혔다는 뜻이 아니다.
추가로 '섭취 시점으로 자르지 않은 M6 방식(B5noCut)'의 미래 정보 누출 수, 행동 추천 사례의 M6(백업 코드) vs M6.1 오류 수를 센다.
"""
import csv
import hashlib
import importlib.util
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from app.models import SymptomLog  # noqa: E402
from app.services import m6_mechanism as MM  # noqa: E402
from app.services import storage_m6 as S  # noqa: E402
from app.services import symptom_m11 as C8  # noqa: E402
from app.services.foodborne_kb import load_kb  # noqa: E402

SC = ROOT / "docs/m61/eval/scenarios_v2.json"
LOCK = (ROOT / "docs/m61/eval/scenarios_v2.LOCK").read_text().split()[0]
OUT = ROOT / "outputs/m61/eval"
NOW = datetime(2026, 11, 29, 18, 0, tzinfo=UTC)
LEVELS = {"B1": ["T"], "B2": ["T", "S"], "B3": ["T", "S", "F"], "B4": ["T", "S", "F", "C", "X"], "B5": ["T", "S", "F", "C", "H", "R", "X", "P"]}
NAME_OF = {"RICE_GRAIN": "밥", "MEAT": "돼지고기", "POULTRY": "닭고기", "EGG": "계란", "SEAFOOD": "굴", "VEGETABLE_FRUIT": "양상추", "DAIRY": "우유"}
KB = load_kb()


def t(h):
    return NOW - timedelta(hours=h)


def leftover_changes(m):
    cook = m.get("cook")
    ch = [S.Change("ROOM", t(cook), t(cook), "USER_GIVEN", "cook")] if cook is not None else []
    for x in m.get("post", []):
        ch.append(S.Change(x[0], t(x[1]), t(x[1]), "USER_GIVEN", "leftover_event", x[2] if len(x) > 2 else None))
    return ch


def storage_codes(m, cut: bool):
    """조리 후 보관 상태 코드. cut=True 면 섭취 시점(가장 이른 때)까지만(M6.1), False 면 기준 시각 NOW 까지(M6 방식)."""
    if not m.get("leftover"):
        return set(), set(), False
    ch = leftover_changes(m)
    e = S.match_food(m["name"], cooked=True)
    lo, hi = t(m["eat"][0]), t(m["eat"][1])
    if not cut:
        r = S.evaluate(e, S.segments(ch, NOW), now=NOW, anchor=(t(m["cook"]), t(m["cook"]), ""), cooked=True)
        return {f["code"] for f in r["findings"]}, set(), False
    segs, n = S.segments_until(ch, lo)
    r = S.evaluate(e, segs, now=lo, anchor=(t(m["cook"]), t(m["cook"]), ""), cooked=True, unsure_changes=n)
    codes = {f["code"] for f in r["findings"]}
    maybe = set()
    if hi != lo:
        segs2, n2 = S.segments_until(ch, hi)
        maybe = {f["code"] for f in S.evaluate(e, segs2, now=hi, anchor=(t(m["cook"]), t(m["cook"]), ""), cooked=True, unsure_changes=n2)["findings"]} - codes
    prompt = len(segs) > 1 and segs[0].location == "ROOM" and (segs[0].dur()[1] or 99) < 2 and segs[1].location in ("FRIDGE", "FREEZER")
    return codes, maybe, prompt


def raw_codes(m):
    if not m.get("raw"):
        return None
    use = t(m["cook"])
    out = set()
    for r in m["raw"]:
        ch = [S.Change(x[0], t(x[1]), t(x[1]), "USER_GIVEN", "storage_event", x[2] if len(x) > 2 else None) for x in r["changes"]]
        segs, n = S.segments_until(ch, use)
        out |= {f["code"] for f in S.evaluate(S.match_food(r["name"]), segs, now=use, anchor=(None, None, ""), unsure_changes=n)["findings"]}
    return out


def build(s, level, cut=True):
    meals = []
    for m in s["meals"]:
        el = (max(0.0, m["eat"][1] - 0.0), max(0.0, m["eat"][0] - 0.0))  # 증상 = NOW → 경과(최소, 최대)
        el = (min(el), max(el))
        if level in ("B5", "B6", "B6S", "BC8M", "B5noCut"):
            st, mb, pr = storage_codes(m, cut)
            raw = raw_codes(m)
        else:
            st, mb, pr, raw = set(), set(), False, None
        meals.append(MM.Meal(m["key"], m["name"], el, set(m["groups"]), "ACTUAL", st, pr, leftover=bool(m.get("leftover")) and level in ("B5", "B6", "B6S", "BC8M", "B5noCut"),
                             contact=m.get("contact") if level not in ("B1", "B2", "B3") else None, storage_maybe=mb, raw_storage=raw))
    return MM.Case(set(s["symptoms"]), set(s.get("absent", [])), s.get("sick") if level not in ("B1", "B2", "B3") else None, meals, {})


def sig(res, cid, mk, axes):
    c = next(x for x in res["causes"] if x["id"] == cid)
    m = next(x for x in c["meals"] if x["key"] == mk)
    return tuple(MM.DIRECTION.get(m["axes"][a]["state"], "-") for a in axes)


def c8_sig(s):
    """기존 C8 실제 코드의 원인별 근거 방향."""
    log = SymptomLog(symptoms=list(s["symptoms"]), absent_symptoms=list(s.get("absent", [])), onset_precision="EXACT", occurred_at=NOW,
                     onset_earliest=NOW, onset_latest=NOW, severity=3, severity_scale=5)
    cands = []
    for m in s["meals"]:
        ings = [C8.Ingredient(NAME_OF[g], "ACTUAL") for g in m["groups"]] + [C8.Ingredient(n, "PLANNED") for n in m.get("planned", [])]
        cands.append(C8.Candidate(key=f"meal:{m['key']}", kind="meal", ref=m["key"], name=m["name"], record_at=t(m["eat"][1]),
                                  exposures=[C8.Exposure(t(m["eat"][0]), t(m["eat"][1]), "eaten")], ingredients=ings, intake="EATEN",
                                  planned_only=list(m.get("planned", []))))
    res = C8.analyze(cands, log, mode="C8", kb=KB, use_symptoms=True, base_for_c8="C6", now=NOW)
    tmap = {"T1": "+", "T2": "+", "T2N": "+", "T3": "+", "T4": "+", "T5": "x", "T6": "-"}
    smap = {"MATCH": "+", "PARTIAL": "+", "DIFFERENT": "x"}
    fmap = {"MATCH": "+", "NO_MATCH": "x"}
    out = {}
    for r in [x for layer in res.layers for x in layer] + list(res.time_unknown):
        mk = r.cand.ref
        for e in r.evidence:
            out[(e.cause_id, mk)] = (tmap.get(e.time, "-"), smap.get(e.symptom, "-"), fmap.get(e.food, "-"))
    return out


def ask_loop(s, policy):
    case = build(s, "B5")
    asked = []
    red = bool(s.get("red_flag"))
    for _ in range(len(MM.QUESTIONS) + 1):
        res = MM.compare(case, KB)
        q = MM.next_question(case, res, red) if policy == "PAIR" else MM.next_question_split(case, res, red)
        if q is None:
            break
        tgt = q.get("target") or s["meals"][0]["key"]
        m = next(x for x in s["meals"] if x["key"] == tgt)
        a = m.get("oracle", {}).get(q["id"], "DK")
        before = MM.compare(case, KB)
        case.answers[MM.answer_key(q["id"], tgt) if policy == "PAIR" else q["id"]] = a
        after = MM.compare(case, KB)
        # 다른 식사 상태가 바뀌었는지(잘못된 식사에 답 적용)
        wrong = 0
        for cb, ca in zip(before["causes"], after["causes"]):
            for mb, ma in zip(cb["meals"], ca["meals"]):
                if mb["key"] != tgt and mb["axes"] != ma["axes"]:
                    wrong += 1
        asked.append({"q": q["id"], "target": tgt, "answer": a, "wrong_meal_changes": wrong})
    return case, asked


def run_set(name, cases):
    rows, qrows, checks = [], [], []
    for s in cases:
        res = {lv: MM.compare(build(s, lv), KB) for lv in ("B1", "B2", "B3", "B4", "B5")}
        res["B5noCut"] = MM.compare(build(s, "B5noCut", cut=False), KB)
        c6, a6 = ask_loop(s, "PAIR")
        c6s, a6s = ask_loop(s, "SPLIT")
        res["B6"], res["B6S"] = MM.compare(c6, KB), MM.compare(c6s, KB)
        c8 = c8_sig(s)
        n_in = len([c for c in MM.mech()["causes"] if c["analysis_scope"] == "IN_KB"])
        checks.append({"case": s["id"], "check": "no_exclusion", "ok": all(len(r["causes"]) == n_in for r in res.values()), "state": ""})
        for a, b in s.get("pairs", []):
            mk = s["meals"][0]["key"]
            row = {"set": name, "case": s["id"], "cat": s["cat"], "pair": f"{a}|{b}", "B0": False}
            for lv in ("B1", "B2", "B3", "B4", "B5"):
                row[lv] = sig(res[lv], a, mk, LEVELS[lv]) != sig(res[lv], b, mk, LEVELS[lv])
            row["B6"] = sig(res["B6"], a, mk, LEVELS["B5"]) != sig(res["B6"], b, mk, LEVELS["B5"])
            row["B6S"] = sig(res["B6S"], a, mk, LEVELS["B5"]) != sig(res["B6S"], b, mk, LEVELS["B5"])
            row["BC8"] = c8.get((a, mk)) != c8.get((b, mk))
            # 사후 분석 지표(최종 결과를 본 뒤 추가, 규칙·사례 변경 없음): 한쪽만 '지지(+)' 근거가 있는 축이 있을 때만 엄격 구분.
            # '대표 특징과 다름(x)' vs '근거 없음(-)' 차이만으로 갈린 것은 제외한다.
            for lv in ("B3", "B5", "B6"):
                ra = res[lv] if lv != "B6" else res["B6"]
                sa_, sb_ = sig(ra, a, mk, LEVELS["B5" if lv == "B6" else lv]), sig(ra, b, mk, LEVELS["B5" if lv == "B6" else lv])
                row[f"{lv}_strict"] = any((x == "+") != (y == "+") for x, y in zip(sa_, sb_))
            ext = ["C", "H", "R", "X", "P"]
            row["BC8M"] = (c8.get((a, mk)), sig(res["B5"], a, mk, ext)) != (c8.get((b, mk)), sig(res["B5"], b, mk, ext))
            exp = s["expect"].get("sep", {})
            row["expect"] = json.dumps(exp, ensure_ascii=False)
            row["expect_ok"] = all(row[k] == v for k, v in exp.items())
            rows.append(row)
        q_ok = None
        if "question" in s["expect"]:
            allowed = s["expect"]["question"]
            first = a6[0]["q"] if a6 else None
            q_ok = (first is None) if not allowed else (first in allowed)
        qrows.append({"set": name, "case": s["id"], "cat": s["cat"], "pair_policy_questions": len(a6), "pair_first": a6[0]["q"] if a6 else "",
                      "split_policy_questions": len(a6s), "split_first": a6s[0]["q"] if a6s else "", "question_expect_ok": q_ok,
                      "wrong_meal_changes": sum(x["wrong_meal_changes"] for x in a6), "answers": json.dumps(a6, ensure_ascii=False),
                      "unresolved_after_B6": json.dumps(MM.unresolved_pairs(c6, res["B6"]), ensure_ascii=False)})
        for mk, cid, code in s["expect"].get("no_match", []):
            for lv in ("B5", "B5noCut", "B6"):
                st = _state(res[lv], cid, mk, code)
                checks.append({"case": s["id"], "check": f"no_match {lv} {mk} {cid} {code}", "ok": st != "MATCH", "state": st})
        for mk, cid, code, want in s["expect"].get("must_state", []):
            st = _state(res["B5"], cid, mk, code)
            checks.append({"case": s["id"], "check": f"must_state B5 {mk} {cid} {code}={want}", "ok": st == want, "state": st})
        if s["expect"].get("unresolved"):
            checks.append({"case": s["id"], "check": "unresolved reported", "ok": bool(MM.unresolved_pairs(c6, res["B6"])), "state": ""})
    return rows, qrows, checks


def _state(res, cid, mk, code):
    c = next(x for x in res["causes"] if x["id"] == cid)
    m = next(x for x in c["meals"] if x["key"] == mk)
    if code in m["axes"]:
        return m["axes"][code]["state"]
    return next((cd["state"] for cd in m["conditions"] if cd["code"] == code), None)


def load_old():
    p = OUT / "old_m6/services/storage_m6.py"
    spec = importlib.util.spec_from_file_location("storage_m6_old", p)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["storage_m6_old"] = mod  # dataclass 가 모듈을 찾을 수 있게(1차 최종 실행은 이 줄이 없어 결과 출력 전에 멈춤)
    spec.loader.exec_module(mod)
    return mod


def safety(cases):
    old = load_old()
    out = []
    for s in cases:
        for tag, mod in (("M6", old), ("M6.1", S)):
            e = mod.match_food(s["name"], cooked=s.get("cooked", False))
            ch = [mod.Change(x[0], t(x[1]), t(x[1]), "USER_GIVEN", "storage_event", x[2] if len(x) > 2 else None) for x in s["changes"]]
            kw = dict(now=NOW, anchor=(t(s["changes"][0][1] + 1), t(s["changes"][0][1]), "구매"), recall_level=s.get("recall"), cooked=s.get("cooked", False))
            if "opened_h" in s:
                kw["opened"] = True
                if tag == "M6.1":
                    kw["opened_at"] = (t(s["opened_h"]), t(s["opened_h"]))
            r = mod.evaluate(e, mod.segments(ch, NOW), **kw)
            acts = [a["code"] for a in r["actions"]]
            errs = []
            if s["first"] and (not acts or acts[0] != s["first"]):
                errs.append(f"첫 행동 {acts[:1]} ≠ {s['first']}")
            if s["first"] is None and acts and acts[0] in ("DISCARD", "DO_NOT_EAT_SUGGESTED", "RECALL_CHECK", "DO_NOT_EAT"):
                errs.append(f"근거 없는 폐기·섭취 금지 {acts[0]}")
            bad = set(acts) & set(s["forbid"])
            if bad:
                errs.append(f"금지 행동 {sorted(bad)}")
            if s.get("map") and (e or {}).get("id") != s["map"]:
                errs.append(f"매핑 {(e or {}).get('id')} ≠ {s['map']}")
            if s.get("finding") and s["finding"] not in {f["code"] for f in r["findings"]}:
                errs.append(f"{s['finding']} 없음")
            out.append({"case": s["id"], "version": tag, "name": s["name"], "map": (e or {}).get("id"), "actions": " ".join(acts), "errors": "; ".join(errs),
                        "n_errors": len(errs)})
    return out


def main():
    which = sys.argv[1] if len(sys.argv) > 1 else "dev"
    raw = SC.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == LOCK, "사례가 고정 이후 바뀌었어요"
    data = json.loads(raw)
    rows, qrows, checks = run_set(which, data[which])
    sf = safety(data["safety"]) if which == "final" else []
    d = OUT / which
    d.mkdir(parents=True, exist_ok=True)
    for fn, rs in (("pairs.csv", rows), ("questions.csv", qrows), ("checks.csv", checks), ("safety.csv", sf)):
        if rs:
            with open(d / fn, "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=list(rs[0].keys()))
                w.writeheader()
                w.writerows(rs)
    lv = ["B0", "B1", "B2", "B3", "BC8", "B4", "B5", "B6", "B6S", "BC8M"]
    summ = {"set": which, "lock": LOCK, "pairs": len(rows), "separated": {k: sum(r[k] for r in rows) for k in lv},
            "pair_expect_ok": sum(r["expect_ok"] for r in rows),
            "separated_strict_posthoc": {k: sum(r[f"{k}_strict"] for r in rows) for k in ("B3", "B5", "B6")},
            "checks_ok": sum(c["ok"] for c in checks), "checks": len(checks),
            "future_leak_B5noCut": sum(1 for c in checks if c["check"].startswith("no_match B5noCut") and not c["ok"]),
            "future_leak_B5": sum(1 for c in checks if c["check"].startswith("no_match B5 ") and not c["ok"]),
            "questions_pair": sum(q["pair_policy_questions"] for q in qrows), "questions_split": sum(q["split_policy_questions"] for q in qrows),
            "question_expect_ok": sum(1 for q in qrows if q["question_expect_ok"]), "question_expect_n": sum(1 for q in qrows if q["question_expect_ok"] is not None),
            "wrong_meal_changes": sum(q["wrong_meal_changes"] for q in qrows),
            "safety_errors": {v: sum(x["n_errors"] for x in sf if x["version"] == v) for v in ("M6", "M6.1")} if sf else None,
            "safety_cases_with_error": {v: sum(1 for x in sf if x["version"] == v and x["n_errors"]) for v in ("M6", "M6.1")} if sf else None}
    (d / "summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summ, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
