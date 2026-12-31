// 요리 뒤 '어떻게 드셨나요?' (M1.3) — 선택 사항. 고르지 않아도 요리 기록은 이미 끝났다.
// 다 먹었어요 = 내가 먹으려던 분량을 다 먹음(조리한 전체가 없어졌다는 뜻 아님) / 일부 먹고 남겼어요 → 남은 음식(선택)
// 아직 안 먹었어요(나중에 먹을 수 있음) ≠ 먹지 않았어요(내가 안 먹음, 남았다는 뜻은 아님) / 나중에 기록 = 아무것도 확정 안 함
import { useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { ApiError, CookChoice, LeftoverInput, api, newRequestKey } from '../api';
import { MealWhenPicker, WhenValue, toWhen } from './WhenPicker';
import { LeftoverPlanPicker } from './LeftoverPlan';
import { colors, font, pillBase, pillOn, space } from '../theme';

const CHOICES: { value: CookChoice; label: string; done: string }[] = [
  { value: 'ALL', label: '다 먹었어요', done: '먹은 기록을 남겼어요 (방금 먹음)' },
  { value: 'PARTIAL', label: '일부 먹고 남겼어요', done: '일부 먹은 기록을 남겼어요' },
  { value: 'NOT_YET', label: '아직 안 먹었어요', done: '아직 안 먹었다고 남겼어요. 나중에 먹으면 알려 주세요' },
  { value: 'NOT_EATEN', label: '먹지 않았어요', done: '먹지 않았다고 남겼어요' },
  { value: 'LATER', label: '나중에 기록할게요', done: '' },
];
const STORAGE = [
  { value: 'FRIDGE', label: '냉장 보관' }, { value: 'FREEZER', label: '냉동 보관' }, { value: 'ROOM', label: '실온에 둠' },
  { value: 'UNKNOWN', label: '모르겠어요' },
] as const;
const AMOUNT = [
  { value: 'LITTLE', label: '조금' }, { value: 'HALF', label: '절반 정도' }, { value: 'LOTS', label: '많이' }, { value: 'UNKNOWN', label: '양 모름' },
] as const;
const SCOPE = [
  { value: 'MY_PORTION', label: '내 몫에서 남음' }, { value: 'WHOLE', label: '만든 것 전체에서 남음' }, { value: 'UNKNOWN', label: '잘 모르겠어요' },
] as const;

function Pill({ label, on, onPress }: { label: string; on?: boolean; onPress: () => void }) {
  return (
    <Pressable accessibilityRole="button" accessibilityState={{ selected: !!on }} onPress={onPress} style={[styles.pill, on && pillOn]}>
      <Text style={[styles.pillText, on && { color: colors.primaryText }]}>{label}</Text>
    </Pressable>
  );
}

export function CookOutcome({ token, cookRef, name, onDone }: { token: string; cookRef: string; name: string; onDone: (msg: string | null) => void }) {
  const [step, setStep] = useState<'ask' | 'leftover'>('ask');
  const [lo, setLo] = useState<LeftoverInput>({});
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // M1.5: 요리를 실제로 마친 때(선택). 고르지 않으면 '모름' — 버튼 누른 시각을 조리 완료 시각으로 쓰지 않는다
  const [done, setDone] = useState<'NOW' | 'PICK' | 'UNKNOWN' | null>(null);
  const [doneWhen, setDoneWhen] = useState<WhenValue | null>(null);
  const [key] = useState(newRequestKey());
  const cookedWhen = () => (done === 'NOW' ? { precision: 'NOW' } : done === 'PICK' && doneWhen ? toWhen(doneWhen) : done === 'UNKNOWN' ? { precision: 'UNKNOWN' } : undefined);

  async function send(choice: CookChoice, leftover?: LeftoverInput) {
    if (choice === 'LATER') return onDone(null);
    if (busy) return;
    setBusy(true);
    setErr(null);
    try {
      await api.cookOutcome(token, cookRef, choice, undefined, leftover, key, cookedWhen());
      const base = CHOICES.find((c) => c.value === choice)!.done;
      onDone(leftover?.storage ? `${base} · 남은 음식을 '먹은 것' 화면의 보관 목록에 넣었어요` : base);
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : '저장하지 못했어요. 다시 눌러 주세요.');
    } finally {
      setBusy(false);
    }
  }

  const DoneRow = (
    <View style={{ gap: space.xs }}>
      <Text style={styles.sub}>요리를 마친 때 (선택 · 남은 음식 보관 시간 확인에 써요)</Text>
      <View style={styles.row}>
        {([['NOW', '방금 마쳤어요'], ['PICK', '다른 때'], ['UNKNOWN', '모름']] as const).map(([v, l]) => (
          <Pill key={v} label={l} on={done === v} onPress={() => setDone(done === v ? null : v)} />
        ))}
      </View>
      {done === 'PICK' && <MealWhenPicker value={doneWhen} onChange={setDoneWhen} allowNow={false} />}
    </View>
  );
  if (step === 'leftover') {
    return (
      <View style={styles.box} accessibilityLabel="남은 음식">
        <Text style={styles.q}>남은 {name}은(는) 어떻게 할까요? (모두 선택)</Text>
        {DoneRow}
        {/* QA-01: 예정 보관 기간(선택) → 보관 방법 안내. 아래 '실제로 둔 곳'은 사용자가 직접 고른다(추천을 실제 보관으로 기록하지 않음) */}
        <LeftoverPlanPicker
          load={(plan) => {
            const w = cookedWhen() as Record<string, string> | undefined;
            const at = w?.precision === 'NOW' ? new Date().toISOString() : w?.precision === 'EXACT' ? w.at : null;
            return api.planAdvice(token, name, plan, at);
          }}
        />
        <Text style={styles.sub}>실제로 둔 곳</Text>
        <View style={styles.row}>{STORAGE.map((s) => <Pill key={s.value} label={s.label} on={lo.storage === s.value} onPress={() => setLo({ ...lo, storage: s.value })} />)}</View>
        <Text style={styles.sub}>남은 양</Text>
        <View style={styles.row}>{AMOUNT.map((s) => <Pill key={s.value} label={s.label} on={lo.amount === s.value} onPress={() => setLo({ ...lo, amount: s.value })} />)}</View>
        <Text style={styles.sub}>어디서 남았나요</Text>
        <View style={styles.row}>{SCOPE.map((s) => <Pill key={s.value} label={s.label} on={lo.scope === s.value} onPress={() => setLo({ ...lo, scope: s.value })} />)}</View>
        {err && <Text style={styles.err}>{err}</Text>}
        <View style={styles.row}>
          <Pill label="저장" onPress={() => send('PARTIAL', { storage: lo.storage ?? 'UNKNOWN', amount: lo.amount, scope: lo.scope })} />
          <Pill label="버렸어요" onPress={() => send('PARTIAL')} />
          <Pill label="남은 음식은 나중에" onPress={() => send('PARTIAL')} />
        </View>
      </View>
    );
  }
  return (
    <View style={styles.box} accessibilityLabel="어떻게 드셨나요">
      <Text style={styles.q}>요리 완료! ‘{name}’ 어떻게 드셨나요? (선택)</Text>
      {DoneRow}
      <View style={styles.row}>
        {CHOICES.map((c) => (
          <Pill key={c.value} label={c.label} onPress={() => (c.value === 'PARTIAL' ? setStep('leftover') : send(c.value))} />
        ))}
      </View>
      {err && <Text style={styles.err}>{err}</Text>}
    </View>
  );
}

const styles = StyleSheet.create({
  box: { gap: space.sm, marginTop: space.sm },
  q: { fontSize: font.sm, color: colors.primary, fontWeight: '700' },
  sub: { fontSize: font.sm, color: colors.text, fontWeight: '700' },
  row: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  pill: { ...pillBase, minHeight: 44, justifyContent: 'center' },
  pillText: { fontSize: font.sm, fontWeight: '700', color: colors.text },
  err: { fontSize: font.sm, color: colors.warn, fontWeight: '700' },
});
