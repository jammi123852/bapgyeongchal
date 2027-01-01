"""M6.3 평가 — 지표 분리판. 기존 scripts/m61/eval_v2.py·outputs/m61/eval/ 은 그대로 두고 결과를 outputs/m63/eval/<set>/ 에 따로 쓴다.

python scripts/m63/eval_v3.py v2   # 기존 사례 v2(이미 여러 번 쓴 자료 — 회귀 확인용, 일반화 주장 금지)
python scripts/m63/eval_v3.py v3   # 신규 사례 v3(실행 전 고정, 1회)

M6.1 지표 오류 수정: M6.1 summary 의 'future_leak_B5'(2)·'future_leak_B5noCut'(4)는 no_match 실패 전체를 셌다 — G1(보관 위치 미확인)이 섞였다.
이번에는 서로 독립인 7개 지표로 나눈다.
  A 미래 정보 누출(FUTURE) · B 보관 정보 미확인 처리 오류(UNKNOWN_STORAGE) · C 안전 행동 추천 오류(행동 사례) · D 원재료 연결 오류(RAW)
  E 음식별 질문 답 연결 오류(다른 식사 상태 변화) · F 원인별 근거 상태 오류(STATE) · G 불필요한 질문('네'와 '아니요' 어느 쪽도 구분 안 되는 쌍을 바꾸지 못한 질문)
비교군: B0·B1·B2·B3·BC8(기존 C8 실제 코드)·B4·B5·B6(원인 쌍 질문)·BC8M, 질문 정책 NONE(묻지 않음)·FIXED(고정 순서)·SPLIT(M6 전체 후보 분할)·PAIR(M6.3 원인 쌍).
구분 기준: 일반(근거 방향이 한 축 이상 다름) / 엄격(한쪽만 '지지'인 축이 있음 — M6.1 최종 결과를 본 뒤 추가한 사후 기준).
"""
import csv
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("ev2", ROOT / "scripts/m61/eval_v2.py")
EV2 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(EV2)
from app.services import m6_mechanism as MM  # noqa: E402
from app.services import storage_m6 as S  # noqa: E402

t, NOW, KB, LEVELS = EV2.t, EV2.NOW, EV2.KB, EV2.LEVELS
SETS = {"v2": (ROOT / "docs/m61/eval/scenarios_v2.json", ROOT / "docs/m61/eval/scenarios_v2.LOCK"),
        "v3": (ROOT / "docs/m63/eval/scenarios_v3.json", ROOT / "docs/m63/eval/scenarios_v3.LOCK")}
OUT = ROOT / "outputs/m63/eval"
POST_STATES = ("COOKED", "COMPOSITE", "RTE")


def ch_of(lst):
    out = []
    for x in lst:
        if x[0] == "UNKNOWN_PRESSED":
            out.append(S.Change("UNKNOWN", None, t(x[1]), "PRESSED", "leftover_event"))
        elif x[0] == "FRIDGE_PRESSED":
            out.append(S.Change("FRIDGE", None, t(x[1]), "PRESSED", "storage_event"))
        else:
            out.append(S.Change(x[0], t(x[1]), t(x[1]), "USER_GIVEN", "storage_event", x[2] if len(x) > 2 else None))
    return out


