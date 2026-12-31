// M1.1: 확인할 식사 이력 + 식사 기록 확인(실제 섭취 여부·시각) + 한 번에 하나씩 추가 질문 (진단 아님, 확률 없음).
// - 진료가 필요한 신호와 진료 안내를 식사 분석보다 먼저 보여 준다. 질문은 언제든 건너뛰거나 그만할 수 있다.
// - 근거가 같은 식사는 같은 묶음(공동 검토 대상)으로 보여 주고 억지로 순서를 매기지 않는다.
// - 기존 M1·M0 결과 화면은 그대로 두고 그 위에 붙인다.
import { useState } from 'react';
import { Pressable, StyleSheet, Text, TextInput, View } from 'react-native';

import { ApiError, M11Answer, M11Candidate, M11Result, MealRecordCheck, api } from '../api';
import { formatMonthDayTime } from '../dates';
import { MealWhenPicker, WhenValue } from './WhenPicker';
import { colors, field, font, ink, pillBase, pillOn, radius, space, stroke } from '../theme';
import { Basis } from './Basis';

export function parseLocal(text: string): Date | null {
  const m = /^(\d{4})-(\d{1,2})-(\d{1,2})\s+(\d{1,2}):(\d{2})$/.exec(text.trim());
  if (!m) return null;
  const d = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]), Number(m[4]), Number(m[5]));
  return Number.isNaN(d.getTime()) || d.getMonth() !== Number(m[2]) - 1 ? null : d;
}
const at = (iso: string | null) => (iso ? formatMonthDayTime(iso) : '시각 모름');
const hrs = (h: number | null) => (h === null ? '?' : h >= 48 ? `${Math.round(h / 24)}일` : `${Math.round(h)}시간`);

function elapsedText(c: M11Candidate): string {
  const parts = c.elapsed.map(([lo, hi]) =>
    lo === null || hi === null ? '경과 시간 모름' : Math.round(lo) === Math.round(hi) ? `${hrs(lo)} 전` : `${hrs(lo)}~${hrs(hi)} 전`,
  );
  return `증상 시작 ${parts.join(', ')}`;
}

export function CandidateRow({ c, links }: { c: M11Candidate; links?: { text: string; status: string }[] }) {
  const [open, setOpen] = useState(false);
  return (
    <View style={styles.row}>
      <Pressable
        accessibilityRole="button"
        accessibilityState={{ expanded: open }}
        accessibilityLabel={`${c.name}, ${elapsedText(c)}, ${c.intake_label}. 근거 ${open ? '접기' : '펼치기'}`}
        onPress={() => setOpen(!open)}
        style={styles.rowHead}
      >
        <View style={{ flex: 1, gap: 2 }}>
          <Text style={styles.name}>{c.name}</Text>
          <Text style={styles.meta}>
            {c.exposures.map(([lo]) => at(lo)).join(', ')} · {elapsedText(c)}
          </Text>
          <Text style={styles.meta}>
            {c.kind_label} · {c.intake_label}
          </Text>
        </View>
        <Text style={styles.chevron}>{open ? '접기' : '근거'}</Text>
      </Pressable>
      {c.conflicts.map((x) => (
        <Text key={x} style={styles.conflict}>
          {x}
        </Text>
      ))}
      {open && (
        <View style={styles.detail}>
          <Text style={styles.sub}>공식 잠복기 자료와의 관계</Text>
          {c.time_summary.map((t) => (
            <Text key={t} style={styles.body}>
              • {t}
            </Text>
          ))}
          <Text style={styles.sub}>관련 식품군 · 재료</Text>
          {Object.keys(c.groups).length === 0 ? (
            <Text style={styles.body}>식품군을 알 수 없어요.</Text>
          ) : (
            Object.entries(c.groups).map(([g, b]) => (
              <Text key={g} style={styles.body}>
                • {g}: {b.join(', ')}
              </Text>
            ))
          )}
          {c.ingredients.length > 0 && <Text style={styles.body}>재료: {c.ingredients.join(' · ')}</Text>}
          <Text style={styles.sub}>기존 식품 관리 규칙 (기한·보관·종류)</Text>
          <Text style={styles.body}>
            {c.m0_level ? `확인 ${c.m0_level}` : '해당 기록 없음'}
            {c.m0_reasons.length ? ` — ${c.m0_reasons.join(' / ')}` : ''}
          </Text>
          {links && links.length > 0 && <Text style={styles.sub}>구매 · 조리 · 섭취 연결</Text>}
          {links?.map((l) => (
            <Text key={l.text} style={styles.body}>
              • {l.text} ({l.status})
            </Text>
          ))}
          {c.unknowns.length > 0 && <Text style={styles.sub}>확인되지 않은 점</Text>}
          {c.unknowns.map((u) => (
            <Text key={u} style={styles.body}>
              • {u}
            </Text>
          ))}
        </View>
      )}
    </View>
  );
}

