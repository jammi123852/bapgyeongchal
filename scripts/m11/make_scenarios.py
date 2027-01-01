"""M1.1 신규 모의 시나리오(val·test) 생성 — 한 번 만들고 sha256 을 LOCK 에 고정한다 (모델 비교 전).

작성 규칙 (docs/m11/eval/SCENARIO_RULES.md 에 같은 내용):
- 상황(이야기)은 사람이 직접 정의했다. 정답 식사는 이야기로 정하고, 정답 식사의 '증상 시작까지 경과 시간'은
  이야기에서 정한 원인의 식약처 2026 지침 '전체' 잠복기 범위 안에서 고정 시드 균등 추출(D())하거나 상황 정의로 고정했다.
  일반(대부분) 범위는 쓰지 않는다 — T1 규칙과 정답 시각이 같은 규칙에서 나오는 순환을 피하기 위해서.
- 다른 식사(오답 후보)의 시각·특징은 이야기로 정했다. 기존 M0 에 유리한 사례(기한 지난 정답), M1 에 유리한 사례,
  둘 다 풀 수 없는 사례(정답이 평범한 음식·동시 섭취)를 섞었다.
- sim = 질문을 받았을 때 모의 사용자가 할 대답(사용자가 아는 사실). '모름'도 미리 정했다. 질문 엔진은 정답이 아니라 이 대답만 본다.
- test 정답(truth, expected_abstain)은 truth_test.json 으로 분리한다. 평가 스크립트만 읽는다.
"""

from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs/m11/eval"

# 식약처 2026 지침 전체 잠복기 범위(시간) — 정답 시각 추출용. app/data/foodborne_causes.json MFDS_2026 행과 같은 값
FULL = {"SA": (0.5, 8), "BCE": (1, 5), "BCD": (8, 15), "CP": (6, 24), "SAL": (6, 72), "VP": (4, 96),
        "NORO": (10, 50), "CAMPY": (24, 240), "EHEC": (24, 216), "ETEC": (8, 44), "YERS": (72, 168)}

_rng: random.Random


def D(cause: str) -> float:
    lo, hi = FULL[cause]
    return round(_rng.uniform(lo, hi), 1)


def meal(k, name, h, **kw):
    return {"k": k, "name": name, "kind": "meal", "h": h, **kw}


def fridge(k, name, h, **kw):
    return {"k": k, "name": name, "kind": "fridge", "h": h, **kw}


def cook(k, name, h, used, planned=None, **kw):
    return {"k": k, "name": name, "kind": "cook", "h": h, "used": used, "planned": planned or [u["name"] for u in used], **kw}


def u(name, expiry=None):
    return {"name": name, **({"expiry": expiry} if expiry is not None else {})}


def sc(sid, tags, foods, symptoms, truth, *, absent=(), precision="EXACT", onset_ago_h=2, approx_h=None,
       contact=None, sim=None, sim_missing=None, expected_abstain=None, favors="", note=""):
    return {"id": sid, "tags": tags, "favors": favors, "note": note, "onset_ago_h": onset_ago_h, "precision": precision,
            "approx_h": approx_h, "symptoms": list(symptoms), "absent": list(absent), "contact_with_sick": contact,
            "foods": foods, "sim": sim or {}, "sim_missing": sim_missing,
            "truth": truth, "expected_abstain": expected_abstain}