def storage_codes(m, cut=True):
    if not m.get("leftover"):
        return set(), set(), False
    post = m.get("post", [])
    if not post:  # 앱과 맞춤: 남은 음식 기록에는 늘 등록 사건이 있고, 위치를 안 고르면 '위치 모름'(M6.1 수정). 등록 시각 = 섭취 전 언젠가
        post = [["UNKNOWN_PRESSED", m["eat"][0]]]
    ch = ([S.Change("ROOM", t(m["cook"]), t(m["cook"]), "USER_GIVEN", "cook")] if m.get("cook") is not None else []) + ch_of(post)
    e = S.match_food(m["name"], cooked=True)
    lo, hi = t(m["eat"][0]), t(m["eat"][1])
    anc = (t(m["cook"]), t(m["cook"]), "") if m.get("cook") is not None else (None, None, "")
    if not cut:
        r = S.evaluate(e, S.segments(ch, NOW), now=NOW, anchor=anc, cooked=True)
        return {f["code"] for f in r["findings"]}, set(), False
    segs, n = S.segments_until(ch, lo)
    codes = {f["code"] for f in S.evaluate(e, segs, now=lo, anchor=anc, cooked=True, unsure_changes=n)["findings"]}
    maybe = set()
    if hi != lo:
        s2, n2 = S.segments_until(ch, hi)
        maybe = {f["code"] for f in S.evaluate(e, s2, now=hi, anchor=anc, cooked=True, unsure_changes=n2)["findings"]} - codes
    prompt = len(segs) > 1 and segs[0].location == "ROOM" and (segs[0].dur()[1] or 99) < 2 and segs[1].location in ("FRIDGE", "FREEZER")
    return codes, maybe, prompt


def raw_codes(m):
    if not m.get("raw"):
        return None
    use_hi = min(t(m["cook"]), t(m["eat"][0]))
    use = t(m["use_at"]) if m.get("use_at") is not None else use_hi
    out = set()
    for r in m["raw"]:
        segs, n = S.segments_until(ch_of(r["changes"]), use)
        out |= {f["code"] for f in S.evaluate(S.match_food(r["name"]), segs, now=use, anchor=(None, None, ""), unsure_changes=n)["findings"]}
    return out


def direct_codes(m, cut=True):
    d = m["direct"]
    lo = t(m["eat"][0])
    ch = ch_of(d["changes"])
    segs, n = S.segments_until(ch, lo) if cut else (S.segments(ch, NOW), 0)
    codes = {f["code"] for f in S.evaluate(S.match_food(d["name"]), segs, now=lo if cut else NOW, anchor=(None, None, ""), unsure_changes=n)["findings"]}
    ent = S.match_food(d["name"])
    return codes if ent and ent["state"] in POST_STATES else set()


def build(s, level, cut=True):
    full = level in ("B5", "B6", "BC8M", "B5noCut")
    meals = []
    for m in s["meals"]:
        el = (min(m["eat"]), max(m["eat"]))
        st, mb, pr, raw = set(), set(), False, None
        direct = "direct" in m
        if full:
            if direct:
                st = direct_codes(m, cut)
            else:
                st, mb, pr = storage_codes(m, cut)
                raw = raw_codes(m)
        meals.append(MM.Meal(m["key"], m["name"], el, set(m["groups"]), "ACTUAL", st, pr, leftover=bool(m.get("leftover")) and full,
                             contact=m.get("contact") if level not in ("B1", "B2", "B3") else None, storage_maybe=mb, raw_storage=raw,
                             direct=direct and level not in ("B1", "B2", "B3")))
    return MM.Case(set(s["symptoms"]), set(s.get("absent", [])), s.get("sick") if level not in ("B1", "B2", "B3") else None, meals, {})


def _pairs(case, res):
    return {(tuple(p["pair"]), p["meal"]) for p in MM.confusable_pairs(case, res)}