export function Chip({ label, on, onPress }: { label: string; on?: boolean; onPress: () => void }) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ selected: !!on }}
      aria-selected={!!on}
      onPress={onPress}
      style={[styles.chip, on && pillOn]}
    >
      <Text style={[styles.chipText, on && { color: colors.primaryText }]}>{label}</Text>
    </Pressable>
  );
}

export function QuestionCard({ result, busy, onAnswer, onStop }: {
  result: M11Result;
  busy: boolean;
  onAnswer: (a: M11Answer) => void;
  onStop: () => void;
}) {
  const q = result.question!;
  const [text, setText] = useState('');
  const [name, setName] = useState('');
  const [picked, setPicked] = useState<string[]>([]);
  const [err, setErr] = useState<string | null>(null);
  // M1.3: 먹은 때를 버튼으로 고르고, 여러 번 나눠 먹었으면 '한 번 더 먹었어요'로 하나씩 추가(쉼표 문자열 입력 없음)
  const [whens, setWhens] = useState<WhenValue[]>([]);
  const [cur, setCur] = useState<WhenValue | null>(null);
  const [missWhen, setMissWhen] = useState<WhenValue | null>(null);
  const timeAnswer = (value: M11Answer['value']) => {
    const all = [...whens, ...(cur ? [cur] : [])].filter((w) => w.precision !== 'UNKNOWN');
    if (all.length === 0) return setErr('먹은 때를 골라 주세요. 모르면 "모르겠어요"를 누르세요.');
    const times: string[] = [];
    const ranges: string[][] = [];
    for (const w of all) {
      if (w.precision === 'NOW') times.push(new Date().toISOString());
      else if (w.precision === 'EXACT') times.push(w.at);
      else if (w.precision === 'RANGE') ranges.push([w.earliest, w.latest]);
      else if (w.precision === 'DATE') {
        const d0 = new Date(`${w.date}T00:00:00`);
        ranges.push([d0.toISOString(), new Date(Math.min(d0.getTime() + 86399000, Date.now())).toISOString()]);
      }
    }
    onAnswer({ qid: q.qid, value, times, ranges });
  };
  const send = (value: M11Answer['value']) => onAnswer({ qid: q.qid, value });
  return (
    <View style={styles.qcard} accessibilityLabel="추가 질문">
      <Text style={styles.qstep}>기록 확인 질문 {result.answered + 1}</Text>
      <Text style={styles.qtext}>{q.text}</Text>
      {q.record_at && <Text style={styles.meta}>앱에 남은 기록 시각: {at(q.record_at)}</Text>}
      {(q.qtype === 'EATEN' || q.qtype === 'TIME') && (
        <View style={{ gap: space.sm }}>
          {whens.map((w, i) => (
            <Text key={i} style={styles.meta}>{i + 1}번째로 먹은 때: {w.label}</Text>
          ))}
          <MealWhenPicker value={cur} onChange={setCur} />
          {cur && (
            <Chip label="한 번 더 먹었어요 (나눠 먹은 경우)" onPress={() => { setWhens([...whens, cur]); setCur(null); }} />
          )}
        </View>
      )}
      {q.qtype === 'MISSING' && (
        // M1.4: 날짜 직접 입력 칸 대신 버튼식 선택기(M1.3 과 같은 것). 시간대만 알면 시간대로 보낸다(시각을 지어내지 않음)
        <MealWhenPicker value={missWhen} onChange={setMissWhen} />
      )}
      {q.qtype === 'MISSING' && (
        <TextInput value={name} onChangeText={setName} placeholder="음식 이름" accessibilityLabel="음식 이름" style={styles.input} />
      )}
      {q.qtype === 'INGR' && (
        <View style={styles.chips}>
          {q.choices.map((c) => (
            <Chip key={c} label={c} on={picked.includes(c)} onPress={() => setPicked(picked.includes(c) ? picked.filter((x) => x !== c) : [...picked, c])} />
          ))}
          <TextInput
            value={text}
            onChangeText={setText}
            placeholder="다른 재료 (쉼표로 구분)"
            accessibilityLabel="다른 재료"
            style={[styles.input, { flexBasis: '100%' }]}
          />
        </View>
      )}
      {err && <Text style={styles.err}>{err}</Text>}
      <View style={styles.chips}>
        {q.qtype === 'EATEN' && (
          <>
            <Chip label="네, 만들고 바로 먹었어요" onPress={() => send('YES_SAME')} />
            <Chip label="나중에 먹었어요 (위에서 고른 때)" onPress={() => timeAnswer('LATER')} />
            <Chip label="안 먹었어요" onPress={() => send('NO')} />
          </>
        )}
        {q.qtype === 'TIME' && (
          <>
            <Chip label="기록한 시각이 맞아요" onPress={() => send('SAME')} />
            <Chip label="위에서 고른 때에 먹었어요" onPress={() => timeAnswer('ENTER')} />
          </>
        )}
        {q.qtype === 'INGR' && (
          <Chip
            label="고른 재료로 저장"
            onPress={() => {
              const extra = text.split(',').map((x) => x.trim()).filter(Boolean);
              const all = [...picked, ...extra];
              if (all.length === 0) return setErr('재료를 하나 이상 고르거나 "모르겠어요"를 누르세요.');
              onAnswer({ qid: q.qid, value: 'ENTER', ingredients: all });
            }}
          />
        )}
        {q.qtype === 'MISSING' && (
          <>
            <Chip
              label="이 식사 추가"
              onPress={() => {
                if (!name.trim()) return setErr('음식 이름을 적어 주세요.');
                const w = missWhen;
                if (!w || w.precision === 'UNKNOWN') return setErr('먹은 때를 골라 주세요. 시간대나 날짜만 골라도 돼요.');
                if (w.precision === 'NOW') return onAnswer({ qid: q.qid, value: 'ADD', meal_name: name.trim(), meal_at: new Date().toISOString() });
                if (w.precision === 'EXACT') return onAnswer({ qid: q.qid, value: 'ADD', meal_name: name.trim(), meal_at: w.at });
                const range = w.precision === 'RANGE' ? [w.earliest, w.latest]
                  : [new Date(`${w.date}T00:00:00`).toISOString(), new Date(Math.min(new Date(`${w.date}T00:00:00`).getTime() + 86399000, Date.now())).toISOString()];
                onAnswer({ qid: q.qid, value: 'ADD', meal_name: name.trim(), ranges: [range] });
              }}
            />
            <Chip label="없어요" onPress={() => send('NO')} />
          </>
        )}
        <Chip label="모르겠어요" onPress={() => send('DK')} />
        <Chip label="건너뛰기" onPress={() => send('SKIP')} />
      </View>
      <Pressable accessibilityRole="button" onPress={onStop} disabled={busy} style={styles.stop}>
        <Text style={styles.link}>질문 그만하기 (지금까지 기록은 그대로 남아요)</Text>
      </Pressable>
    </View>
  );
}

