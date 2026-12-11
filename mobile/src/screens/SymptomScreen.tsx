// 배 아파요: 식후 불편감을 기록하면 그 전 3일 안에 먹은 음식 중 확인해 볼 만한 음식을 보여준다.
// 민감정보라 별도 동의가 있어야 쓰고, 끄면 기록을 전부 지운다. 결과는 진단이 아니다 (서버 고정 문구 표시).
import { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';

import { ApiError, SymptomCheck, SymptomLog, SymptomType, api } from '../api';
import { colors, radius, space } from '../theme';

interface Props {
  token: string;
  onClose: () => void;
  onUnauthorized: () => void;
}

const SYMPTOMS: { value: SymptomType; label: string }[] = [
  { value: 'STOMACH_PAIN', label: '복통' },
  { value: 'DIARRHEA', label: '설사' },
  { value: 'VOMITING', label: '구토' },
  { value: 'NAUSEA', label: '메스꺼움' },
  { value: 'RASH', label: '두드러기·가려움' },
  { value: 'OTHER', label: '기타' },
];
const SYMPTOM_LABEL = Object.fromEntries(SYMPTOMS.map((s) => [s.value, s.label])) as Record<SymptomType, string>;

const WHEN: { hours: number; label: string }[] = [
  { hours: 0, label: '지금' },
  { hours: 3, label: '3시간 전' },
  { hours: 6, label: '6시간 전' },
  { hours: 12, label: '12시간 전' },
  { hours: 24, label: '어제' },
];

const SEVERITY = [
  { value: 1, label: '약함' },
  { value: 2, label: '보통' },
  { value: 3, label: '심함' },
];

const LEVEL_STYLE = {
  높음: { bg: colors.warnSoft, fg: colors.warn },
  보통: { bg: colors.soft, fg: colors.primary },
  낮음: { bg: colors.bg, fg: colors.sub },
} as const;

function when(iso: string): string {
  const d = new Date(iso);
  return `${d.getMonth() + 1}/${d.getDate()} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
}

function Chip({ label, on, onPress }: { label: string; on: boolean; onPress: () => void }) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ selected: on }}
      onPress={onPress}
      style={[styles.chip, on && styles.chipOn]}
    >
      <Text style={[styles.chipText, on && styles.chipTextOn]}>{label}</Text>
    </Pressable>
  );
}

export function SymptomScreen({ token, onClose, onUnauthorized }: Props) {
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [picked, setPicked] = useState<SymptomType[]>([]);
  const [hoursAgo, setHoursAgo] = useState(0);
  const [severity, setSeverity] = useState(2);
  const [result, setResult] = useState<SymptomCheck | null>(null);
  const [history, setHistory] = useState<SymptomLog[]>([]);
  const [busy, setBusy] = useState(false);
  const [confirmOff, setConfirmOff] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const fail = useCallback(
    (e: unknown) => {
      if (e instanceof ApiError && e.status === 401) onUnauthorized();
      else setError(e instanceof ApiError ? e.message : '잠시 후 다시 시도해 주세요.');
    },
    [onUnauthorized],
  );

  const loadHistory = useCallback(() => {
    api.listSymptoms(token).then(setHistory).catch(() => setHistory([]));
  }, [token]);

  useEffect(() => {
    api
      .symptomConsent(token)
      .then((c) => {
        setEnabled(c.enabled);
        if (c.enabled) loadHistory();
      })
      .catch(fail);
  }, [token, loadHistory, fail]);

  async function agree() {
    setError(null);
    try {
      await api.giveSymptomConsent(token);
      setEnabled(true);
      loadHistory();
    } catch (e) {
      fail(e);
    }
  }

  async function turnOff() {
    setError(null);
    try {
      await api.withdrawSymptomConsent(token);
      setEnabled(false);
      setResult(null);
      setHistory([]);
      setConfirmOff(false);
    } catch (e) {
      fail(e);
    }
  }

  async function submit() {
    setError(null);
    setBusy(true);
    try {
      setResult(await api.reportSymptom(token, picked, severity, hoursAgo));
      setPicked([]);
      loadHistory();
    } catch (e) {
      fail(e);
    } finally {
      setBusy(false);
    }
  }

  async function open(log: SymptomLog) {
    setError(null);
    try {
      setResult(await api.checkSymptom(token, log.id));
    } catch (e) {
      fail(e);
    }
  }

  async function remove(log: SymptomLog) {
    setError(null);
    try {
      await api.deleteSymptom(token, log.id);
      if (result?.symptom.id === log.id) setResult(null);
      loadHistory();
    } catch (e) {
      fail(e);
    }
  }

  function toggle(value: SymptomType) {
    setPicked((p) => (p.includes(value) ? p.filter((v) => v !== value) : [...p, value]));
  }

  let body;
  if (enabled === null) {
    body = <ActivityIndicator style={{ marginTop: space.xl }} color={colors.primary} />;
  } else if (!enabled) {
    body = (
      <View style={styles.card}>
        <Text style={styles.cardTitle}>불편감 기록 사용 동의</Text>
        <Text style={styles.body}>
          배가 아프거나 탈이 났을 때 기록하면, 그 전 3일 안에 냉장고 앱에서 먹은 음식 중 확인해 볼 만한 음식을 보여줘요.
        </Text>
        <Text style={styles.body}>
          • 저장하는 것: 증상 종류, 정도, 시작 시각만 (메모는 받지 않아요){'\n'}
          • 건강 관련 정보라 이 동의가 있을 때만 저장해요{'\n'}
          • 언제든 끌 수 있고, 끄면 기록이 모두 지워져요{'\n'}
          • 의학적 진단이 아니에요
        </Text>
        <Pressable accessibilityRole="button" onPress={agree} style={styles.primary}>
          <Text style={styles.primaryText}>동의하고 사용하기</Text>
        </Pressable>
      </View>
    );
  } else {
    body = (
      <>
        {result && (
          <View style={styles.card}>
            <Text style={styles.cardTitle}>확인해 볼 만한 음식</Text>
            <Text style={styles.note}>
              {when(result.window_start)} ~ {when(result.symptom.occurred_at)} 사이에 먹은 음식 · 위에 있을수록 먼저 확인해 보세요
            </Text>
            {result.suspects.length === 0 ? (
              <Text style={styles.body}>이 기간에 '다 먹음'·'일부 먹음'으로 기록한 음식이 없어요.</Text>
            ) : (
              result.suspects.map((s) => (
                <View key={s.item_id} style={styles.suspect}>
                  <View style={styles.suspectHead}>
                    <Text style={styles.suspectName}>{s.name}</Text>
                    <View style={[styles.badge, { backgroundColor: LEVEL_STYLE[s.level].bg }]}>
                      <Text style={[styles.badgeText, { color: LEVEL_STYLE[s.level].fg }]}>확인 {s.level}</Text>
                    </View>
                  </View>
                  <Text style={styles.note}>
                    {s.hours_before === 0 ? '1시간 안에 먹음' : `${s.hours_before}시간 전에 먹음`}
                    {s.times_eaten > 1 ? ` · ${s.times_eaten}번 먹음` : ''}
                  </Text>
                  {s.reasons.map((r) => (
                    <Text key={r.code} style={styles.reason}>
                      • {r.text}
                    </Text>
                  ))}
                </View>
              ))
            )}
            <View style={[styles.care, result.symptom.severity === 3 && styles.careStrong]}>
              <Text style={styles.careText}>{result.seek_care}</Text>
            </View>
            <Text style={styles.note}>{result.notice}</Text>
          </View>
        )}

        <View style={styles.card}>
          <Text style={styles.cardTitle}>어떤 증상이 있나요?</Text>
          <View style={styles.chips}>
            {SYMPTOMS.map((s) => (
              <Chip key={s.value} label={s.label} on={picked.includes(s.value)} onPress={() => toggle(s.value)} />
            ))}
          </View>
          <Text style={styles.label}>언제부터</Text>
          <View style={styles.chips}>
            {WHEN.map((w) => (
              <Chip key={w.hours} label={w.label} on={hoursAgo === w.hours} onPress={() => setHoursAgo(w.hours)} />
            ))}
          </View>
          <Text style={styles.label}>정도</Text>
          <View style={styles.chips}>
            {SEVERITY.map((s) => (
              <Chip key={s.value} label={s.label} on={severity === s.value} onPress={() => setSeverity(s.value)} />
            ))}
          </View>
          <Pressable
            accessibilityRole="button"
            disabled={picked.length === 0 || busy}
            onPress={submit}
            style={[styles.primary, (picked.length === 0 || busy) && { opacity: 0.4 }]}
          >
            <Text style={styles.primaryText}>{busy ? '확인하는 중…' : '최근 3일 먹은 음식 확인'}</Text>
          </Pressable>
        </View>

        {history.length > 0 && (
          <View style={styles.card}>
            <Text style={styles.cardTitle}>지난 기록</Text>
            {history.map((h) => (
              <View key={h.id} style={styles.historyRow}>
                <Pressable accessibilityRole="button" onPress={() => open(h)} style={{ flex: 1 }}>
                  <Text style={styles.body}>
                    {when(h.occurred_at)} · {h.symptoms.map((s) => SYMPTOM_LABEL[s]).join(', ')} ·{' '}
                    {SEVERITY[h.severity - 1]?.label}
                  </Text>
                </Pressable>
                <Pressable accessibilityRole="button" accessibilityLabel="기록 지우기" onPress={() => remove(h)} hitSlop={8}>
                  <Text style={styles.cancel}>지우기</Text>
                </Pressable>
              </View>
            ))}
          </View>
        )}

        {!confirmOff ? (
          <Pressable accessibilityRole="button" onPress={() => setConfirmOff(true)} style={styles.offLink}>
            <Text style={styles.cancel}>불편감 기록 끄기</Text>
          </Pressable>
        ) : (
          <View style={styles.card}>
            <Text style={styles.body}>끄면 지금까지의 불편감 기록이 모두 지워져요.</Text>
            <View style={styles.row}>
              <Pressable accessibilityRole="button" onPress={turnOff} style={styles.danger}>
                <Text style={styles.primaryText}>끄고 모두 지우기</Text>
              </Pressable>
              <Pressable accessibilityRole="button" onPress={() => setConfirmOff(false)} hitSlop={8}>
                <Text style={styles.cancel}>취소</Text>
              </Pressable>
            </View>
          </View>
        )}
      </>
    );
  }

  return (
    <View style={styles.screen}>
      <View style={styles.topBar}>
        <Pressable accessibilityRole="button" onPress={onClose} hitSlop={12}>
          <Text style={styles.close}>닫기</Text>
        </Pressable>
        <Text style={styles.title}>배 아파요</Text>
        <View style={{ width: 32 }} />
      </View>
      <ScrollView contentContainerStyle={styles.content}>
        {error && <Text style={styles.error}>{error}</Text>}
        {body}
      </ScrollView>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg },
  topBar: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    paddingHorizontal: space.lg,
    paddingTop: space.xl + space.md,
    paddingBottom: space.md,
  },
  close: { fontSize: 15, color: colors.sub },
  title: { fontSize: 18, fontWeight: '700', color: colors.text },
  content: { paddingHorizontal: space.lg, gap: space.md, paddingBottom: space.xl, maxWidth: 560, width: '100%', alignSelf: 'center' },
  card: {
    backgroundColor: colors.card,
    borderRadius: radius.md,
    padding: space.md,
    borderWidth: 1,
    borderColor: colors.line,
    gap: space.sm,
  },
  cardTitle: { fontSize: 15, fontWeight: '700', color: colors.text },
  body: { fontSize: 14, color: colors.text, lineHeight: 21 },
  note: { fontSize: 13, color: colors.sub, lineHeight: 19 },
  label: { fontSize: 13, color: colors.sub, marginTop: space.xs },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  chip: {
    borderWidth: 1,
    borderColor: colors.line,
    borderRadius: radius.lg,
    paddingHorizontal: space.md,
    paddingVertical: space.xs + 2,
    backgroundColor: colors.card,
  },
  chipOn: { borderColor: colors.primary, backgroundColor: colors.soft },
  chipText: { fontSize: 14, color: colors.text },
  chipTextOn: { color: colors.primary, fontWeight: '600' },
  primary: {
    alignSelf: 'flex-start',
    backgroundColor: colors.primary,
    borderRadius: radius.sm,
    paddingHorizontal: space.md,
    paddingVertical: space.sm,
    marginTop: space.xs,
  },
  primaryText: { color: colors.primaryText, fontSize: 14, fontWeight: '600' },
  danger: { backgroundColor: colors.danger, borderRadius: radius.sm, paddingHorizontal: space.md, paddingVertical: space.sm },
  suspect: { borderTopWidth: 1, borderTopColor: colors.line, paddingTop: space.sm, gap: 2 },
  suspectHead: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: space.sm },
  suspectName: { fontSize: 15, fontWeight: '700', color: colors.text, flex: 1 },
  badge: { borderRadius: radius.sm, paddingHorizontal: space.sm, paddingVertical: 2 },
  badgeText: { fontSize: 12, fontWeight: '700' },
  reason: { fontSize: 14, color: colors.text, lineHeight: 20 },
  care: { backgroundColor: colors.bg, borderRadius: radius.sm, padding: space.sm, marginTop: space.xs },
  careStrong: { backgroundColor: colors.warnSoft },
  careText: { fontSize: 13, color: colors.text, lineHeight: 19 },
  historyRow: { flexDirection: 'row', alignItems: 'center', gap: space.md },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.md },
  cancel: { fontSize: 14, color: colors.sub },
  offLink: { alignSelf: 'center', padding: space.sm },
  error: { fontSize: 13, color: colors.danger },
});
