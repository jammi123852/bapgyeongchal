"""M1.1 비교 실험 (모의 시나리오, 진단 성능 아님).

    .venv/bin/python scripts/m11/eval_m11.py --split dev|val|test [--base C4] [--symptoms on|off]

- 시험 DB(TEST_DATABASE_URL)에 시나리오를 넣고 분석한 뒤 트랜잭션을 되돌린다(아무것도 남기지 않음).
- LOCK.txt 해시가 다르면 실행하지 않는다. test 정답은 truth_test.json 에서 이 스크립트만 읽는다(엔진·질문 코드는 정답을 받지 않음).
- 방법: C0 M0-original(as-is/fair/level) · C1 M0-extended(as-is/fair/level) · C2 M1-TSF · C3~C7(증상 켬/끔) · C8(기반 규칙 + 섭취 기록)
- 질문: Q0(없음)·Q1~Q4, 선택된 C8 위에서, 모의 사용자 답(sim)으로.
결과: outputs/m11/eval/<split>/{per_case.csv, summary.csv, questions.csv, questions_summary.csv, run_meta.json}
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts/m11"))

import sqlalchemy as sa  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.enums import DiningType, RecipeSource, UserActionType  # noqa: E402
from app.models import InventoryItem, MealFact, MealLog, Recipe, SymptomLog, User, UserAction  # noqa: E402
from app.services import m11_questions as Q  # noqa: E402
from app.services.foodborne_kb import load_kb  # noqa: E402
from app.services.symptom_check import WINDOW, check  # noqa: E402
from app.services.symptom_m1 import analyze as m1_analyze  # noqa: E402
from app.services.symptom_m11 import analyze, apply_facts, attach_m0, facts_from_db, load_candidates  # noqa: E402
from metrics import score_case, summarize  # noqa: E402

EVAL = ROOT / "docs/m11/eval"
DEV = ROOT / "docs/m1/eval/scenarios_v1.json"
OUT = ROOT / "outputs/m11/eval"


def check_lock() -> None:
    lock = {line.split()[1]: line.split()[0] for line in (EVAL / "LOCK.txt").read_text().splitlines() if line.strip()}
    for name, digest in lock.items():
        p = (EVAL / name).resolve() if not name.startswith("docs/") else ROOT / name
        if hashlib.sha256(p.read_bytes()).hexdigest() != digest:
            sys.exit(f"고정본과 다름: {name}")


def load_split(split: str) -> list[dict]:
    if split == "dev":  # 기존 v1 을 같은 형식으로 읽기만 한다(파일은 바꾸지 않음)
        old = json.loads(DEV.read_text(encoding="utf-8"))["scenarios"]
        out = []
        for s in old:
            foods = [{"k": f"f{i}", "name": m["name"], "kind": m["kind"], "h": m["hours"],
                      **({"expiry": m["expiry"]} if "expiry" in m else {})} for i, m in enumerate(s["meals"])]
            out.append({"id": s["id"], "tags": s["tags"], "onset_ago_h": s["onset_ago_h"], "precision": s["precision"],
                        "approx_h": s.get("approx_h"), "symptoms": s["symptoms"], "absent": s.get("absent", []),
                        "contact_with_sick": s.get("contact_with_sick"), "foods": foods, "sim": {}, "sim_missing": None,
                        "truth": s.get("truth"), "expected_abstain": None})
        return out
    data = json.loads((EVAL / f"scenarios_{split}.json").read_text(encoding="utf-8"))["scenarios"]
    if split == "test":
        truth = json.loads((EVAL / "truth_test.json").read_text(encoding="utf-8"))
        for s in data:
            s.update(truth[s["id"]])
    return data


def build(db: Session, sc: dict, now: datetime):
    user = User(email=f"eval-{uuid.uuid4().hex}@test.local", password_hash="x")
    db.add(user)
    db.flush()
    onset = now - timedelta(hours=sc["onset_ago_h"])
    zone = ZoneInfo(user.timezone or "Asia/Seoul")
    item_name, food_of_key = {}, {}  # M0·M1 이 보는 재고/식사 id → 음식 이름 / M1.1 후보 key → 시나리오 food k
    for f in sc["foods"]:
        at = onset - timedelta(hours=f["h"])
        if f["kind"] == "meal":
            m = MealLog(user_id=user.id, name=f["name"], eaten_at=at, features=f.get("features", []),
                        main_ingredients=f.get("ingr_recorded"), dining_type=DiningType.UNKNOWN)
            db.add(m)
            db.flush()
            item_name[str(m.id)] = f["name"]
            food_of_key[f"meal:{m.id}"] = f["k"]
        elif f["kind"] == "fridge":
            exp = at.astimezone(zone).date() + timedelta(days=f["expiry"]) if "expiry" in f else None
            item = InventoryItem(user_id=user.id, custom_name=f["name"], expiry_date=exp)
            db.add(item)
            db.flush()
            a = UserAction(user_id=user.id, inventory_item_id=item.id, action_type=UserActionType.CONSUMED, created_at=at)
            db.add(a)
            db.flush()
            item_name[str(item.id)] = f["name"]
            food_of_key[f"fridge:{a.id}"] = f["k"]
        else:
            recipe = Recipe(source=RecipeSource.OWN, external_id=f"eval-{uuid.uuid4().hex}", name=f["name"],
                            ingredients=[{"name": p} for p in f["planned"]], fetched_at=now)
            db.add(recipe)
            db.flush()
            first = None
            for used in f["used"]:
                exp = at.astimezone(zone).date() + timedelta(days=used["expiry"]) if "expiry" in used else None
                item = InventoryItem(user_id=user.id, custom_name=used["name"], expiry_date=exp)
                db.add(item)
                db.flush()
                a = UserAction(user_id=user.id, inventory_item_id=item.id, action_type=UserActionType.CONSUMED,
                               recipe_id=recipe.id, created_at=at)
                db.add(a)
                db.flush()
                first = first or a
                item_name[str(item.id)] = f["name"]
            food_of_key[f"cook:{first.id}"] = f["k"]
            intake = f.get("intake")
            if intake:  # 분석 전에 앱에 이미 남긴 섭취 기록
                if intake["status"] == "NOT_EATEN":
                    db.add(MealFact(user_id=user.id, record_kind="cook", record_ref=str(first.id), fact_type="INTAKE",
                                    status="NOT_EATEN"))
                for h in intake.get("eat_h", []):
                    t = onset - timedelta(hours=h)
                    db.add(MealFact(user_id=user.id, record_kind="cook", record_ref=str(first.id), fact_type="INTAKE",
                                    status="EATEN", time_precision="EXACT", eaten_earliest=t, eaten_latest=t))
    precision = sc["precision"]
    log = SymptomLog(user_id=user.id, occurred_at=onset if precision != "UNKNOWN" else now, symptoms=sc["symptoms"],
                     absent_symptoms=sc.get("absent", []), severity=3, severity_scale=5, onset_precision=precision,
                     contact_with_sick=sc.get("contact_with_sick"))
    if precision == "APPROX":
        w = timedelta(hours=sc["approx_h"])
        log.onset_earliest, log.onset_latest = onset - w, min(onset + w, now)
    db.add(log)
    db.flush()
    return user, log, onset, item_name, food_of_key


def collapse(groups: list[list[str]]) -> list[list[str]]:
    """같은 음식(요리의 재료·같은 이름)은 가장 앞 묶음에만 남긴다."""
    seen, out = set(), []
    for g in groups:
        g2 = [x for x in dict.fromkeys(g) if x not in seen]
        seen |= set(g2)
        if g2:
            out.append(g2)
    return out


def m0_groups(res, item_name, tie: str) -> list[list[str]]:
    order = res.suspects  # 기존 정렬 그대로
    if tie == "asis":
        groups = [[item_name[str(s.item_id)]] for s in order]
    else:
        groups, prev = [], None
        for s in order:
            sig = s.level if tie == "level" else (s.level, sum(r.code != "no_expiry" for r in s.reasons))
            if sig != prev:
                groups.append([])
                prev = sig
            groups[-1].append(item_name[str(s.item_id)])
    return collapse(groups)


def m1_groups(res, item_name) -> list[list[str]]:
    groups, prev = [], None
    for m in res.meals:
        if m.state == "NONE":
            continue
        if m.state != prev:
            groups.append([])
            prev = m.state
        key = m.record.food_key
        groups[-1].append(item_name.get(key) or item_name.get(key.split(":", 1)[-1]) or m.record.name)
    return collapse(groups)


def m11_groups(res) -> tuple[list[list[str]], list[str]]:
    return collapse([[r.cand.name for r in g] for g in res.groups_for_eval()]), [r.cand.name for r in res.excluded]


def sim_answer(q, sc, sess, food_of_key, onset) -> Q.Answer:
    """모의 사용자 대답 (정답이 아니라 sim 에 적은 '사용자가 아는 사실'만)."""
    if q.qtype == "MISSING":
        m = sc.get("sim_missing")
        return Q.Answer("ADD", new_meal=(m["name"], onset - timedelta(hours=m["h"]))) if m else Q.Answer("NO")
    k = food_of_key.get(q.key)
    s = sc.get("sim", {}).get(k, {}) if k else {}
    cand = next(c for c in sess.base + sess.added if c.key == q.key)
    if q.qtype == "EATEN":
        if s.get("eaten") == "NO":
            return Q.Answer("NO")
        if s.get("eaten") != "YES":
            return Q.Answer("DK")
        eh = s.get("eat_h")
        if isinstance(eh, list):
            return Q.Answer("LATER", times=tuple((onset - timedelta(hours=h),) * 2 for h in eh))
        return Q.Answer("LATER") if eh == "DK" else Q.Answer("YES_SAME")
    if q.qtype == "TIME":
        eh = s.get("eat_h")
        if eh == "DK":
            return Q.Answer("DK")
        if isinstance(eh, list):
            return Q.Answer("ENTER", times=tuple((onset - timedelta(hours=h),) * 2 for h in eh))
        if cand.kind == "fridge" or s.get("eaten") == "YES":
            return Q.Answer("SAME")
        return Q.Answer("DK")
    if q.qtype == "INGR":
        ing = s.get("ingr")
        if isinstance(ing, list):
            return Q.Answer("ENTER", ingredients=tuple(ing))
        if cand.kind == "cook" and "eaten" in s:  # 조리한 사람은 넣은 재료를 안다: 실제 쓴 냉장고 재료만
            return Q.Answer("ENTER", ingredients=tuple(i.name for i in cand.ingredients if i.basis == "ACTUAL"))
        return Q.Answer("DK")
    return Q.Answer("DK")


def run(split: str, base: str | None, symptoms: str | None) -> None:
    check_lock()
    scen = load_split(split)
    engine = sa.create_engine(get_settings().test_database_url)
    kb = load_kb()
    window = timedelta(hours=kb.window_hours)
    rows, qrows = [], []
    with engine.connect() as conn:
        tx = conn.begin()
        db = Session(bind=conn)
        now = datetime.now(UTC).replace(microsecond=0)
        for sc in scen:
            user, log, onset, item_name, food_of_key = build(db, sc, now)
            truth, exp_ab = sc.get("truth"), sc.get("expected_abstain")
            if exp_ab is None and (not truth or truth == "__UNRECORDED__"):
                exp_ab = True
            results: dict[str, tuple[list, list]] = {}
            for win_name, win in (("C0", WINDOW), ("C1", window)):
                r0 = check(db, user, log, now=now, window=win)
                for tie in ("asis", "fair", "level"):
                    results[f"{win_name}-M0-{tie}"] = (m0_groups(r0, item_name, tie), [])
            results["C2-M1-TSF"] = (m1_groups(m1_analyze(db, user, log, variant="TSF", now=now), item_name), [])
            cands = load_candidates(db, user)
            attach_m0(cands, check(db, user, log, now=now, window=window).suspects)
            facts = facts_from_db(db, user)
            sym_opts = [symptoms == "on"] if symptoms else [False, True]
            for us in sym_opts:
                tag = "sym" if us else "nosym"
                for mode in ("C3", "C4", "C5", "C6", "C7"):
                    results[f"{mode}-{tag}"] = m11_groups(analyze(cands, log, mode, use_symptoms=us, now=now))
                bases = [base] if base else ["C4", "C5", "C6", "C7"]
                for b in bases:
                    results[f"C8[{b}]-{tag}"] = m11_groups(analyze(apply_facts(cands, facts), log, "C8", use_symptoms=us,
                                                                   base_for_c8=b, now=now))
            for method, (groups, excluded) in results.items():
                s = score_case(groups, excluded, truth, exp_ab)
                rows.append({"split": split, "scenario": sc["id"], "tags": "|".join(sc["tags"]), "method": method,
                             "truth": truth, "start": s.start, "size": s.size, "n_candidates": s.n_candidates,
                             "top_size": s.top_size, "abstain": s.abstain, "expected_abstain": exp_ab,
                             "excluded": "|".join(excluded),
                             "order": " > ".join("[" + ", ".join(g) + "]" for g in groups), "_score": s})
            # 질문 평가 (base·symptoms 가 정해졌을 때만)
            if base and symptoms:
                mode_kw = {"mode": "C8", "use_symptoms": symptoms == "on", "base_for_c8": base, "now": now}
                for strat in ("Q0", "Q1", "Q2", "Q3", "Q4"):
                    sess = Q.Session(cands, list(facts))
                    res = analyze(sess.candidates(), log, **mode_kw)
                    step = 0
                    while True:
                        g, ex = m11_groups(res)
                        s = score_case(g, ex, truth if truth != "__UNRECORDED__" or not sess.added
                                       else (sc.get("sim_missing") or {}).get("name"), exp_ab)
                        qrows.append({"split": split, "scenario": sc["id"], "strategy": strat, "step": step,
                                      "asked": sess.asked[-1] if sess.asked else "", "top_size": s.top_size,
                                      "n_candidates": s.n_candidates, "truth_start": s.start, "truth_size": s.size,
                                      "retained": s.generated, "wrongly_excluded": s.wrongly_excluded,
                                      "abstain": s.abstain, "added": len(sess.added),
                                      "order": " > ".join("[" + ", ".join(x) + "]" for x in g), "_score": s})
                        if strat == "Q0" or step >= Q.MAX_QUESTIONS:
                            break
                        q = Q.choose(strat, sess, res, log, mode_kw, onset)
                        if q is None:
                            break
                        before = Q._outcome(res)
                        a = sim_answer(q, sc, sess, food_of_key, onset)
                        Q.apply_answer(sess, q, a, new_key=lambda: str(uuid.uuid4()))
                        res = analyze(sess.candidates(), log, **mode_kw)
                        step += 1
                        qrows[-1]["_next_changed"] = Q._outcome(res) != before
                        qrows[-1]["_next_answer"] = a.value
        db.close()
        tx.rollback()
    out = OUT / split
    out.mkdir(parents=True, exist_ok=True)
    summary = []
    for method in dict.fromkeys(r["method"] for r in rows):
        summary.append({"method": method, **summarize([r["_score"] for r in rows if r["method"] == method])})
    write(out / "per_case.csv", rows)
    write(out / "summary.csv", summary)
    if qrows:
        write(out / "questions.csv", qrows)
        write(out / "questions_summary.csv", q_summary(qrows))
    (out / "run_meta.json").write_text(json.dumps({
        "split": split, "base": base, "symptoms": symptoms, "kb_version": kb.version, "kb_sha": kb.sha256,
        "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "lock": (EVAL / "LOCK.txt").read_text()}, ensure_ascii=False, indent=1), encoding="utf-8")
    for s in summary:
        print({k: v for k, v in s.items() if k in ("method", "A_sole_top1_hit", "B_joint_top1_incl", "C_top_size_mean",
                                                   "D_top3_expected", "E_MRR_expected", "F_candidates_mean", "F_retained",
                                                   "G_abstain", "G_abstain_appropriate", "H_wrongly_excluded",
                                                   "I_no_truth_sole_pick")})


def q_summary(qrows: list[dict]) -> list[dict]:
    out = []
    for strat in dict.fromkeys(r["strategy"] for r in qrows):
        rs = [r for r in qrows if r["strategy"] == strat]
        by_case: dict[str, list[dict]] = {}
        for r in rs:
            by_case.setdefault(r["scenario"], []).append(r)
        row = {"strategy": strat, "n_cases": len(by_case)}
        for k in (0, 1, 2, 3, 5):
            snap = [c[min(k, len(c) - 1)] for c in by_case.values()]
            row[f"top_size_after_{k}"] = round(sum(r["top_size"] for r in snap) / len(snap), 3)
            row[f"cands_after_{k}"] = round(sum(r["n_candidates"] for r in snap) / len(snap), 3)
            row[f"truth_top1_after_{k}"] = sum(r["truth_start"] == 1 for r in snap)
            row[f"retained_after_{k}"] = sum(bool(r["retained"]) for r in snap)
            row[f"abstain_after_{k}"] = sum(bool(r["abstain"]) for r in snap)
        last = [c[-1] for c in by_case.values()]
        row["questions_mean"] = round(sum(len(c) - 1 for c in by_case.values()) / len(by_case), 2)
        row["mrr_final"] = round(sum(r["_score"].rr_expected for r in last if r["_score"].evaluable)
                                 / max(1, sum(r["_score"].evaluable for r in last)), 3)
        row["wrongly_excluded"] = sum(bool(r["wrongly_excluded"]) for r in last)
        asked = [r for r in rs if "_next_changed" in r]
        row["unnecessary"] = sum(not r["_next_changed"] for r in asked)
        row["dk_answers"] = sum(r["_next_answer"] == "DK" for r in asked)
        allq = [r["asked"] for c in by_case.values() for r in c if r["asked"]]
        row["repeated"] = sum(len(x) - len(set(x)) for x in [[r["asked"] for r in c if r["asked"]] for c in by_case.values()])
        row["added_cases"] = sum(c[-1]["added"] > 0 for c in by_case.values())
        row["total_questions"] = len(allq)
        out.append(row)
    return out


def write(path: Path, rows: list[dict]) -> None:
    keys = [k for k in rows[0] if not k.startswith("_")]
    for r in rows:
        for k in r:
            if k not in keys and not k.startswith("_"):
                keys.append(k)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", required=True, choices=("dev", "val", "test"))
    ap.add_argument("--base", choices=("C4", "C5", "C6", "C7"))
    ap.add_argument("--symptoms", choices=("on", "off"))
    a = ap.parse_args()
    if a.split == "test" and not (a.base and a.symptoms):
        sys.exit("test 는 val 에서 고른 --base 와 --symptoms 를 지정해 1회만 실행한다")
    run(a.split, a.base, a.symptoms)