def val():
    out = []
    global _rng
    def r(sid):
        global _rng
        _rng = random.Random(f"val-{sid}")
    r("V01"); out.append(sc("V01", ["short_incubation"], [
        meal("a", "아메리카노", 1), meal("b", "크림빵", D("SA"), features=["LONG_STORED"]), meal("c", "제육덮밥", 14),
        fridge("d", "바나나", 30), meal("e", "떡볶이", 40)], ["VOMITING", "NAUSEA"], "크림빵", absent=["FEVER"],
        favors="both", note="상온에 둔 빵"))
    r("V02"); out.append(sc("V02", ["mid_incubation"], [
        meal("a", "오징어무침", D("VP")), meal("b", "김치찌개", 10),
        cook("c", "계란볶음밥", 20, [u("계란"), u("햇반")], ["계란", "밥", "대파"]), fridge("d", "사과", 5),
        fridge("e", "우유", 48)], ["DIARRHEA", "STOMACH_PAIN", "FEVER"], "오징어무침", favors="M1"))
    r("V03"); out.append(sc("V03", ["over_72h", "expired_not_truth"], [
        meal("a", "닭갈비", 110), meal("b", "라면", 8), meal("c", "양배추 샐러드", 30),
        fridge("d", "요거트", 50, expiry=-2), meal("e", "참치김밥", 60)], ["DIARRHEA", "FEVER", "STOMACH_PAIN"], "닭갈비",
        favors="M1"))
    r("V04"); out.append(sc("V04", ["expired_not_truth"], [
        meal("a", "굴국밥", D("NORO")), fridge("b", "우유", 12, expiry=-4), meal("c", "토스트", 6),
        meal("d", "비빔밥", 26)], ["VOMITING", "DIARRHEA", "NAUSEA"], "굴국밥", favors="M1"))
    r("V05"); out.append(sc("V05", ["not_expired_truth", "raw_not_truth"], [
        fridge("a", "계란 장조림", D("SAL"), expiry=2), meal("b", "참치김밥", 4),
        meal("c", "연어초밥", 20, features=["RAW"]), meal("d", "순두부찌개", 30)],
        ["DIARRHEA", "FEVER", "STOMACH_PAIN"], "계란 장조림", favors="M1"))
    r("V06"); out.append(sc("V06", ["cooked_not_eaten"], [
        cook("a", "닭가슴살 샐러드", 18, [u("닭가슴살"), u("양상추")]), meal("b", "수제 햄버거", D("EHEC")),
        meal("c", "김치볶음밥", 10), fridge("d", "귤", 40)], ["DIARRHEA", "STOMACH_PAIN"], "수제 햄버거",
        sim={"a": {"eaten": "NO"}}, favors="intake"))
    r("V07"); out.append(sc("V07", ["cook_eat_differ"], [
        cook("a", "카레라이스", 60, [u("돼지고기 앞다리"), u("감자"), u("당근")], ["돼지고기", "감자", "당근", "양파", "밥"]),
        meal("b", "우동", 4), meal("c", "햄 샌드위치", 30), fridge("d", "바나나우유", 48)],
        ["DIARRHEA", "STOMACH_PAIN"], "카레라이스", favors="question", note="일요일에 끓이고 화요일에 데워 먹음"))
    out[-1]["sim"] = {"a": {"eaten": "YES", "eat_h": [D("CP")]}}
    r("V08"); out.append(sc("V08", ["eat_time_unknown"], [
        fridge("a", "훈제오리", 2), meal("b", "컵라면", 5), meal("c", "오이무침", 20), fridge("d", "요플레", 30)],
        ["DIARRHEA", "FEVER"], "훈제오리", sim={"a": {"eat_h": "DK"}}, favors="neither",
        note="먹고 한참 뒤에 '다 먹음'을 누름, 실제 시각 기억 안 남"))
    r("V09"); out.append(sc("V09", ["partial_symptoms"], [
        meal("a", "돈까스", D("BCD")), fridge("b", "우유", 3), meal("c", "쌀국수", 12), meal("d", "케이크", 22),
        meal("e", "김밥", 40)], ["STOMACH_PAIN"], "돈까스", favors="neither"))
    r("V10"); out.append(sc("V10", ["indistinguishable", "same_meal"], [
        meal("a", "초밥", 24), meal("b", "불고기", 24), meal("c", "잡채", 24), meal("d", "커피", 2)],
        ["DIARRHEA", "VOMITING"], "초밥", expected_abstain=True, favors="neither", note="뷔페"))
    r("V11"); out.append(sc("V11", ["non_food_cause"], [
        meal("a", "김밥", 10), meal("b", "된장국", 26), fridge("c", "귤", 40), meal("d", "쿠키", 3)],
        ["VOMITING", "DIARRHEA"], None, contact="YES", expected_abstain=True, favors="neither", note="가족 장염"))
    r("V12"); out.append(sc("V12", ["truth_not_recorded"], [
        fridge("a", "사과", 8), meal("b", "식빵", 20), fridge("c", "두유", 30)], ["DIARRHEA", "VOMITING"], "__UNRECORDED__",
        sim_missing={"k": "x", "name": "길거리 어묵", "h": 15}, expected_abstain=True, favors="question"))
    r("V13"); out.append(sc("V13", ["repeat_same_food"], [
        cook("a", "삼계탕", 70, [u("생닭"), u("찹쌀")]), meal("b", "떡볶이", 6), meal("c", "나물비빔밥", 20),
        fridge("d", "치즈", 45)], ["DIARRHEA", "FEVER", "STOMACH_PAIN"], "삼계탕", favors="question",
        note="끓여서 이틀에 나눠 먹음"))
    out[-1]["sim"] = {"a": {"eaten": "YES", "eat_h": [70, D("SAL")]}}
    r("V14"); out.append(sc("V14", ["purchase_units"], [
        fridge("a", "계란(10구, 11/20 구매)", 40, expiry=-1), fridge("b", "계란(30구, 11/25 구매)", D("SAL"), expiry=10),
        meal("c", "라면", 4), fridge("d", "오이", 30)], ["DIARRHEA", "FEVER"], "계란(30구, 11/25 구매)", favors="M1"))
    r("V15"); out.append(sc("V15", ["intake_recorded"], [
        cook("a", "제육볶음", 20, [u("돼지고기 앞다리"), u("양파")], intake={"status": "NOT_EATEN"}),
        meal("b", "회덮밥", D("VP")), meal("c", "김밥", 30), fridge("d", "사과", 6)],
        ["DIARRHEA", "STOMACH_PAIN", "FEVER"], "회덮밥", favors="intake"))
    return out


