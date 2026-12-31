// M1.2: 확인할 식사 이력(섭취 한 번 단위) + 기록하지 않은 식사 찾기(탐색형) + 기존 기록 확인(확인형).
// - 진료가 필요한 신호를 가장 먼저 보여 주고, 질문은 언제든 건너뛰거나 그만할 수 있다.
// - 기록이 없는 시간을 '안 먹은 시간'으로 보지 않는다. '없어요'라고 답한 범위만 '확인됨'.
// - 식사가 새로 늘어나도 위험이 커졌다는 뜻이 아니다(문구로 분명히).
// - M1.1 패널의 조각(CandidateRow·QuestionCard·IntakeList)을 그대로 쓴다.
import { useState } from 'react';

import { M14Detail } from './M14Detail';
import { Pressable, Text, TextInput, View } from 'react-native';

import { ApiError, M11Result, M12Answer, M12Result, MealInput, MealRecordCheck, api } from '../api';
import { formatMonthDayTime } from '../dates';
import { space } from '../theme';
import { CandidateRow, Chip, IntakeList, QuestionCard, styles } from './M11Panel';
import { MealWhenPicker, WhenValue } from './WhenPicker';
import { Basis } from './Basis';

const ORIGINS: { value: NonNullable<MealInput['origin']>; label: string }[] = [
  { value: 'EAT_OUT', label: '외식' },
  { value: 'DELIVERY', label: '배달·포장' },
  { value: 'SNACK', label: '간식·음료' },
  { value: 'LEFTOVER', label: '남은 음식' },
  { value: 'HOME', label: '직접 만든 음식' },
  { value: 'OTHER', label: '기타' },
];

// 새 식사 입력(M1.3): 이름만 있어도 된다. 먹은 때는 버튼으로(시각 모름 가능). 날짜·시각을 글자로 치지 않는다.
// 불편감 확인 중 추가한 식사는 기본적으로 '이번 확인용'이고, 고르면 평소 식사 기록에도 남긴다(동의 철회 시 처리 다름).
function MealForm({ onSubmit, busy, submitLabel }: { onSubmit: (m: MealInput) => void; busy: boolean; submitLabel: string }) {
  const [name, setName] = useState('');
  const [origin, setOrigin] = useState<MealInput['origin']>();
  const [when, setWhen] = useState<WhenValue | null>(null);
  const [keep, setKeep] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  function submit() {
    if (!name.trim()) return setErr('음식 이름이나 간단한 설명을 적어 주세요.');
    const base = { name: name.trim(), origin, keep_general: keep };
    const w = when;
    if (!w || w.precision === 'UNKNOWN') return onSubmit({ ...base, precision: 'UNKNOWN' });
    if (w.precision === 'NOW') return onSubmit({ ...base, precision: 'EXACT', eaten_at: new Date().toISOString() });
    if (w.precision === 'EXACT') return onSubmit({ ...base, precision: 'EXACT', eaten_at: w.at });
    if (w.precision === 'RANGE') return onSubmit({ ...base, precision: 'RANGE', earliest: w.earliest, latest: w.latest });
    onSubmit({ ...base, precision: 'DATE', date: w.date });
  }
  return (
    <View style={{ gap: space.sm }}>
      <TextInput value={name} onChangeText={setName} placeholder="먹은 음식 (예: 회사 근처 국밥)" accessibilityLabel="먹은 음식" style={styles.input} />
      <View style={styles.chips} accessibilityRole="radiogroup" accessibilityLabel="식사 종류">
        {ORIGINS.map((o) => (
          <Chip key={o.value} label={o.label} on={origin === o.value} onPress={() => setOrigin(origin === o.value ? undefined : o.value)} />
        ))}
      </View>
      <Text style={styles.sub}>언제 드셨어요? (모르면 '기억나지 않아요')</Text>
      <MealWhenPicker value={when} onChange={setWhen} />
      <Chip label={keep ? '✓ 평소 식사 기록에도 저장' : '평소 식사 기록에도 저장'} on={keep} onPress={() => setKeep(!keep)} />
      <Text style={styles.meta}>이번 확인에만 써요. 기록 동의를 끄면 함께 지워져요.</Text>
      {err && <Text style={styles.err}>{err}</Text>}
      <Chip label={busy ? '저장 중…' : submitLabel} onPress={() => !busy && submit()} />
    </View>
  );
}