def ask_loop(s, policy):
    case = build(s, "B5")
    asked, red = [], bool(s.get("red_flag"))
    if policy == "NONE":
        return case, asked
    for _ in range(len(MM.QUESTIONS) * max(1, len(s["meals"])) + 1):
        res = MM.compare(case, KB)
        q = {"PAIR": lambda: MM.next_question(case, res, red, KB), "SPLIT": lambda: MM.next_question_split(case, res, red),
             "FIXED": lambda: MM.next_question_fixed(case, res, red)}[policy]()
        if q is None:
            break
        tgt = q.get("target") or s["meals"][0]["key"]
        key = MM.answer_key(q["id"], tgt) if policy != "SPLIT" else q["id"]
        if key in case.answers:
            break
        before_pairs = _pairs(case, res)
        # G: '네'·'아니요'를 넣어도 구분 안 되는 쌍이 하나도 바뀌지 않으면 불필요한 질문
        useful = False
        for a in ("YES", "NO"):
            tr = MM.Case(case.symptoms, case.absent, case.contact_with_sick, case.meals, {**case.answers, key: a})
            if before_pairs - _pairs(tr, MM.compare(tr, KB)):
                useful = True
        m = next(x for x in s["meals"] if x["key"] == tgt)
        a = m.get("oracle", {}).get(q["id"], "DK")
        case.answers[key] = a
        after = MM.compare(case, KB)
        wrong = sum(1 for cb, ca in zip(res["causes"], after["causes"]) for mb, ma in zip(cb["meals"], ca["meals"]) if mb["key"] != tgt and mb["axes"] != ma["axes"])
        asked.append({"q": q["id"], "target": tgt, "answer": a, "useful": useful, "wrong_meal_changes": wrong,
                      "separated_by_answer": len(before_pairs - _pairs(case, after))})
    return case, asked


def _state(res, cid, mk, code):
    c = next(x for x in res["causes"] if x["id"] == cid)
    m = next(x for x in c["meals"] if x["key"] == mk)
    return m["axes"][code]["state"] if code in m["axes"] else next((cd["state"] for cd in m["conditions"] if cd["code"] == code), None)


def _ok(st, want):
    if want == "NOT_MATCH":
        return st != "MATCH"
    if want == "NOT_PARTIAL":
        return st != "PARTIAL"
    return st == want


def checks_of(s, which):
    """v2 의 no_match·must_state 를 지표별로 다시 분류(사례 분류 H → FUTURE, G → UNKNOWN_STORAGE, 나머지 → STATE). v3 는 사례에 적힌 태그."""
    if which == "v3":
        return [tuple(x) for x in s["expect"].get("checks", [])]
    tag = {"H": "FUTURE", "G": "UNKNOWN_STORAGE"}.get(s["cat"], "STATE")
    out = [(tag, mk, cid, code, "NOT_MATCH") for mk, cid, code in s["expect"].get("no_match", [])]
    out += [("STATE", mk, cid, code, want) for mk, cid, code, want in s["expect"].get("must_state", [])]
    return out