def test():
    out = []
    def r(sid):
        global _rng
        _rng = random.Random(f"test-{sid}")
    r("T01"); out.append(sc("T01", ["short_incubation"], [
        meal("a", "편의점 김밥", D("SA")), meal("b", "아이스라떼", 1), meal("c", "볶음우동", 20), fridge("d", "사과", 30),
        meal("e", "잡채", 50)], ["VOMITING", "NAUSEA", "STOMACH_PAIN"], "편의점 김밥", favors="both"))
    r("T02"); out.append(sc("T02", ["mid_incubation", "cook"], [
        cook("a", "에그 샌드위치", D("SAL"), [u("계란"), u("식빵")]), meal("b", "짜장면", 5), fridge("c", "우유", 15),
        meal("d", "비빔국수", 40), fridge("e", "토마토", 60)], ["DIARRHEA", "FEVER", "STOMACH_PAIN", "VOMITING"],
        "에그 샌드위치", favors="M1"))
    r("T03"); out.append(sc("T03", ["over_72h"], [
        meal("a", "수제 버거", 120, features=["UNDERCOOKED"]), meal("b", "콩나물국", 10), meal("c", "샐러드", 30),
        fridge("d", "우유", 50), meal("e", "김치찌개", 70)], ["DIARRHEA", "BLOODY_STOOL", "STOMACH_PAIN"], "수제 버거",
        favors="both"))
    r("T04"); out.append(sc("T04", ["over_72h", "expired_not_truth"], [
        meal("a", "닭꼬치", 150), meal("b", "라면", 6), meal("c", "김밥", 28), fridge("d", "요거트", 40, expiry=-3),
        meal("e", "돼지국밥", 80)], ["DIARRHEA", "FEVER", "STOMACH_PAIN"], "닭꼬치", favors="M1"))
    r("T05"); out.append(sc("T05", ["outside_typical_within_full"], [
        fridge("a", "계란말이", 66), meal("b", "참치마요 삼각김밥", 18), fridge("c", "우유", 24), meal("d", "제육덮밥", 30),
        fridge("e", "오렌지", 50)], ["DIARRHEA", "FEVER", "STOMACH_PAIN"], "계란말이", favors="M0",
        note="정답이 일반 범위 밖·전체 범위 안"))
    r("T06"); h = D("VP"); out.append(sc("T06", ["overlapping"], [
        meal("a", "오징어볶음", h), meal("b", "순대", round(h + 1, 1)), meal("c", "떡볶이", round(h - 1, 1)),
        meal("d", "커피", 3)], ["DIARRHEA", "STOMACH_PAIN"], "오징어볶음", favors="neither"))
    r("T07"); out.append(sc("T07", ["expired_not_truth", "raw_truth"], [
        fridge("a", "우유", 8, expiry=-5), meal("b", "크림파스타", 20), meal("c", "광어회", D("VP"), features=["RAW"]),
        meal("d", "김밥", 30), fridge("e", "귤", 3)], ["DIARRHEA", "STOMACH_PAIN", "FEVER"], "광어회", favors="M1"))
    r("T08"); out.append(sc("T08", ["raw_not_truth", "cook"], [
        meal("a", "연어회", 20, features=["RAW"]), meal("b", "육회", 50, features=["RAW"]),
        cook("c", "닭볶음탕", D("CP"), [u("닭볶음탕용 닭"), u("감자")]), fridge("d", "요구르트", 5)],
        ["DIARRHEA", "STOMACH_PAIN"], "닭볶음탕", favors="neither"))
    r("T09"); out.append(sc("T09", ["cooked_not_eaten"], [
        cook("a", "제육볶음", 12, [u("돼지고기 앞다리"), u("양파")]), cook("b", "닭죽", D("SAL"), [u("닭가슴살"), u("쌀")]),
        fridge("c", "바나나", 4), fridge("d", "두부조림", 20)], ["DIARRHEA", "FEVER"], "닭죽",
        sim={"a": {"eaten": "NO"}, "b": {"eaten": "YES"}}, favors="intake"))
    r("T10"); out.append(sc("T10", ["eat_time_unknown"], [
        fridge("a", "훈제연어", 3), meal("b", "굴무침", D("NORO")), meal("c", "컵라면", 6), fridge("d", "사과", 40)],
        ["VOMITING", "DIARRHEA", "NAUSEA"], "굴무침", sim={"a": {"eat_h": "DK"}}, favors="neither"))
    r("T11"); out.append(sc("T11", ["cook_eat_differ"], [
        cook("a", "닭가슴살 볶음밥", 80, [u("닭가슴살"), u("햇반")], ["닭가슴살", "밥", "계란", "대파"]),
        fridge("b", "우유", 10), meal("c", "토스트", 20), meal("d", "샐러드", 40)], ["VOMITING", "NAUSEA"],
        "닭가슴살 볶음밥", favors="question", note="만들어 두고 사흘 뒤 데워 먹음"))
    out[-1]["sim"] = {"a": {"eaten": "YES", "eat_h": [D("BCE")], "ingr": ["닭가슴살", "밥", "대파"]}}
    r("T12"); out.append(sc("T12", ["partial_symptoms", "explicit_absent"], [
        fridge("a", "치즈", D("SAL")), meal("b", "비빔밥", 10), meal("c", "순두부찌개", 25), fridge("d", "귤", 4),
        meal("e", "짬뽕", 40)], ["DIARRHEA"], "치즈", absent=["FEVER"], favors="neither"))
    r("T13"); out.append(sc("T13", ["ingredients_missing"], [
        meal("a", "엄마표 반찬", D("SAL")), meal("b", "햄 샌드위치", 12), fridge("c", "김", 30), meal("d", "콩나물무침", 40)],
        ["DIARRHEA", "FEVER", "STOMACH_PAIN"], "엄마표 반찬", sim={"a": {"ingr": ["계란", "시금치"]}}, favors="question"))
    r("T14"); out.append(sc("T14", ["composite_unknown_group"], [
        meal("a", "분식 세트", D("BCD")), meal("b", "떡", 10), fridge("c", "바나나우유", 4), meal("d", "라면", 30)],
        ["DIARRHEA", "STOMACH_PAIN"], "분식 세트", sim={"a": {"ingr": ["김밥", "어묵", "떡"]}}, favors="question"))
    r("T15"); out.append(sc("T15", ["indistinguishable", "same_meal"], [
        meal("a", "치킨", 20), meal("b", "치즈피자", 20), meal("c", "콜라", 20), meal("d", "생수", 2)],
        ["DIARRHEA", "STOMACH_PAIN"], "치킨", expected_abstain=True, favors="neither"))
    r("T16"); out.append(sc("T16", ["non_food_cause"], [
        meal("a", "김치볶음밥", 6), meal("b", "된장찌개", 20), fridge("c", "사과", 30), fridge("d", "우유", 40)],
        ["VOMITING", "DIARRHEA"], None, contact="YES", expected_abstain=True, favors="neither"))
    r("T17"); h = D("VP"); out.append(sc("T17", ["multiple_remain", "same_meal"], [
        meal("a", "새우튀김", h), meal("b", "오징어튀김", h), meal("c", "굴튀김", h), meal("d", "커피", 2),
        meal("e", "식빵", 30)], ["DIARRHEA", "STOMACH_PAIN"], "새우튀김", expected_abstain=True, favors="neither"))
    r("T18"); out.append(sc("T18", ["truth_not_recorded"], [
        fridge("a", "귤", 5), fridge("b", "두유", 20), fridge("c", "감자", 30)], ["DIARRHEA", "VOMITING"], "__UNRECORDED__",
        sim_missing={"k": "x", "name": "편의점 샌드위치", "h": 10}, expected_abstain=True, favors="question"))
    r("T19"); out.append(sc("T19", ["repeat_same_food"], [
        meal("a", "닭가슴살 샐러드", 50), meal("a2", "닭가슴살 샐러드", D("SAL")), meal("b", "라면", 5),
        fridge("c", "우유", 15), meal("d", "김밥", 35)], ["DIARRHEA", "FEVER", "STOMACH_PAIN"], "닭가슴살 샐러드",
        favors="both"))
    r("T20"); out.append(sc("T20", ["purchase_units"], [
        fridge("a", "닭다리살(마트, 11/22)", 60, expiry=-1), fridge("b", "닭다리살(정육점, 11/25)", D("SAL"), expiry=3),
        meal("c", "컵라면", 4), meal("d", "상추쌈", 30)], ["DIARRHEA", "FEVER", "STOMACH_PAIN"], "닭다리살(정육점, 11/25)",
        favors="M1"))
    r("T21"); out.append(sc("T21", ["m0_favored", "expired_truth"], [
        fridge("a", "요거트", D("SAL"), expiry=-3), meal("b", "연어초밥", 15), meal("c", "닭죽", 25), meal("d", "김밥", 35)],
        ["DIARRHEA", "STOMACH_PAIN"], "요거트", favors="M0"))
    r("T22"); out.append(sc("T22", ["unsolvable", "innocuous_truth"], [
        fridge("a", "사과", D("NORO")), meal("b", "김밥", 20), fridge("c", "우유", 10), meal("d", "비빔밥", 30)],
        ["VOMITING", "DIARRHEA"], "사과", favors="neither"))
    r("T23"); out.append(sc("T23", ["approx_onset"], [
        meal("a", "볶음밥", D("BCE")), meal("b", "연어회", 20), fridge("c", "바나나", 5), fridge("d", "치즈", 30)],
        ["VOMITING", "NAUSEA"], "볶음밥", precision="APPROX", approx_h=3, onset_ago_h=4, favors="neither"))
    r("T24"); out.append(sc("T24", ["unknown_onset"], [
        meal("a", "멍게", 20), meal("b", "크림빵", 5), meal("c", "김치찌개", 30)], ["DIARRHEA"], "멍게",
        precision="UNKNOWN", expected_abstain=True, favors="neither"))
    r("T25"); out.append(sc("T25", ["intake_recorded"], [
        cook("a", "소고기 미역국", D("EHEC") if False else 48, [u("국거리 소고기"), u("미역")], intake={"status": "EATEN", "eat_h": [48]}),
        cook("b", "닭볶음탕", 30, [u("닭볶음탕용 닭")], intake={"status": "NOT_EATEN"}), meal("c", "김밥", 10),
        fridge("d", "바나나", 4)], ["DIARRHEA", "STOMACH_PAIN", "FEVER"], "소고기 미역국", favors="intake"))
    return out


