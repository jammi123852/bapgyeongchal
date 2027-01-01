"""M1.2 질문 방식 비교 (모의 시나리오, 진단 성능 아님). 순위 모델은 M1.1 C8(섭취 단위)로 고정, 질문 방식만 바꾼다.

    .venv/bin/python scripts/m12/eval_m12.py --split val [--policies Q0,Q1,...] [--max 8]
    .venv/bin/python scripts/m12/eval_m12.py --split test --policies Q0,Q1,Q3,<선택>   # test 는 1회
- 시험 DB(TEST_DATABASE_URL)에 시나리오의 '앱 기록'만 넣는다(숨긴 식사·실제 시각·정답은 넣지 않음). 방식마다 SAVEPOINT 로 되돌린다.
- 엔진(app/services/*)은 정답·완전 이력을 받지 않는다. 답은 sim_user.SimUser 가 만든다.
결과: outputs/m12/eval/<split>/{steps.csv, summary.csv, by_type.csv, by_level.csv, run_meta.json}
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import statistics
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts/m12"))

import sqlalchemy as sa  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.enums import DiningType, InventoryStatus, RecipeSource, UserActionType  # noqa: E402
from app.models import InventoryItem, MealLog, Recipe, SymptomLog, User, UserAction  # noqa: E402
from app.services import m11_questions as M11  # noqa: E402
from app.services import m12_questions as M12  # noqa: E402
from app.services.foodborne_kb import load_kb  # noqa: E402
from app.services.symptom_check import check  # noqa: E402
from app.services.symptom_m11 import Fact, attach_m0, facts_from_db, load_candidates  # noqa: E402
from app.services.symptom_m12 import analyze12  # noqa: E402
from sim_user import SimUser  # noqa: E402

EVAL = ROOT / "docs/m12/eval"
OUT = ROOT / "outputs/m12/eval"
BUDGETS = (0, 1, 2, 3, 5, 8)
TZ = ZoneInfo("Asia/Seoul")


def check_lock() -> None:
    for line in (EVAL / "LOCK.txt").read_text().splitlines():
        digest, name = line.split()
        p = ROOT / name if name.startswith("docs/") else EVAL / name
        if hashlib.sha256(p.read_bytes()).hexdigest() != digest:
            sys.exit(f"고정본과 다름: {name}")


def build(db: Session, sc: dict, now: datetime):
    """앱에 남은 기록만 넣는다. 반환: user, log, onset, key→섭취 id 목록, cook key→C id."""
    user = User(email=f"eval12-{uuid.uuid4().hex}@test.local", password_hash="x")
    db.add(user)
    db.flush()
    onset = now - timedelta(hours=sc["onset_ago_h"])
    purchases = {p["pid"]: p for p in sc["purchases"]}
    key_to_iid: dict[str, list[str]] = {}
    key_to_cid: dict[str, str] = {}
    for c in sc["cooks"]:
        if not c["recorded"]:
            continue
        at = onset - timedelta(hours=c["h"])
        recipe = Recipe(source=RecipeSource.OWN, external_id=f"eval12-{uuid.uuid4().hex}", name=c["recipe"],
                        ingredients=[{"name": p, "key": p} for p in c["planned"]], fetched_at=now)
        db.add(recipe)
        db.flush()
        first = None
        for pid in c["uses"]:
            item = InventoryItem(user_id=user.id, custom_name=purchases[pid]["name"], status=InventoryStatus.CONSUMED)
            db.add(item)
            db.flush()
            a = UserAction(user_id=user.id, inventory_item_id=item.id, action_type=UserActionType.CONSUMED,
                           recipe_id=recipe.id, created_at=at)
            db.add(a)
            db.flush()
            first = first or a
        key = f"cook:{first.id}"
        key_to_cid[key] = c["cid"]
        key_to_iid[key] = [i["iid"] for i in sc["intakes"] if i["src"] == f"cook:{c['cid']}"]
    for i in sc["intakes"]:
        if not i["recorded"]:
            continue
        if i["src"].startswith("fridge:"):
            p = purchases[i["src"][7:]]
            at = onset - timedelta(hours=i.get("record_h", i["h"]))
            exp = (onset - timedelta(hours=i["h"])).astimezone(TZ).date() + timedelta(days=p["expiry"]) if "expiry" in p else None
            item = InventoryItem(user_id=user.id, custom_name=p["name"], expiry_date=exp, status=InventoryStatus.CONSUMED)
            db.add(item)
            db.flush()
            a = UserAction(user_id=user.id, inventory_item_id=item.id, action_type=UserActionType.CONSUMED, created_at=at)
            db.add(a)
            db.flush()
            key_to_iid[f"fridge:{a.id}"] = [i["iid"]]
        else:
            m = MealLog(user_id=user.id, name=i["name"], eaten_at=onset - timedelta(hours=i["h"]),
                        dining_type=DiningType.DINING_OUT if i["origin"] in ("EAT_OUT", "DELIVERY") else DiningType.UNKNOWN,
                        origin=i["origin"] if i["origin"] != "HOME" else None)
            db.add(m)
            db.flush()
            key_to_iid[f"meal:{m.id}"] = [i["iid"]]
    log = SymptomLog(user_id=user.id, occurred_at=onset, symptoms=sc["symptoms"], absent_symptoms=sc.get("absent", []),
                     severity=3, severity_scale=5, onset_precision="EXACT", contact_with_sick=sc.get("contact_with_sick"))
    db.add(log)
    db.flush()
    return user, log, onset, key_to_iid, key_to_cid


def unit_iids(r, key_to_iid: dict, sc: dict, onset: datetime) -> list[str]:
    """평가 전용: 섭취 단위 후보 → 숨은 섭취 id. 확인된 조리 섭취는 시각이 가장 가까운(1.5시간 안) 섭취."""
    base = r.cand.key.split("@")[0]
    ids = key_to_iid.get(base, [])
    if "@" in r.cand.key and r.cand.exposures and r.cand.exposures[0].lo is not None:
        t = r.cand.exposures[0].lo
        best = [i for i in sc["intakes"] if i["iid"] in ids and abs((onset - timedelta(hours=i["h"]) - t).total_seconds()) <= 5400]
        return [best[0]["iid"]] if best else []
    return ids


def snapshot(res, sc, truth: list[str], key_to_iid, onset, known_keys: set[str]) -> dict:
    groups = res.groups_for_eval()
    ids_groups = [[unit_iids(r, key_to_iid, sc, onset) for r in g] for g in groups]
    names = [[r.cand.name for r in g] for g in groups]
    tname = next((i["name"] for i in sc["intakes"] if i["iid"] in truth), None)

    def locate(pred):
        pos = 1
        for g in ids_groups:
            if any(pred(x) for x in g):
                return pos, len(g)
            pos += len(g)
        return None, None

    s_int = locate(lambda x: len(x) == 1 and x[0] in truth)
    s_cook = locate(lambda x: any(i in truth for i in x))
    pos, s_name = 1, (None, None)
    for g in names:
        if tname in g:
            s_name = (pos, len(g))
            break
        pos += len(g)
    flat = [x for g in ids_groups for x in g]
    all_ids = [i for x in flat for i in x]
    hidden = {i["iid"] for i in sc["intakes"] if not i["recorded"] and i["h"] <= 240
              and not (i["src"].startswith("cook:") and next(c for c in sc["cooks"] if f"cook:{c['cid']}" == i["src"])["recorded"])}
    restored = hidden & set(all_ids)
    unknown_units = [r.cand.key for g in groups for r in g if r.cand.key.split("@")[0] not in known_keys]
    dup = sum(1 for i in set(all_ids) if sum(1 for x in flat if x == [i]) > 1)
    excluded_ids = [i for r in res.excluded for i in key_to_iid.get(r.cand.key.split("@")[0], [])]
    n = sum(len(g) for g in groups)
    return {"int_start": s_int[0], "int_size": s_int[1], "cook_start": s_cook[0], "name_start": s_name[0],
            "name_size": s_name[1], "top_size": len(groups[0]) if groups else 0, "n_candidates": n,
            "restored": len(restored), "hidden": len(hidden), "unknown_units": len(unknown_units), "duplicates": dup,
            "truth_excluded": int(any(t in excluded_ids for t in truth) and not any(
                t in [i for x in flat for i in x] for t in truth)),
            "abstain": res.abstain, "sole_top": bool(groups) and len(groups[0]) == 1}


def rr(start, size):
    if start is None:
        return 0.0
    return statistics.mean(1 / r for r in range(start, start + size))


def fact_check(sess, sc, key_to_cid) -> tuple[int, int]:
    """확인된 사실 맞음/틀림: 조리분 섭취 여부·섭취 시각."""
    good = bad = 0
    for f in sess.facts:
        if f.fact_type != "INTAKE":
            continue
        cid = key_to_cid.get(f.key)
        if not cid:
            continue
        eats = [i for i in sc["intakes"] if i["src"] == f"cook:{cid}"]
        if f.status == "NOT_EATEN":
            good, bad = (good + 1, bad) if not eats else (good, bad + 1)
        elif f.status in ("EATEN", "PARTIAL"):
            good, bad = (good + 1, bad) if eats else (good, bad + 1)
    return good, bad


def run(split: str, policies: list[str], max_q: int) -> None:
    check_lock()
    scen = json.loads((EVAL / f"scenarios_{split}.json").read_text(encoding="utf-8"))["scenarios"]
    truth = json.loads((EVAL / f"truth_{split}.json").read_text(encoding="utf-8"))
    kb = load_kb()
    window = kb.window_hours
    engine = sa.create_engine(get_settings().test_database_url)
    rows = []
    with engine.connect() as conn:
        tx = conn.begin()
        db = Session(bind=conn, join_transaction_mode="create_savepoint")
        now = datetime.now(UTC).replace(microsecond=0)
        for sc in scen:
            t = truth[sc["id"]]["truth"]
            user, log, onset, key_to_iid0, key_to_cid = build(db, sc, now)
            mode_kw = {"now": now}
            for pol in policies:
                nested = conn.begin_nested()
                key_to_iid = dict(key_to_iid0)
                known = set(key_to_iid)
                sim = SimUser(sc, onset, window, key_to_cid, key_to_iid)

                def load():
                    cs = load_candidates(db, user)
                    attach_m0(cs, check(db, user, log, now=now, window=timedelta(hours=window)).suspects)
                    return cs

                sess = M12.Session(load(), list(facts_from_db(db, user)))
                burden = {"taps": 0, "time_inputs": 0, "new_meals": 0, "ingredient_picks": 0, "dk": 0}
                step = 0
                last_q = None
                while True:
                    res = analyze12(sess.records(), log, now=now)
                    snap = snapshot(res, sc, t, key_to_iid, onset, known)
                    good, bad = fact_check(sess, sc, key_to_cid)
                    rows.append({"split": split, "scenario": sc["id"], "type": sc["type"], "level": sc["missing_level"],
                                 "policy": pol, "step": step, "asked": last_q or "", "truth": "|".join(t),
                                 "truth_initially_recorded": int(any(i["iid"] in t and i["recorded"] for i in sc["intakes"])
                                                                 or any(set(t) & set(v) for v in key_to_iid0.values())),
                                 "facts_good": good, "facts_bad": bad, **snap, **burden})
                    if step >= max_q:
                        break
                    q = M12.choose(pol, sess, res, log, {"mode": "C8", "base_for_c8": "C6", "use_symptoms": True, **mode_kw},
                                   onset, window)
                    if q is None:
                        break
                    a = sim.answer(q, sess)
                    burden["taps"] += 1
                    if q.qtype in ("EXPLORE", "MISSING"):
                        meals = list(a.meals) if isinstance(a, M12.XAnswer) else []
                        for m in meals:
                            ml = MealLog(user_id=user.id, name=m.name, eaten_at=m.lo or now, eaten_latest=m.hi,
                                         eaten_precision=m.precision, origin=m.origin, dining_type=DiningType.UNKNOWN)
                            db.add(ml)
                            db.flush()
                            key_to_iid[f"meal:{ml.id}"] = [m.tag]
                            known.add(f"meal:{ml.id}")
                            burden["new_meals"] += 1
                            burden["time_inputs"] += int(m.lo is not None)
                        if q.qtype == "EXPLORE":
                            M12.apply_explore(sess, q, a, onset, window, add_meal=lambda m: None)
                            sess.added = []  # 새 식사는 DB 에 넣었으므로 load() 로 다시 읽는다
                        else:  # M1.1 원본 '기록 안 한 식사' 질문
                            sess.asked.append(q.qid)
                            sess.facts.append(Fact("session", "ASKED", status="YES" if meals else "DK", question_id=q.qid))
                        burden["dk"] += int(a.value == "DK")
                        sess.base = load()
                    elif q.qtype == "TIME_UNKNOWN":
                        if a.value == "ENTER":
                            M12.apply_time_unknown(sess, q, a.times)
                            burden["time_inputs"] += len(a.times)
                        else:
                            sess.asked.append(q.qid)
                            burden["dk"] += 1
                    else:
                        M11.apply_answer(sess, q, a, new_key=lambda: str(uuid.uuid4()))
                        sess.kinds.append("CONFIRM")
                        burden["time_inputs"] += len(a.times)
                        burden["ingredient_picks"] += len(a.ingredients)
                        burden["dk"] += int(a.value == "DK")
                    last_q = q.qid
                    step += 1
                nested.rollback()
        db.close()
        tx.rollback()
    out = OUT / split
    out.mkdir(parents=True, exist_ok=True)
    write(out / "steps.csv", rows)
    summary = summarize(rows, policies)
    write(out / "summary.csv", summary)
    for key, fname in (("type", "by_type.csv"), ("level", "by_level.csv")):
        groups = sorted({r[key] for r in rows})
        write(out / fname, [{key: g, **s} for g in groups for s in summarize([r for r in rows if r[key] == g], policies)])
    (out / "run_meta.json").write_text(json.dumps({"split": split, "policies": policies, "max_q": max_q,
                                                   "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
                                                   "lock": (EVAL / "LOCK.txt").read_text()}, ensure_ascii=False, indent=1))
    for s in summary:
        if s["budget"] in (5,):
            print({k: s[k] for k in ("policy", "budget", "N_truth", "N_out", "retained_int", "retained_out",
                                     "found_out", "restored", "hidden", "MRR_int", "MRR_name", "top_size", "questions",
                                     "complete_questions", "truth_excluded", "unknown_units", "duplicates", "facts_good",
                                     "facts_bad", "taps", "time_inputs", "new_meals", "no_truth_sole")})


def summarize(rows: list[dict], policies: list[str]) -> list[dict]:
    out = []
    by: dict[tuple, list[dict]] = {}
    for r in rows:
        by.setdefault((r["policy"], r["scenario"]), []).append(r)
    for pol in policies:
        cases = [v for (p, _), v in by.items() if p == pol]
        if not cases:
            continue
        for b in BUDGETS:
            snaps = [c[min(b, len(c) - 1)] for c in cases]
            tr = [s for s in snaps if s["truth"]]
            out_ = [s for s in tr if not s["truth_initially_recorded"]]
            nt = [s for s in snaps if not s["truth"]]
            comp = [c for c in cases if c[0]["level"] == "complete"]
            out.append({
                "policy": pol, "budget": b, "N": len(snaps), "N_truth": len(tr), "N_out": len(out_), "N_none": len(nt),
                "retained_int": sum(s["int_start"] not in (None, "") for s in tr),
                "retained_out": sum(s["int_start"] not in (None, "") for s in out_),
                "found_out": sum(s["cook_start"] not in (None, "") for s in out_),
                "restored": sum(s["restored"] for s in snaps), "hidden": sum(s["hidden"] for s in snaps),
                "sole_top1_int": sum(s["sole_top"] and s["int_start"] == 1 for s in tr),
                "joint_top1_int": sum(s["int_start"] == 1 for s in tr),
                "joint_top1_name": sum(s["name_start"] == 1 for s in tr),
                "MRR_int": round(statistics.mean(rr(s["int_start"], s["int_size"]) for s in tr), 3) if tr else None,
                "MRR_name": round(statistics.mean(rr(s["name_start"], s["name_size"]) for s in tr), 3) if tr else None,
                "top_size": round(statistics.mean(s["top_size"] for s in snaps), 2),
                "candidates": round(statistics.mean(s["n_candidates"] for s in snaps), 2),
                "abstain": sum(bool(s["abstain"]) for s in snaps),
                "no_truth_sole": sum(s["sole_top"] for s in nt),
                "questions": round(statistics.mean(min(b, len(c) - 1) for c in cases), 2),
                "complete_questions": round(statistics.mean(min(b, len(c) - 1) for c in comp), 2) if comp else None,
                "truth_excluded": sum(s["truth_excluded"] for s in snaps),
                "unknown_units": sum(s["unknown_units"] for s in snaps), "duplicates": sum(s["duplicates"] for s in snaps),
                "facts_good": sum(s["facts_good"] for s in snaps), "facts_bad": sum(s["facts_bad"] for s in snaps),
                "taps": sum(s["taps"] for s in snaps), "time_inputs": sum(s["time_inputs"] for s in snaps),
                "new_meals": sum(s["new_meals"] for s in snaps), "ingredient_picks": sum(s["ingredient_picks"] for s in snaps),
                "dk": sum(s["dk"] for s in snaps),
            })
    return out


def write(path: Path, rows: list[dict]) -> None:
    keys = list(rows[0])
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", required=True, choices=("val", "test"))
    ap.add_argument("--policies", default=",".join(M12.POLICIES))
    ap.add_argument("--max", type=int, default=8)
    a = ap.parse_args()
    run(a.split, a.policies.split(","), a.max)