function ExploreCard({ result, busy, onAnswer, onStop }: {
  result: M12Result;
  busy: boolean;
  onAnswer: (a: M12Answer) => void;
  onStop: () => void;
}) {
  const q = result.question!;
  const [adding, setAdding] = useState(false);
  return (
    <View style={styles.qcard} accessibilityLabel="기록하지 않은 식사 확인 질문">
      <Text style={styles.qstep}>기록 확인 질문 {result.answered + 1} · 기록하지 않은 식사 찾기</Text>
      <Text style={styles.qtext}>{q.text}</Text>
      {adding ? (
        <MealForm busy={busy} submitLabel="이 식사 추가" onSubmit={(m) => onAnswer({ qid: q.qid, value: 'ADD', meals: [m] })} />
      ) : (
        <View style={styles.chips}>
          <Chip label="네, 추가할게요" onPress={() => setAdding(true)} />
          <Chip label="없어요" onPress={() => onAnswer({ qid: q.qid, value: 'NONE' })} />
          <Chip label="일부만 기억나요" onPress={() => onAnswer({ qid: q.qid, value: 'PARTIAL' })} />
          <Chip label="기억나지 않아요" onPress={() => onAnswer({ qid: q.qid, value: 'DK' })} />
          <Chip label="건너뛰기" onPress={() => onAnswer({ qid: q.qid, value: 'SKIP' })} />
          <Chip label="나중에 기록할게요" onPress={() => onAnswer({ qid: q.qid, value: 'LATER' })} />
        </View>
      )}
      <Pressable accessibilityRole="button" onPress={onStop} disabled={busy} style={styles.stop}>
        <Text style={styles.link}>질문 그만하기 (지금까지 기록은 그대로 남아요)</Text>
      </Pressable>
    </View>
  );
}

function TimeUnknownCard({ result, onAnswer, onStop }: { result: M12Result; onAnswer: (a: M12Answer) => void; onStop: () => void }) {
  const q = result.question!;
  const [when, setWhen] = useState<WhenValue | null>(null);
  const [err, setErr] = useState<string | null>(null);
  function send() {
    const w = when;
    if (!w || w.precision === 'UNKNOWN') return onAnswer({ qid: q.qid, value: 'DK' });
    if (w.precision === 'NOW') return onAnswer({ qid: q.qid, value: 'ENTER', times: [new Date().toISOString()] });
    if (w.precision === 'EXACT') return onAnswer({ qid: q.qid, value: 'ENTER', times: [w.at] });
    if (w.precision === 'RANGE') return onAnswer({ qid: q.qid, value: 'ENTER', ranges: [[w.earliest, w.latest]] });
    const d0 = new Date(`${w.date}T00:00:00`);
    onAnswer({ qid: q.qid, value: 'ENTER', ranges: [[d0.toISOString(), new Date(Math.min(d0.getTime() + 86399000, Date.now())).toISOString()]] });
  }
  return (
    <View style={styles.qcard}>
      <Text style={styles.qstep}>기록 확인 질문 {result.answered + 1}</Text>
      <Text style={styles.qtext}>{q.text}</Text>
      <MealWhenPicker value={when} onChange={(w) => { setWhen(w); setErr(null); }} />
      {err && <Text style={styles.err}>{err}</Text>}
      <View style={styles.chips}>
        <Chip label="고른 때로 저장" onPress={() => (when ? send() : setErr('먹은 때를 골라 주세요.'))} />
        <Chip label="기억나지 않아요" onPress={() => onAnswer({ qid: q.qid, value: 'DK' })} />
      </View>
      <Pressable accessibilityRole="button" onPress={onStop} style={styles.stop}>
        <Text style={styles.link}>질문 그만하기 (지금까지 기록은 그대로 남아요)</Text>
      </Pressable>
    </View>
  );
}