def dump(path: Path, obj) -> str:
    text = json.dumps(obj, ensure_ascii=False, indent=1)
    path.write_text(text, encoding="utf-8")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    if (OUT / "LOCK.txt").exists():
        raise SystemExit("이미 고정됨 — 다시 만들면 새 버전으로 분리할 것")
    v = val()
    t = test()
    truth = {s["id"]: {"truth": s.pop("truth"), "expected_abstain": s.pop("expected_abstain")} for s in t}
    meta = {"version": "m11-v1", "frozen": "2026-11-27", "rules": "docs/m11/eval/SCENARIO_RULES.md",
            "hours": "h = 증상 시작(중심) 기준 몇 시간 전. cook 의 h = 조리(이 요리 했어요) 시각. sim.eat_h = 실제로 먹은 시각"}
    lines = [f"{dump(OUT / 'scenarios_val.json', {**meta, 'split': 'val', 'scenarios': v})}  scenarios_val.json",
             f"{dump(OUT / 'scenarios_test.json', {**meta, 'split': 'test', 'scenarios': t})}  scenarios_test.json",
             f"{dump(OUT / 'truth_test.json', truth)}  truth_test.json"]
    proto = (ROOT / "docs/m11/EVAL_PROTOCOL.md").read_bytes()
    lines.append(f"{hashlib.sha256(proto).hexdigest()}  ../EVAL_PROTOCOL.md")
    metrics = (ROOT / "scripts/m11/metrics.py").read_bytes()
    lines.append(f"{hashlib.sha256(metrics).hexdigest()}  ../../../scripts/m11/metrics.py")
    (OUT / "LOCK.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print(len(v), "val /", len(t), "test")


if __name__ == "__main__":
    main()
