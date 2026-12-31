"""M1 공식 근거 데이터(app/data/foodborne_causes.json) 불러오기 + 검증.

데이터와 분석 로직을 나눈다. 잠복기·증상·식품군은 여기서 읽기만 하고 분석 코드에 숫자를 두지 않는다.
검증에 실패한 원인은 분석에 넣지 않고(조용히 넣지 않음) `rejected` 에 이유와 함께 남긴다.
시간은 내부적으로 '시간(hour)' 하나로 맞춘다 (day → ×24).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from app.core.enums import SymptomType

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
KB_PATH = DATA_DIR / "foodborne_causes.json"
LEXICON_PATH = DATA_DIR / "food_group_lexicon.json"
UNIT_HOURS = {"hour": 1.0, "day": 24.0}


class KbError(ValueError):
    """근거 데이터 형식 오류 (분석에 쓰지 않는다)."""


@dataclass(frozen=True)
class SourceRange:
    source: str
    page: int | None
    raw: str
    min_h: float | None
    max_h: float | None
    typical_min_h: float | None
    typical_max_h: float | None
    typical_valid: bool  # 같은 자료 안에서 일반 범위가 전체 범위 안에 있는가


@dataclass(frozen=True)
class SymptomRef:
    code: str
    source: str
    occasional: bool
    quote: str = ""


@dataclass(frozen=True)
class FoodGroupRef:
    group: str
    source: str
    quote: str


@dataclass(frozen=True)
class Cause:
    id: str
    name_ko: str
    ranges: tuple[SourceRange, ...]
    analysis_min_h: float  # 자료들 범위의 외곽 (조사 지원용, 판정 아님)
    analysis_max_h: float
    symptoms: tuple[SymptomRef, ...]
    food_groups: tuple[FoodGroupRef, ...]
    secondary_infection: bool
    caution: str

    @property
    def main_symptoms(self) -> set[str]:
        return {s.code for s in self.symptoms if not s.occasional}

    @property
    def all_symptoms(self) -> set[str]:
        return {s.code for s in self.symptoms}

    @property
    def group_codes(self) -> set[str]:
        return {g.group for g in self.food_groups}

    def typical_ranges(self) -> list[SourceRange]:
        return [r for r in self.ranges if r.typical_valid and r.typical_min_h is not None and r.typical_max_h is not None]


@dataclass
class Kb:
    version: str
    sha256: str
    causes: tuple[Cause, ...]
    sources: dict[str, dict]
    symptom_terms: dict[str, list[str]]
    food_groups: dict[str, str]
    red_flags: dict
    out_of_scope: list[dict]
    rejected: list[tuple[str, str]] = field(default_factory=list)  # (원인 id, 이유)
    warnings: list[tuple[str, str]] = field(default_factory=list)

    @property
    def window_hours(self) -> float:
        """식사 이력 조회 범위 = 지원 원인 분석 범위 최댓값."""
        return max(c.analysis_max_h for c in self.causes)


def _hours(value: float | None, unit: str) -> float | None:
    return None if value is None else float(value) * UNIT_HOURS[unit]


def _parse_cause(raw: dict, source_ids: set[str], groups: set[str], warnings: list) -> Cause:
    cid = raw.get("id")
    if not cid:
        raise KbError("원인 id 없음")
    ranges = []
    for r in raw.get("incubation", []):
        unit = r.get("unit")
        if unit not in UNIT_HOURS:
            raise KbError(f"시간 단위 오류: {unit!r}")
        if r.get("source") not in source_ids:
            raise KbError(f"잠복기 출처 누락·미등록: {r.get('source')!r}")
        if not r.get("raw"):
            raise KbError("잠복기 원문(raw) 누락")
        mn, mx = _hours(r.get("min"), unit), _hours(r.get("max"), unit)
        tmn, tmx = _hours(r.get("typical_min"), unit), _hours(r.get("typical_max"), unit)
        for v in (mn, mx, tmn, tmx):
            if v is not None and v < 0:
                raise KbError("음수 시간")
        if (mn is None) != (mx is None):
            raise KbError("전체 범위의 최소·최대 중 하나만 있음")
        if mn is not None and mx is not None and mn > mx:
            raise KbError(f"최소 잠복기({mn}h)가 최대({mx}h)보다 큼")
        if (tmn is None) != (tmx is None):
            raise KbError("일반 범위의 최소·최대 중 하나만 있음")
        if tmn is not None and tmx is not None and tmn > tmx:
            raise KbError(f"일반 범위 최소({tmn}h)가 최대({tmx}h)보다 큼")
        typical_valid = True
        if tmn is not None and mn is not None and (tmn < mn or tmx > mx):
            # 일반(대부분·평균) 범위가 같은 자료의 전체 범위 밖 → 일반 범위와 전체 범위 혼동 가능성. 일반 범위는 쓰지 않는다.
            typical_valid = False
            warnings.append((cid, f"{r['source']}: 일반 범위 {r.get('typical_min')}~{r.get('typical_max')}{unit} 가 전체 범위 밖"))
        ranges.append(SourceRange(r["source"], r.get("page"), r["raw"], mn, mx, tmn, tmx, typical_valid))
    full = [r for r in ranges if r.min_h is not None]
    if not full:
        raise KbError("전체 잠복기 범위가 있는 출처가 없음")
    symptoms = []
    seen = set()
    for key, occasional in (("symptoms_main", False), ("symptoms_occasional", True)):
        for s in raw.get(key, []):
            code = s.get("code")
            if code not in SymptomType.__members__:
                raise KbError(f"알 수 없는 증상 코드: {code!r}")
            if code in seen:
                raise KbError(f"증상 중복: {code}")
            if s.get("source") not in source_ids:
                raise KbError(f"증상 출처 누락: {code}")
            seen.add(code)
            symptoms.append(SymptomRef(code, s["source"], occasional, s.get("quote", "")))
    if not symptoms:
        raise KbError("주요 증상 없음")
    fgs = []
    for g in raw.get("food_groups", []):
        if g.get("group") not in groups:
            raise KbError(f"정의되지 않은 식품군: {g.get('group')!r}")
        if g.get("source") not in source_ids or not g.get("quote"):
            raise KbError(f"근거 없는 식품군: {g.get('group')}")
        fgs.append(FoodGroupRef(g["group"], g["source"], g["quote"]))
    spread = raw.get("non_food_spread") or {}
    return Cause(
        id=cid, name_ko=raw.get("name_ko", cid), ranges=tuple(ranges),
        analysis_min_h=min(r.min_h for r in full), analysis_max_h=max(r.max_h for r in full),
        symptoms=tuple(symptoms), food_groups=tuple(fgs),
        secondary_infection=bool(spread.get("secondary_infection")), caution=raw.get("caution", ""),
    )


def parse_kb(data: dict, raw_bytes: bytes = b"") -> Kb:
    if data.get("time_unit") != "hour":
        raise KbError("내부 시간 단위는 hour 여야 함")
    if not data.get("kb_version"):
        raise KbError("kb_version 없음")
    sources = {s["id"]: s for s in data.get("sources", [])}
    for sid, s in sources.items():
        if not s.get("url") or not s.get("accessed"):
            raise KbError(f"출처 정보 누락: {sid}")
    groups = set(data.get("food_groups", {}))
    terms = data.get("symptom_terms", {})
    all_terms = [t for ts in terms.values() for t in ts]
    if len(all_terms) != len(set(all_terms)):
        raise KbError("증상 명칭 중복")
    causes, rejected, warnings, ids = [], [], [], set()
    for raw in data.get("causes", []):
        cid = raw.get("id")
        if cid in ids:
            rejected.append((cid, "원인 ID 중복"))
            continue
        ids.add(cid)
        try:
            causes.append(_parse_cause(raw, set(sources), groups, warnings))
        except KbError as e:
            rejected.append((cid, str(e)))
    if not causes:
        raise KbError("사용 가능한 원인이 없음")
    return Kb(
        version=data["kb_version"], sha256=hashlib.sha256(raw_bytes).hexdigest()[:16] if raw_bytes else "",
        causes=tuple(causes), sources=sources, symptom_terms=terms, food_groups=data.get("food_groups", {}),
        red_flags=data.get("red_flags", {}), out_of_scope=data.get("out_of_scope", []),
        rejected=rejected, warnings=warnings,
    )


@lru_cache(maxsize=1)
def load_kb() -> Kb:
    raw = KB_PATH.read_bytes()
    return parse_kb(json.loads(raw), raw)


@dataclass(frozen=True)
class Lexicon:
    version: str
    groups: dict[str, tuple[str, ...]]
    exclude: dict[str, tuple[str, ...]]

    def groups_of(self, text: str) -> list[str]:
        compact = text.replace(" ", "")
        found = []
        for group, words in self.groups.items():
            masked = compact
            for bad in self.exclude.get(group, ()):
                masked = masked.replace(bad, "")
            if any(w in masked for w in words):
                found.append(group)
        return found


@lru_cache(maxsize=1)
def load_lexicon() -> Lexicon:
    data = json.loads(LEXICON_PATH.read_text(encoding="utf-8"))
    kb_groups = set(json.loads(KB_PATH.read_text(encoding="utf-8")).get("food_groups", {}))
    unknown = set(data["groups"]) - kb_groups
    if unknown:
        raise KbError(f"단어 목록에 정의되지 않은 식품군: {sorted(unknown)}")
    return Lexicon(data["lexicon_version"], {k: tuple(v) for k, v in data["groups"].items()},
                   {k: tuple(v) for k, v in data.get("exclude_substrings", {}).items()})


LEXICON_V11_PATH = DATA_DIR / "food_group_lexicon_v11.json"


@lru_cache(maxsize=1)
def load_lexicon_v11() -> Lexicon:
    """M1.1 식품군 단어 목록 v1.1 (동의어·요리 이름 보강). v1.0(load_lexicon)은 M1 이 그대로 쓴다."""
    data = json.loads(LEXICON_V11_PATH.read_text(encoding="utf-8"))
    kb_groups = set(json.loads(KB_PATH.read_text(encoding="utf-8")).get("food_groups", {}))
    unknown = set(data["groups"]) - kb_groups
    if unknown:
        raise KbError(f"단어 목록에 정의되지 않은 식품군: {sorted(unknown)}")
    return Lexicon(data["lexicon_version"], {k: tuple(v) for k, v in data["groups"].items()},
                   {k: tuple(v) for k, v in data.get("exclude_substrings", {}).items()})