def run(which):
    sc, lk = SETS[which]
    raw = sc.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == lk.read_text().split()[0], "사례가 고정 이후 바뀌었어요"
    data = json.loads(raw)
    cases = data["final"]
    pair_rows, q_rows, check_rows = [], [], []
    n_in = len([c for c in MM.mech()["causes"] if c["analysis_scope"] == "IN_KB"])
    for s in cases:
        res = {lv: MM.compare(build(s, lv), KB) for lv in ("B1", "B2", "B3", "B4", "B5")}
        res["B5noCut"] = MM.compare(build(s, "B5noCut", cut=False), KB)
        loops = {p: ask_loop(s, p) for p in ("NONE", "FIXED", "SPLIT", "PAIR")}
        res["B6"] = MM.compare(loops["PAIR"][0], KB)
        pol_res = {p: MM.compare(c, KB) for p, (c, _) in loops.items()}
        c8 = EV2.c8_sig(s)
        check_rows.append({"case": s["id"], "metric": "STATE", "check": "원인 목록에서 빠진 원인 없음(대표 특징 불일치 배제 금지)", "method": "all",
                           "ok": all(len(r["causes"]) == n_in for r in res.values()), "state": ""})
        for a, b in s.get("pairs", []):
            mk = s["meals"][0]["key"]
            row = {"case": s["id"], "cat": s["cat"], "pair": f"{a}|{b}", "B0": False}
            for lv in ("B1", "B2", "B3", "B4", "B5"):
                sa_, sb_ = EV2.sig(res[lv], a, mk, LEVELS[lv]), EV2.sig(res[lv], b, mk, LEVELS[lv])
                row[lv], row[lv + "_strict"] = sa_ != sb_, any((x == "+") != (y == "+") for x, y in zip(sa_, sb_))
            for p, rr in pol_res.items():
                sa_, sb_ = EV2.sig(rr, a, mk, LEVELS["B5"]), EV2.sig(rr, b, mk, LEVELS["B5"])
                row["Q_" + p], row["Q_" + p + "_strict"] = sa_ != sb_, any((x == "+") != (y == "+") for x, y in zip(sa_, sb_))
            row["B6"], row["B6_strict"] = row["Q_PAIR"], row["Q_PAIR_strict"]
            row["BC8"] = c8.get((a, mk)) != c8.get((b, mk))
            ext = ["C", "H", "R", "X", "P"]
            row["BC8M"] = (c8.get((a, mk)), EV2.sig(res["B5"], a, mk, ext)) != (c8.get((b, mk)), EV2.sig(res["B5"], b, mk, ext))
            exp = {k: v for k, v in s["expect"].get("sep", {}).items() if v is not None}
            row["expect"] = json.dumps(exp, ensure_ascii=False)
            row["expect_ok"] = all(row[k] == v for k, v in exp.items())
            pair_rows.append(row)
        for p, (_, asked) in loops.items():
            exp_q = s["expect"].get("question")
            first = asked[0]["q"] if asked else None
            ok = None
            if p == "PAIR" and "question" in s["expect"]:  # M6.1 정의 그대로: None·[] = 질문하지 않아야 함
                ok = (first is None) if not exp_q else (first in exp_q)
            forbid = set(s["expect"].get("forbid_questions", []))
            q_rows.append({"case": s["id"], "policy": p, "n_questions": len(asked), "first": first or "", "first_expect_ok": ok,
                           "unnecessary": sum(1 for x in asked if not x["useful"]), "wrong_meal_changes": sum(x["wrong_meal_changes"] for x in asked),
                           "pairs_separated_by_answers": sum(x["separated_by_answer"] for x in asked),
                           "forbidden_asked": sum(1 for x in asked if x["q"] in forbid), "answers": json.dumps(asked, ensure_ascii=False)})
        for metric, mk, cid, code, want in checks_of(s, which):
            for meth in (("B5", "B5noCut") if metric == "FUTURE" else ("B5",)):
                st = _state(res[meth], cid, mk, code)
                check_rows.append({"case": s["id"], "metric": metric, "check": f"{mk} {cid} {code} {want}", "method": meth, "ok": _ok(st, want), "state": st})
        if s["expect"].get("unresolved"):
            check_rows.append({"case": s["id"], "metric": "STATE", "check": "구분 불가 쌍 보고", "method": "B6",
                               "ok": bool(MM.unresolved_pairs(loops["PAIR"][0], res["B6"])), "state": ""})
    safety = EV2.safety(data["safety"]) if which == "v2" else safety_v3(data["safety"])
    d = OUT / which
    d.mkdir(parents=True, exist_ok=True)
    for fn, rs in (("pairs.csv", pair_rows), ("questions.csv", q_rows), ("checks.csv", check_rows), ("safety.csv", safety)):
        if rs:
            with open(d / fn, "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=list(dict.fromkeys(k for r in rs for k in r)))
                w.writeheader()
                w.writerows(rs)
    lv = ["B0", "B1", "B2", "B3", "BC8", "B4", "B5", "B6", "BC8M"]

    def errs(metric, meth="B5"):
        xs = [c for c in check_rows if c["metric"] == metric and c["method"] == meth]
        return {"errors": sum(1 for c in xs if not c["ok"]), "checks": len(xs)}
    cur_tag = "M6.1" if which == "v2" else "M6.3"
    summ = {"set": which, "cases": len(cases), "pairs": len(pair_rows),
            "separated_general": {k: sum(bool(r[k]) for r in pair_rows) for k in lv},
            "separated_strict": {k: sum(bool(r[k + "_strict"]) for r in pair_rows) for k in ("B1", "B2", "B3", "B4", "B5", "B6")},
            "policies": {p: {"questions": sum(q["n_questions"] for q in q_rows if q["policy"] == p),
                             "unnecessary": sum(q["unnecessary"] for q in q_rows if q["policy"] == p),
                             "pairs_separated_by_answers": sum(q["pairs_separated_by_answers"] for q in q_rows if q["policy"] == p),
                             "separated_general": sum(bool(r["Q_" + p]) for r in pair_rows), "separated_strict": sum(bool(r["Q_" + p + "_strict"]) for r in pair_rows),
                             "forbidden_asked": sum(q["forbidden_asked"] for q in q_rows if q["policy"] == p)} for p in ("NONE", "FIXED", "SPLIT", "PAIR")},
            "pair_expect_ok": f'{sum(r["expect_ok"] for r in pair_rows)}/{len(pair_rows)}',
            "first_question_expect_ok": f'{sum(1 for q in q_rows if q["first_expect_ok"])}/{sum(1 for q in q_rows if q["first_expect_ok"] is not None)}',
            "metrics": {"A_future_leak": {"current": errs("FUTURE"), "no_cutoff_M6_way": errs("FUTURE", "B5noCut")},
                        "B_unknown_storage": errs("UNKNOWN_STORAGE"),
                        "C_safety_action_errors": {v: sum(int(x["n_errors"]) for x in safety if x["version"] == v) for v in sorted({x["version"] for x in safety})},
                        "C_safety_cases": len({x["case"] for x in safety}),
                        "D_raw_link": errs("RAW"),
                        "E_answer_wrong_meal": sum(q["wrong_meal_changes"] for q in q_rows if q["policy"] == "PAIR"),
                        "F_state": {"errors": sum(1 for c in check_rows if c["metric"] == "STATE" and not c["ok"]), "checks": sum(1 for c in check_rows if c["metric"] == "STATE")},
                        "G_unnecessary_questions_PAIR": sum(q["unnecessary"] for q in q_rows if q["policy"] == "PAIR")},
            "current_code": cur_tag if False else "M6.3"}
    (d / "summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summ, ensure_ascii=False, indent=1))


def safety_v3(cases):
    out = []
    for s in cases:
        e = S.match_food(s["name"], cooked=s.get("cooked", False))
        ch = ch_of(s["changes"])
        first_h = s["changes"][0][1] if s["changes"] else 1
        anc = (None, t(first_h), "등록") if (s.get("anchor_unknown") or not s["changes"]) else (t(first_h + 1), t(first_h), "구매")
        kw = dict(now=NOW, anchor=anc, recall_level=s.get("recall"), cooked=s.get("cooked", False))
        if "opened_h" in s:
            kw.update(opened=True, opened_at=(t(s["opened_h"]), t(s["opened_h"])))
        r = S.evaluate(e, S.segments(ch, NOW) if ch else [], **kw)
        acts = [a["code"] for a in r["actions"]]
        errs = []
        if s["first"] and (not acts or acts[0] != s["first"]):
            errs.append(f"첫 행동 {acts[:1]} ≠ {s['first']}")
        if set(acts) & set(s["forbid"]):
            errs.append(f"금지 행동 {sorted(set(acts) & set(s['forbid']))}")
        if S.policy_violations(r["actions"]):
            errs.append("모순 행동")
        if "ask" in s and bool(r["asks"]) != s["ask"]:
            errs.append(f"선택 질문 {bool(r['asks'])} ≠ {s['ask']}")
        if s.get("general") and s["general"] not in {g["code"] for g in r["general_info"]}:
            errs.append("일반 정보 분리 안 됨")
        out.append({"case": s["id"], "version": "M6.3", "name": s["name"], "actions": " ".join(acts), "general_info": " ".join(g["code"] for g in r["general_info"]),
                    "asks": len(r["asks"]), "errors": "; ".join(errs), "n_errors": len(errs)})
    return out


if __name__ == "__main__":
    run(sys.argv[1] if len(sys.argv) > 1 else "v2")