export function IntakeList({ records, onSet }: {
  records: MealRecordCheck[];
  onSet: (r: MealRecordCheck, status: 'EATEN' | 'NOT_EATEN' | 'UNKNOWN') => void;
}) {
  const cooks = records.filter((r) => r.kind === 'cook');
  if (cooks.length === 0) return null;
  return (
    <View style={styles.card}>
      <Text style={styles.title}>식사 기록 확인</Text>
      <Text style={styles.body}>실제로 먹었는지만 확인해요. 재료는 다시 적지 않아도 돼요.</Text>
      {cooks.map((r) => (
        <View key={r.key} style={styles.row}>
          <Text style={styles.name}>{r.name}</Text>
          <Text style={styles.meta}>
            조리 {at(r.record_at)} · {r.intake_label}
            {r.eaten_times.length ? ` · 먹은 시각 ${r.eaten_times.map(([lo]) => at(lo)).join(', ')}` : ''}
          </Text>
          <View style={styles.chips}>
            <Chip
              label="조리하고 바로 먹었어요"
              on={
                r.intake === 'EATEN' &&
                r.eaten_times.length === 1 &&
                r.eaten_times[0][0] !== null &&
                new Date(r.eaten_times[0][0]).getTime() === new Date(r.record_at).getTime()
              }
              onPress={() => onSet(r, 'EATEN')}
            />
            <Chip label="안 먹었어요" on={r.intake === 'NOT_EATEN'} onPress={() => onSet(r, 'NOT_EATEN')} />
            <Chip label="모르겠어요" on={r.intake === 'UNKNOWN'} onPress={() => onSet(r, 'UNKNOWN')} />
          </View>
        </View>
      ))}
    </View>
  );
}

