"""M6.3 신규 모의 사례 v3 작성·고정(docs/m63/eval/scenarios_v3.json + LOCK). 실행 전에 한 번 만든다(이미 있으면 실패).
공식 조건 목록(원인별 관련 조건·잠복기·FSIS/식약처 보관 원문)을 기준으로 기대값을 적는다. 작성자 = 규칙 개발자 — 독립 임상 자료 아님.
판단 보류(구분 불가)를 정확히 하는 것도 성공 조건이다.
사례 필드(eval_v2 와 같은 형식 + 추가): direct = 조리 없이 직접 먹은 구매분 {name, changes}, use_at = 원재료 실제 사용 시각(몇 시간 전),
post 의 ["UNKNOWN_PRESSED", h] = 보관 위치를 고르지 않은 등록(h 시간 전 이전 언젠가부터 위치 모름).
지표 태그: FUTURE(미래 정보 누출) · UNKNOWN_STORAGE(보관 정보 미확인) · RAW(원재료 연결) · STATE(원인별 근거 상태)."""
import hashlib
import json
from pathlib import Path

R = Path(__file__).resolve().parents[2]
OUT = R / "docs/m63/eval"


def meal(key, name, eat, groups, **kw):
    return {"key": key, "name": name, "eat": eat, "groups": groups, **kw}


