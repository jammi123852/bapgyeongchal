// '먹은 것' 화면(M1.4): 식사 후 몸은 어땠나요 — 선택 기록. 매 식사 응답을 요구하지 않고 알림도 만들지 않는다.
// - 건강 관련 기록이라 불편감 기록 동의가 있어야 저장한다(동의 전에는 안내만).
// - 한 식사에 여러 번 남길 수 있고 이전 기록을 덮어쓰지 않는다(식후 1시간 괜찮음 → 6시간 불편 모두 유지).
// - '괜찮았어요'는 안전하다는 뜻이 아니고 '불편했어요'는 이 음식 때문이라는 뜻이 아니다.
// - 반복 기록 현황은 '같은 음식 기록 보기'를 눌렀을 때만 펼친다.
import { useCallback, useEffect, useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { ApiError, MealCheckTarget, RepeatSummary, api, newRequestKey } from '../api';
import { colors, font, ink, pillBase, pillOn, radius, space } from '../theme';
import { Basis } from '../components/Basis';

function Pill({ label, on, onPress, disabled }: { label: string; on?: boolean; onPress: () => void; disabled?: boolean }) {
  return (
    <Pressable accessibilityRole="button" accessibilityState={{ selected: !!on, disabled: !!disabled }} disabled={disabled}
      onPress={onPress} style={[styles.pill, on && pillOn, disabled && { opacity: 0.5 }]}>
      <Text style={[styles.pillText, on && { color: colors.primaryText }]}>{label}</Text>
    </Pressable>
  );
}

export function RepeatView({ r }: { r: RepeatSummary }) {
  return (
    <View style={{ gap: space.xs }} accessibilityLabel="같은 음식 기록 현황">
      {r.levels.map((l, i) => (
        <View key={i} style={styles.level}>
          <Text style={styles.sub}>{l.label}</Text>
          <Text style={styles.meta}>기록 {l.confirmed}회 · {l.period} · {l.basis}</Text>
          {l.checks ? (
            <Text style={styles.meta}>
              식후 상태를 남긴 식사 {l.checks.meals_with_check}회(괜찮았어요만 {l.checks.ok_only} · 불편했어요만 {l.checks.uncomfortable_only}
              {l.checks.both_ok_and_uncomfortable ? ` · 시간대별로 둘 다 ${l.checks.both_ok_and_uncomfortable}` : ''}
              {l.checks.dk_only ? ` · 잘 모르겠어요 ${l.checks.dk_only}` : ''}) · 남기지 않은 식사 {l.checks.no_check}회
            </Text>
          ) : (
            <Text style={styles.meta}>식후 상태는 불편감 기록에 동의한 뒤에만 함께 보여요.</Text>
          )}
          {l.planned_note && <Text style={styles.meta}>{l.planned_note}</Text>}
        </View>
      ))}
      <Basis items={[r.notice]} />
    </View>
  );
}

function Row({ it, token, consent, onDone, onSymptom }: { it: MealCheckTarget; token: string; consent: boolean; onDone: (m: string) => void;
  onSymptom?: () => void }) {
  const [busy, setBusy] = useState(false);
  const [key, setKey] = useState(newRequestKey());
  const [msg, setMsg] = useState<string | null>(null);
  const [offer, setOffer] = useState(false);
  const [rep, setRep] = useState<RepeatSummary | null>(null);
  const [open, setOpen] = useState(false);
  async function send(state: 'OK' | 'UNCOMFORTABLE' | 'DK') {
    if (busy) return;
    setBusy(true);
    try {
      const r = await api.addMealCheck(token, { intake_key: it.key, state }, key);
      setKey(newRequestKey());
      setMsg(r.message);
      setOffer(r.offer_symptom);
      setOpen(false);
      onDone(`${it.name}: '${r.label}' 기록`);
    } catch (e) {
      setMsg(e instanceof ApiError ? e.message : '저장하지 못했어요. 다시 눌러 주세요.');
    } finally {
      setBusy(false);
    }
  }
  return (
    <View style={styles.row}>
      <Text style={styles.name}>{it.name}</Text>
      <Text style={styles.meta}>{it.eaten}{it.leftover ? ' · 남은 음식' : ''}</Text>
      {it.checks && it.checks.length > 0 && (
        <Text style={styles.meta}>남긴 식후 상태: {it.checks.map((c) => `${c.observed} ${c.label}`).join(' → ')}</Text>
      )}
      {!open ? (
        <View style={styles.pills}>
          <Pill label={it.checks && it.checks.length ? '지금 상태 더 남기기' : '식사 후 몸은 어땠나요?'} onPress={() => setOpen(true)} disabled={!consent} />
          <Pill label={rep ? '같은 음식 기록 닫기' : '같은 음식 기록 보기'} onPress={async () => {
            if (rep) return setRep(null);
            try { setRep(await api.repeatIntake(token, it.key)); } catch { setMsg('기록을 불러오지 못했어요.'); }
          }} />
        </View>
      ) : (
        <View style={styles.pills}>
          <Pill label="괜찮았어요" disabled={busy} onPress={() => send('OK')} />
          <Pill label="불편했어요" disabled={busy} onPress={() => send('UNCOMFORTABLE')} />
          <Pill label="잘 모르겠어요" disabled={busy} onPress={() => send('DK')} />
          <Pill label="나중에 기록할게요" onPress={() => setOpen(false)} />
        </View>
      )}
      {msg && <Text style={styles.note}>{msg}</Text>}
      {offer && onSymptom && (
        <View style={styles.pills}>
          <Pill label="배 아파요에서 자세히 기록하기" onPress={onSymptom} />
          <Pill label="지금은 간단하게만" onPress={() => setOffer(false)} />
        </View>
      )}
      {rep && <RepeatView r={rep} />}
    </View>
  );
}

export function PostMealCheck({ token, onSaved, onSymptom }: { token: string; onSaved: (m: string) => void; onSymptom?: () => void }) {
  const [data, setData] = useState<{ consent: boolean; items: MealCheckTarget[] } | null>(null);
  const [open, setOpen] = useState(false);
  const load = useCallback(() => {
    api.mealCheckTargets(token).then(setData).catch(() => setData(null));
  }, [token]);
  useEffect(load, [load]);
  if (!data || data.items.length === 0) return null;
  return (
    <View style={styles.card} accessibilityLabel="식사 후 상태">
      <Pressable accessibilityRole="button" onPress={() => setOpen(!open)}>
        <Text style={styles.title}>식사 후 상태 기록 (선택) {open ? '▲' : '▼'}</Text>
      </Pressable>
      {open && (
        <>
          <Text style={styles.meta}>원할 때만 남기면 돼요.</Text>
          {!data.consent && <Text style={styles.note}>'배 아파요'에서 기록 동의를 하면 남길 수 있어요.</Text>}
          {data.items.slice(0, 6).map((it) => (
            <Row key={it.key} it={it} token={token} consent={data.consent} onSymptom={onSymptom} onDone={(m) => { onSaved(m); load(); }} />
          ))}
        </>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  card: { backgroundColor: colors.card, borderRadius: radius.md, padding: space.md, gap: space.sm, ...ink },
  title: { fontSize: font.base, fontWeight: '800', color: colors.text, minHeight: 44, textAlignVertical: 'center', paddingTop: 10 },
  sub: { fontSize: font.sm, fontWeight: '700', color: colors.text },
  name: { fontSize: font.base, fontWeight: '700', color: colors.text },
  meta: { fontSize: font.sm, color: colors.sub, lineHeight: 20 },
  note: { fontSize: font.sm, color: colors.text, backgroundColor: colors.soft, padding: space.xs, borderRadius: radius.sm },
  notice: { fontSize: font.sm, color: colors.text, lineHeight: 20 },
  row: { borderTopWidth: 1, borderTopColor: colors.line, paddingTop: space.sm, gap: space.xs },
  level: { gap: 2, paddingVertical: space.xs },
  pills: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  pill: { ...pillBase, minHeight: 44, justifyContent: 'center' },
  pillText: { fontSize: font.sm, fontWeight: '700', color: colors.text },
});