export function M12Panel({ token, symptomId, result, records, onChange, mode = 'simple', onDetail }: {
  token: string;
  symptomId: string;
  result: M12Result;
  records: MealRecordCheck[];
  onChange: (r: M12Result, recs?: MealRecordCheck[]) => void;
  mode?: 'simple' | 'detail';
  onDetail?: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [stopped, setStopped] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [addOpen, setAddOpen] = useState(false);
  const [dupMeal, setDupMeal] = useState<MealInput | null>(null);
  const [pending, setPending] = useState<M12Answer | null>(null);

  async function run<T>(fn: () => Promise<T>, after: (v: T) => Promise<void> | void) {
    setBusy(true);
    setError(null);
    try {
      await after(await fn());
    } catch (e) {
      if (e instanceof ApiError && e.status === 409 && e.message.includes('비슷한 기록')) setError(e.message);
      else setError(e instanceof ApiError ? e.message : '저장하지 못했어요. 연결을 확인하고 다시 시도해 주세요.');
      throw e;
    } finally {
      setBusy(false);
    }
  }

  async function answer(a: M12Answer) {
    try {
      await run(() => api.answerM12(token, symptomId, a, mode), async (r) => {
        setPending(null);
        onChange(r, await api.mealRecords(token).catch(() => records));
      });
    } catch (e) {
      if (e instanceof ApiError && e.status === 409 && a.meals) setPending(a);
    }
  }

  async function addMeal(m: MealInput, force = false) {
    try {
      await run(() => api.addMeals(token, [m], force, 'SYMPTOM'), async () => {
        setDupMeal(null);
        setAddOpen(false);
        const [r, recs] = await Promise.all([api.symptomM12(token, symptomId, mode), api.mealRecords(token)]);
        onChange({ ...r, effect: `'${m.name}' 추가했어요. 확인할 식사 ${result.n_candidates}개 → ${r.n_candidates}개` }, recs);
      });
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) setDupMeal(m);
    }
  }

  async function setIntake(rec: MealRecordCheck, status: 'EATEN' | 'NOT_EATEN' | 'UNKNOWN') {
    try {
      await run(
        () => api.recordIntake(token, { record_kind: rec.kind, record_ref: rec.ref, status, precision: status === 'EATEN' ? 'SAME_AS_RECORD' : 'UNKNOWN' }),
        async (recs) => onChange(await api.symptomM12(token, symptomId, mode), recs),
      );
    } catch {
      /* 오류 문구는 run 이 표시 */
    }
  }

  const q = result.question;
  const days = Object.entries(result.days);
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
        <Basis items={['먹은 때가 다르면 같은 음식도 따로 봐요.', '근거가 비슷한 식사는 한 묶음이에요. 묶음 순서는 확률이 아니에요.']} />
        {result.abstain && <Text style={styles.hold}>판단 보류 — {result.abstain_reason}</Text>}
        {result.layers.map((layer, i) => (
          <View key={i} style={styles.layer}>
            <Text style={styles.layerTitle}>
              {i + 1}번째로 확인할 묶음{layer.length > 1 ? ` (${layer.length}개 함께 확인)` : ''}
            </Text>
            {layer.map((c) => (
              <CandidateRow key={c.key} c={c} links={result.links[c.key]} />
            ))}
          </View>
        ))}
        {result.time_unknown.length > 0 && (
          <View style={styles.layer}>
            <Text style={styles.layerTitle}>먹은 시각을 몰라 시간 비교를 못 한 기록</Text>
            {result.time_unknown.map((c) => (
              <CandidateRow key={c.key} c={c} links={result.links[c.key]} />
            ))}
          </View>
        )}
        {result.excluded.map((x) => (
          <Text key={x.key} style={styles.body}>
            • {x.name}: {x.reason}
          </Text>
        ))}
        {result.layers.length === 0 && result.time_unknown.length === 0 && (
          <Text style={styles.body}>비교할 식사 기록이 없어요. 기억나는 식사를 아래에서 추가하세요.</Text>
        )}
        {result.non_food_notes.map((n) => (
          <Text key={n} style={styles.note}>
            {n}
          </Text>
        ))}
      </View>

      {result.effect && (
        <Text style={styles.effect} accessibilityLiveRegion="polite">
          {result.effect}
        </Text>
      )}
      {error && <Text style={styles.err}>{error}</Text>}
      {pending && (
        <Chip label="다른 식사가 맞아요 — 그래도 추가" onPress={() => answer({ ...pending, force_duplicate: true })} />
      )}

      {!stopped && q ? (
        q.qtype === 'EXPLORE' ? (
          <ExploreCard key={q.qid} result={result} busy={busy} onAnswer={answer} onStop={() => setStopped(true)} />
        ) : q.qtype === 'TIME_UNKNOWN' ? (
          <TimeUnknownCard key={q.qid} result={result} onAnswer={answer} onStop={() => setStopped(true)} />
        ) : (
          <QuestionCard
            key={q.qid}
            result={result as unknown as M11Result}
            busy={busy}
            onAnswer={(a) => answer(a)}
            onStop={() => setStopped(true)}
          />
        )
      ) : (
        <Text style={styles.note}>{stopped ? '질문을 멈췄어요. 지금까지 확인한 기록은 그대로 남아요.' : result.question_end_reason}</Text>
      )}
      <Basis label="확인 범위" items={[result.scope_note]} />
      {mode === 'simple' && result.far_available && !q && result.range_dates?.FAR && (
        // M1.4: 기본 질문은 최근 3일만. 원할 때만 그 이전(4~10일 전) 범위를 한 번 더 묻는다
        <Chip label={`그 이전 식사도 확인하기 (${result.range_dates.FAR.from.slice(0, 5)}~${result.range_dates.FAR.to.slice(0, 5)})`}
          onPress={() => run(() => api.symptomM12(token, symptomId, 'simple', true), async (r) => onChange(r, records))} />
      )}
      {mode === 'simple' && onDetail && (
        <Chip label="더 자세히 확인하기 (질문 더 받기)" onPress={() => { setStopped(false); onDetail(); }} />
      )}

      <View style={styles.card}>
        <Text style={styles.title}>기록 범위 확인</Text>
        {Object.entries(result.coverage).map(([k, v]) => (
          <Text key={k} style={styles.body}>
            • {k}: {v}
          </Text>
        ))}
        {mode === 'detail' && <Text style={styles.body}>날짜별 기록</Text>}
        {mode === 'detail' && days.map(([d, c]) => (
          <Text key={d} style={styles.meta}>
            {d.slice(5)} · 먹은 기록 {c.eaten} · 조리만 {c.cook_only} · 시각 불확실 {c.time_unknown}
          </Text>
        ))}
        {addOpen ? (
          <MealForm busy={busy} submitLabel="식사 추가" onSubmit={(m) => addMeal(m)} />
        ) : (
          <Chip label="+ 기록하지 않은 식사 추가" onPress={() => setAddOpen(true)} />
        )}
        {dupMeal && <Chip label="다른 식사가 맞아요 — 그래도 추가" onPress={() => addMeal(dupMeal, true)} />}
      </View>

      <IntakeList records={records} onSet={setIntake} />
      {mode === 'detail' && <M14Detail token={token} symptomId={symptomId} />}
      <Text style={styles.meta}>마지막 갱신 {formatMonthDayTime(new Date().toISOString())}</Text>
    </View>
  );
}
