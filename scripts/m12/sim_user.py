"""M1.2 모의 사용자 답변기 — 시나리오의 완전 이력에서 '그 질문으로 확인할 수 있는 사실'만 답한다. 질문 엔진과 분리.

- 엔진은 이 모듈을 import 하지 않는다. 평가 스크립트(eval_m12.py)만 쓴다.
- 기억(recall): full(이름·시각) / date(이름·날짜) / name(이름만) / late(이름만, 시각은 따로 물으면 답) / none(기억 못 함)
- 숨긴 식사가 없을 때: user.confident 이면 '없음', 아니면 '모르겠어요'.
- '이 요리 했어요'로 이미 기록된 조리분의 섭취는 탐색 질문에서 새 식사로 말하지 않는다(조리 기록 확인 질문으로만 답함) — 중복 방지.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.services import m11_questions as M11
from app.services.m12_questions import NewMeal, XAnswer
from app.services.symptom_m12 import ranges

TZ = ZoneInfo("Asia/Seoul")
OUT_ORIGINS = ("EAT_OUT", "DELIVERY")


class SimUser:
    def __init__(self, sc: dict, onset: datetime, window_hours: float, key_to_cid: dict[str, str],
                 key_to_iid: dict[str, list[str]]):
        self.sc = sc
        self.onset = onset
        self.window = window_hours
        self.key_to_cid = key_to_cid  # cook:<ref> → C1
        self.key_to_iid = key_to_iid  # 평가 스크립트가 관리하는 후보 key → 숨은 섭취 id
        self.reported: set[str] = set()
        self.cooks = {c["cid"]: c for c in sc["cooks"]}

    # ── 도우미 ──
    def at(self, h: float) -> datetime:
        return self.onset - timedelta(hours=h)

    def hidden(self) -> list[dict]:
        out = []
        for i in self.sc["intakes"]:
            if i["recorded"] or i["iid"] in self.reported or i["h"] > self.window:
                continue
            if i["src"].startswith("cook:") and self.cooks[i["src"][5:]]["recorded"]:
                continue  # 기록된 조리분의 섭취는 조리 확인 질문으로만
            out.append(i)
        return out

    def meal(self, i: dict, first: bool = True) -> NewMeal:
        t = self.at(i["h"])
        origin = i["origin"] if i["origin"] in ("HOME", "EAT_OUT", "DELIVERY", "SNACK", "LEFTOVER") else "OTHER"
        if i["recall"] == "full":
            return NewMeal(i["name"], t, t, "EXACT", origin, tag=i["iid"])
        if i["recall"] == "date":
            d = t.astimezone(TZ).replace(hour=0, minute=0, second=0, microsecond=0)
            return NewMeal(i["name"], d, min(d + timedelta(days=1) - timedelta(seconds=1), self.onset), "DATE", origin, tag=i["iid"])
        return NewMeal(i["name"], None, None, "UNKNOWN", origin, tag=i["iid"])

    def _explore(self, scope: str, lo: datetime, hi: datetime, day: str | None = None) -> XAnswer:
        match = []
        for i in self.hidden():
            t = self.at(i["h"])
            if not (lo <= t <= hi):
                continue
            if day and t.astimezone(TZ).date().isoformat() != day:
                continue
            if scope == "OUT" and i["origin"] not in OUT_ORIGINS:
                continue
            if scope == "SNACK" and i["origin"] != "SNACK":
                continue
            if scope == "LEFTOVER" and i["origin"] != "LEFTOVER":
                continue
            match.append(i)
        recall = [i for i in match if i["recall"] != "none"]
        if recall:
            for i in recall:
                self.reported.add(i["iid"])
            return XAnswer("ADD", tuple(self.meal(i) for i in recall))
        if match:
            return XAnswer("DK")
        return XAnswer("NONE" if self.sc["user"]["confident"] else "DK")

    # ── 질문별 답 ──
    def answer(self, q: M11.Question, sess) -> object:
        if q.qtype == "EXPLORE":
            _, scope, rng = q.qid.split(":")
            if scope.startswith("DAY"):
                lo, hi = ranges(self.onset, self.window)[rng]
                return self._explore("ALL", lo, hi, day=scope[3:])
            lo, hi = ranges(self.onset, self.window)[rng]
            return self._explore("ALL" if scope == "MORE" else scope, lo, hi)
        if q.qtype == "MISSING":  # M1.1 원본 질문: 조회 기간 전체
            a = self._explore("ALL", self.onset - timedelta(hours=self.window), self.onset)
            return a
        if q.qtype == "EATEN":
            cid = self.key_to_cid.get(q.key)
            eats = [i for i in self.sc["intakes"] if i["src"] == f"cook:{cid}"]
            if not eats:
                return M11.Answer("NO")
            known = [i for i in eats if i["recall"] in ("full", "late")]
            if not known:
                return M11.Answer("DK")
            cook_h = self.cooks[cid]["h"]
            if len(known) == 1 and abs(known[0]["h"] - cook_h) <= 1:
                return M11.Answer("YES_SAME")
            return M11.Answer("LATER", times=tuple((self.at(i["h"]),) * 2 for i in known))
        if q.qtype == "TIME":
            iids = self.key_to_iid.get(q.key, [])
            if q.key in self.key_to_cid:  # 먹었다고 한 조리분의 시각
                cid = self.key_to_cid[q.key]
                eats = [i for i in self.sc["intakes"] if i["src"] == f"cook:{cid}" and i["recall"] in ("full", "late")]
                return M11.Answer("ENTER", times=tuple((self.at(i["h"]),) * 2 for i in eats)) if eats else M11.Answer("DK")
            i = next((x for x in self.sc["intakes"] if x["iid"] in iids), None)
            if i is None or i["recall"] not in ("full", "late"):
                return M11.Answer("DK")
            if abs(i["h"] - i.get("record_h", i["h"])) <= 1:
                return M11.Answer("SAME")
            return M11.Answer("ENTER", times=((self.at(i["h"]),) * 2,))
        if q.qtype == "TIME_UNKNOWN":
            i = next((x for x in self.sc["intakes"] if x["iid"] in self.key_to_iid.get(q.key, [])), None)
            if i is None or i["recall"] not in ("full", "late"):
                return M11.Answer("DK")
            return M11.Answer("ENTER", times=((self.at(i["h"]),) * 2,))
        if q.qtype == "INGR":
            cid = self.key_to_cid.get(q.key)
            if cid:
                eats = [i for i in self.sc["intakes"] if i["src"] == f"cook:{cid}"]
                if eats and any(i["recall"] != "none" for i in eats):
                    pids = set(self.cooks[cid]["uses"])
                    return M11.Answer("ENTER", ingredients=tuple(p["name"] for p in self.sc["purchases"] if p["pid"] in pids))
            return M11.Answer("DK")
        return M11.Answer("DK")