export function M11Panel({ token, symptomId, result, records, onChange }: {
  token: string;
  symptomId: string;
  result: M11Result;
  records: MealRecordCheck[];
  onChange: (r: M11Result, recs?: MealRecordCheck[]) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [stopped, setStopped] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function answer(a: M11Answer) {
    setBusy(true);
    setError(null);
    try {
      const r = await api.answerM11(token, symptomId, a);
      const recs = await api.mealRecords(token).catch(() => records);
      onChange(r, recs);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : '답을 저장하지 못했어요.');
    } finally {
      setBusy(false);
    }
  }

  async function setIntake(rec: MealRecordCheck, status: 'EATEN' | 'NOT_EATEN' | 'UNKNOWN') {
    setBusy(true);
    setError(null);
    try {
      const recs = await api.recordIntake(token, {
        record_kind: rec.kind, record_ref: rec.ref, status,
        precision: status === 'EATEN' ? 'SAME_AS_RECORD' : 'UNKNOWN',
      });
      onChange(await api.symptomM11(token, symptomId), recs);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : '저장하지 못했어요.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <View style={{ gap: space.md }}>
      {result.red_flags.length > 0 && (
        <View style={styles.flag} accessibilityRole="alert">
          <Text style={styles.flagTitle}>진료가 필요한 신호를 기록했어요</Text>
          {result.red_flags.map((f) => (
            <Text key={f} style={styles.flagText}>
              • {f}
            </Text>
          ))}
          <Text style={styles.flagText}>의료기관 상담을 먼저 받아 보세요.</Text>
        </View>
      )}

      {result.demo && <Text style={styles.hold}>모의 시연 사례예요. 실제 사용자의 식사·증상 기록이 아니에요.</Text>}
      <View style={styles.card}>
        <Text style={styles.title}>확인할 식사 이력</Text>
        <Basis items={['근거가 비슷한 식사는 한 묶음이에요. 묶음 순서는 확률이 아니에요.', '기한·보관 규칙을 먼저 보고, 같은 단계 안에서 잠복기·증상·식품군 근거로 나눴어요.']} />
        {result.abstain && <Text style={styles.hold}>판단 보류 — {result.abstain_reason}</Text>}
        {result.layers.map((layer, i) => (
          <View key={i} style={styles.layer}>
            <Text style={styles.layerTitle}>
              {i + 1}번째로 확인할 묶음{layer.length > 1 ? ` (${layer.length}개 함께 확인)` : ''}
            </Text>
            {layer.map((c) => (
              <CandidateRow key={c.key} c={c} />
            ))}
          </View>
        ))}
        {result.time_unknown.length > 0 && (
          <View style={styles.layer}>
            <Text style={styles.layerTitle}>시간을 비교할 수 없는 기록</Text>
            {result.time_unknown.map((c) => (
              <CandidateRow key={c.key} c={c} />
            ))}
          </View>
        )}
        {result.excluded.map((x) => (
          <Text key={x.key} style={styles.body}>
            • {x.name}: {x.reason}
          </Text>
        ))}
        {result.layers.length === 0 && result.time_unknown.length === 0 && (
          <Text style={styles.body}>기록한 식사가 없어요. 밖에서 먹은 건 '먹은 것'에 적어 주세요.</Text>
        )}
        {result.non_food_notes.map((n) => (
          <Text key={n} style={styles.note}>
            {n}
          </Text>
        ))}
      </View>

      {result.effect && <Text style={styles.effect} accessibilityLiveRegion="polite">{result.effect}</Text>}
      {error && <Text style={styles.err}>{error}</Text>}
      {!stopped && result.question ? (
        <QuestionCard key={result.question.qid} result={result} busy={busy} onAnswer={answer} onStop={() => setStopped(true)} />
      ) : (
        <Text style={styles.note}>
          {stopped ? '질문을 멈췄어요. 지금까지 확인한 기록은 그대로 남아요.' : result.question_end_reason}
        </Text>
      )}

      <IntakeList records={records} onSet={setIntake} />
    </View>
  );
}

export const styles = StyleSheet.create({
  card: { backgroundColor: colors.card, borderRadius: radius.md, padding: space.md, gap: space.sm, ...ink },
  title: { fontSize: font.base, fontWeight: '800', color: colors.text },
  sub: { fontSize: font.sm, fontWeight: '800', color: colors.text, marginTop: space.xs },
  body: { fontSize: font.sm, color: colors.text, lineHeight: 21 },
  note: { fontSize: font.sm, color: colors.text, lineHeight: 21, backgroundColor: colors.soft, padding: space.sm, borderRadius: radius.sm },
  hold: { fontSize: font.sm, fontWeight: '700', color: colors.text, lineHeight: 21, backgroundColor: colors.interior, padding: space.sm, borderRadius: radius.sm, borderWidth: 1, borderColor: colors.line },
  layer: { gap: space.xs, paddingTop: space.xs },
  layerTitle: { fontSize: font.sm, fontWeight: '800', color: colors.primary },
  row: { borderTopWidth: 1, borderTopColor: colors.line, paddingTop: space.sm, gap: space.xs },
  rowHead: { flexDirection: 'row', alignItems: 'center', gap: space.sm, minHeight: 44 },
  name: { fontSize: font.base, fontWeight: '700', color: colors.text, flexShrink: 1 },
  meta: { fontSize: font.sm, color: colors.sub, flexShrink: 1 },
  chevron: { fontSize: font.sm, fontWeight: '700', color: colors.primary },
  conflict: { fontSize: font.sm, color: colors.text, lineHeight: 21, backgroundColor: colors.soft, padding: space.sm, borderRadius: radius.sm },
  detail: { gap: 2, paddingLeft: space.sm, borderLeftWidth: stroke.thin, borderLeftColor: colors.line },
  qcard: { backgroundColor: colors.surface, borderRadius: radius.md, padding: space.md, gap: space.sm, ...ink },
  qstep: { fontSize: font.sm, fontWeight: '700', color: colors.primary },
  qtext: { fontSize: font.base, fontWeight: '800', color: colors.text, lineHeight: 23 },
  input: { ...field, minHeight: 44 },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  chip: { ...pillBase, minHeight: 44, justifyContent: 'center' },
  chipText: { fontSize: font.sm, fontWeight: '700', color: colors.text },
  stop: { minHeight: 44, justifyContent: 'center' },
  link: { fontSize: font.sm, color: colors.primary, textDecorationLine: 'underline' },
  effect: { fontSize: font.sm, fontWeight: '700', color: colors.text, backgroundColor: colors.soft, padding: space.sm, borderRadius: radius.sm },
  err: { fontSize: font.sm, color: colors.warn, fontWeight: '700' },
  flag: { backgroundColor: colors.warnSoft, borderRadius: radius.md, padding: space.md, gap: space.xs, borderWidth: stroke.thin, borderColor: colors.warn },
  flagTitle: { fontSize: font.base, fontWeight: '800', color: colors.warn },
  flagText: { fontSize: font.sm, color: colors.warn, lineHeight: 21, fontWeight: '600' },
});