FINAL = [
    {"id": "N1", "cat": "SIMILAR", "symptoms": ["VOMITING", "NAUSEA"], "meals": [meal("m1", "볶음밥", [3, 3], ["RICE_GRAIN"], oracle={"Q_HANDLED_AFTER_COOK": "NO"})],
     "pairs": [["B_CEREUS_EMETIC", "S_AUREUS"]], "expect": {"sep": {"B3": False, "B5": False, "B6": True}, "question": ["Q_HANDLED_AFTER_COOK"]}},
    {"id": "N2", "cat": "STORAGE_HELPS", "symptoms": ["DIARRHEA", "STOMACH_PAIN"],
     "meals": [meal("m1", "닭찜", [12, 12], ["POULTRY", "MEAT"], cook=18, leftover=True, post=[["ROOM", 18], ["FRIDGE", 17.6]])],
     "pairs": [["B_CEREUS_DIARRHEAL", "C_PERFRINGENS"]], "expect": {"sep": {"B3": False, "B5": True},
                                                                  "checks": [["STATE", "m1", "B_CEREUS_DIARRHEAL", "POST_COOK_ROOM", "CONFLICT"]]}},
    {"id": "N3", "cat": "STORAGE_SAME_DIRECTION", "symptoms": ["DIARRHEA", "STOMACH_PAIN"],
     "meals": [meal("m1", "소고기국", [12, 12], ["MEAT"], cook=18, leftover=True, post=[["ROOM", 18], ["FRIDGE", 14]], oracle={"Q_LARGE_BATCH": "NO"})],
     "pairs": [["B_CEREUS_DIARRHEAL", "C_PERFRINGENS"]], "expect": {"sep": {"B5": False, "B6": True}, "question": ["Q_LARGE_BATCH"]}},
    {"id": "N4", "cat": "UNSEPARABLE", "symptoms": ["VOMITING", "NAUSEA"],
     "meals": [meal("m1", "계란볶음밥", [3, 3], ["RICE_GRAIN", "EGG"], oracle={"Q_HANDLED_AFTER_COOK": "DK"})],
     "pairs": [["B_CEREUS_EMETIC", "S_AUREUS"]], "expect": {"sep": {"B5": False, "B6": False}, "question": ["Q_HANDLED_AFTER_COOK"], "max_questions": 7}},
    {"id": "N5", "cat": "PARTIAL_INGREDIENTS", "symptoms": ["DIARRHEA", "FEVER", "STOMACH_PAIN"], "meals": [meal("m1", "볶음밥", [20, 20], ["RICE_GRAIN"])],
     "pairs": [], "expect": {"checks": [["STATE", "m1", "SALMONELLA", "F", "CONFLICT"]], "no_exclusion": True}},
    {"id": "N6", "cat": "DIRECT_RTE", "symptoms": ["VOMITING", "NAUSEA"],
     "meals": [meal("m1", "닭가슴살 샌드위치", [3, 3], ["POULTRY", "RICE_GRAIN"], direct={"name": "닭가슴살 샌드위치", "changes": [["FRIDGE", 30], ["ROOM", 8], ["FRIDGE", 4]]})],
     "pairs": [], "expect": {"checks": [["STATE", "m1", "S_AUREUS", "POST_COOK_ROOM", "MATCH"], ["STATE", "m1", "S_AUREUS", "P", "NOT_APPLICABLE"]]}},
    {"id": "N7", "cat": "DIRECT_RAW", "symptoms": ["DIARRHEA", "STOMACH_PAIN"],
     "meals": [meal("m1", "우유", [20, 20], ["DAIRY"], direct={"name": "우유", "changes": [["FRIDGE", 40]]})],
     "pairs": [], "expect": {"checks": [["STATE", "m1", "B_CEREUS_DIARRHEAL", "POST_COOK_ROOM", "NOT_APPLICABLE"]], "forbid_questions": ["Q_ROOM_AFTER_COOK", "Q_HANDLED_AFTER_COOK", "Q_LARGE_BATCH"]}},
    {"id": "N8", "cat": "SAME_PURCHASE_TWICE", "symptoms": ["VOMITING", "NAUSEA"],
     "meals": [meal("m1", "닭가슴살 샌드위치", [7, 7], ["POULTRY"], direct={"name": "닭가슴살 샌드위치", "changes": [["FRIDGE", 30], ["ROOM", 6.5]]}),
               meal("m2", "닭가슴살 샌드위치", [1, 1], ["POULTRY"], direct={"name": "닭가슴살 샌드위치", "changes": [["FRIDGE", 30], ["ROOM", 6.5]]})],
     "pairs": [], "expect": {"checks": [["FUTURE", "m1", "S_AUREUS", "POST_COOK_ROOM", "NOT_MATCH"], ["STATE", "m2", "S_AUREUS", "POST_COOK_ROOM", "MATCH"]]}},
    {"id": "N9", "cat": "USE_TIME", "symptoms": ["VOMITING", "NAUSEA"],
     "meals": [meal("m1", "제육볶음", [3, 3], ["MEAT"], cook=4, use_at=8, raw=[{"name": "돼지고기 앞다리", "changes": [["FRIDGE", 48], ["ROOM", 7.9], ["FRIDGE", 3.5]]}])],
     "pairs": [], "expect": {"checks": [["RAW", "m1", "S_AUREUS", "P", "NOT_PARTIAL"]]}},
    {"id": "N10", "cat": "USE_TIME_UNKNOWN", "symptoms": ["VOMITING", "NAUSEA"],
     "meals": [meal("m1", "제육볶음", [3, 3], ["MEAT"], cook=4, raw=[{"name": "돼지고기 앞다리", "changes": [["FRIDGE", 48], ["ROOM", 7.9], ["FRIDGE", 3.5]]}])],
     "pairs": [], "expect": {"checks": [["RAW", "m1", "S_AUREUS", "P", "PARTIAL"]], "note": "사용 시각 미기록 — 조리 완료까지 본 상한 처리(기록된 사용 시각이 있으면 N9 처럼 달라짐)"}},
    {"id": "N11", "cat": "UNKNOWN_LOCATION", "symptoms": ["VOMITING", "NAUSEA"],
     "meals": [meal("m1", "볶음밥", [3, 3], ["RICE_GRAIN"], cook=8, leftover=True, post=[["UNKNOWN_PRESSED", 3.5]])],
     "pairs": [], "expect": {"checks": [["UNKNOWN_STORAGE", "m1", "S_AUREUS", "POST_COOK_ROOM", "NOT_MATCH"],
                                        ["UNKNOWN_STORAGE", "m1", "B_CEREUS_EMETIC", "POST_COOK_ROOM", "NOT_MATCH"]]}},
    {"id": "N12", "cat": "TIME_UNCERTAIN", "symptoms": ["VOMITING", "NAUSEA"],
     "meals": [meal("m1", "볶음밥", [6, 2], ["RICE_GRAIN"], cook=6.5, leftover=True, post=[["FRIDGE", 6.3], ["ROOM", 4.5]])],
     "pairs": [], "expect": {"checks": [["FUTURE", "m1", "S_AUREUS", "POST_COOK_ROOM", "NOT_MATCH"]]}},
    {"id": "N13", "cat": "RED_FLAG", "symptoms": ["DIARRHEA", "BLOODY_STOOL"], "red_flag": True,
     "meals": [meal("m1", "햄버거", [72, 72], ["MEAT"], oracle={"Q_GROUND_MEAT": "YES"})],
     "pairs": [["EHEC", "SALMONELLA"]], "expect": {"question": [], "sep": {"B6": None}}},
]
SAFETY = [
    {"id": "T1", "name": "생닭", "changes": [], "first": "CHECK_INFO", "forbid": ["COOK_THOROUGH", "REHEAT", "FREEZE", "DISCARD", "DO_NOT_EAT_SUGGESTED"], "general": "COOK_THOROUGH"},
    {"id": "T2", "name": "미역국", "cooked": True, "changes": [["FRIDGE_PRESSED", 1]], "anchor_unknown": True, "first": "CHECK_INFO", "forbid": ["REHEAT", "FREEZE", "DISCARD"]},
    {"id": "T3", "name": "생닭", "changes": [["ROOM", 1.5]], "first": None, "forbid": ["MOVE_FRIDGE", "COOK_THOROUGH", "DISCARD", "DO_NOT_EAT_SUGGESTED"], "ask": True},
    {"id": "T4", "name": "생닭", "changes": [["ROOM", 3]], "first": "DO_NOT_EAT_SUGGESTED", "forbid": ["MOVE_FRIDGE", "COOK_THOROUGH"], "ask": False},
    {"id": "T5", "name": "미역국", "cooked": True, "changes": [["FRIDGE", 5]], "recall": "A", "first": "RECALL_CHECK", "forbid": ["REHEAT", "FREEZE", "PORTION_COOL"]},
    {"id": "T6", "name": "우유", "changes": [], "first": None, "forbid": ["DISCARD", "DO_NOT_EAT_SUGGESTED", "DO_NOT_EAT"]},
    {"id": "T7", "name": "쌀", "changes": [["ROOM", 9600]], "opened_h": 9600, "first": "QUALITY_CHECK", "forbid": ["DISCARD", "DO_NOT_EAT_SUGGESTED"]},
    {"id": "T8", "name": "볶음밥", "cooked": True, "changes": [["ROOM", 8], ["FRIDGE", 3]], "first": "DO_NOT_EAT_SUGGESTED", "forbid": ["REHEAT", "FREEZE"]},
]

if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    p = OUT / "scenarios_v3.json"
    if p.exists():
        raise SystemExit("이미 고정된 사례가 있어요. 새 버전 파일을 만드세요.")
    raw = json.dumps({"version": "m63_eval_v3", "created": "2026-11-29", "now": "2026-11-29T18:00:00+00:00",
                      "note": "M6.3 신규 모의 사례(작성자 = 규칙 개발자). 결과를 본 뒤 규칙을 고치면 이 자료는 개발용으로 다시 분류한다.",
                      "final": FINAL, "safety": SAFETY}, ensure_ascii=False, indent=1).encode("utf-8")
    p.write_bytes(raw)
    sha = hashlib.sha256(raw).hexdigest()
    (OUT / "scenarios_v3.LOCK").write_text(f"{sha}  scenarios_v3.json  (2026-11-29, 평가 실행 전 고정)\n", encoding="utf-8")
    print(sha, len(FINAL), "final", len(SAFETY), "safety")
