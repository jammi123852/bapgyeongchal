// 배 아파요: 식후 불편감을 기록하면 그 전 3일 안에 먹은 음식 중 확인해 볼 만한 음식을 보여준다.
// 민감정보라 별도 동의가 있어야 쓰고, 끄면 기록을 전부 지운다. 결과는 진단이 아니다 (서버 고정 문구 표시).
import { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';

import { ApiError, ProfileItem, SymptomCheck, SymptomLog, SymptomType, api } from '../api';
import { formatMonthDayTime } from '../dates';
import { colors, pillBase, pop, radius, space, stroke } from '../theme';

interface Props {
  token: string;
  onClose: () => void;
  onUnauthorized: () => void;
  onMeal: () => void; // 먹은 것 기록 화면
}

const SYMPTOMS: { value: SymptomType; label: string }[] = [
  { value: 'STOMACH_PAIN', label: '복통' },
  { value: 'DIARRHEA', label: '설사' },
  { value: 'VOMITING', label: '구토' },
  { value: 'NAUSEA', label: '메스꺼움' },
  { value: 'RASH', label: '두드러기·가려움' },
  { value: 'HEARTBURN', label: '속쓰림' },
  { value: 'FEVER', label: '발열' },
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
  return formatMonthDayTime(iso);
}

// 여럿 고르는 칩은 checkbox, 하나만 고르는 칩은 radio (스크린리더가 선택 방식을 읽도록)
function Chip({ label, on, onPress, multi = false }: { label: string; on: boolean; onPress: () => void; multi?: boolean }) {
  return (
    <Pressable
      accessibilityRole={multi ? 'checkbox' : 'radio'}
      accessibilityState={{ checked: on }}
      aria-checked={on}
      onPress={onPress}
      style={[styles.chip, on && styles.chipOn]}
    >
      <Text style={[styles.chipText, on && styles.chipTextOn]}>{label}</Text>
    </Pressable>
  );
}

export function SymptomScreen({ token, onClose, onUnauthorized, onMeal }: Props) {
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [picked, setPicked] = useState<SymptomType[]>([]);
  const [hoursAgo, setHoursAgo] = useState(0);
  const [severity, setSeverity] = useState(2);
  const [result, setResult] = useState<SymptomCheck | null>(null);
  const [history, setHistory] = useState<SymptomLog[]>([]);
  // 내 기록에서 반복된 특징 / 알레르기 설정
  const [profileItems, setProfileItems] = useState<ProfileItem[]>([]);
  const [allergenOptions, setAllergenOptions] = useState<{ code: string; label: string }[]>([]);
  const [allergens, setAllergens] = useState<string[]>([]);
  const [showAllergy, setShowAllergy] = useState(false);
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
    api.symptomProfile(token).then(setProfileItems).catch(() => setProfileItems([]));
  }, [token]);

  useEffect(() => {
    api.allergenOptions().then(setAllergenOptions).catch(() => undefined);
    api.myAllergens(token).then((a) => setAllergens(a.allergens)).catch(() => undefined);
  }, [token]);

  async function toggleAllergen(code: string) {
    const next = allergens.includes(code) ? allergens.filter((c) => c !== code) : [...allergens, code];
    setAllergens(next);
    try {
      setAllergens((await api.setAllergens(token, next)).allergens);
    } catch (e) {
      fail(e);
    }
  }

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
            <Text style={styles.cardTitle}>원인 후보</Text>
            <Text style={styles.note}>
              {when(result.window_start)}부터 {when(result.symptom.occurred_at)}까지 먹은 음식이에요. 위에 있을수록 먼저 확인해 보세요
            </Text>
            {result.suspects.length === 0 ? (
              <Text style={styles.body}>이 기간에 기록한 음식이 없어요. 냉장고 밖에서 먹은 음식은 “먹은 것 기록”에 남겨 주세요.</Text>
            ) : (
              result.suspects.map((s) => (
                <View key={s.item_id} style={styles.suspect}>
                  <View style={styles.suspectHead}>
                    {s.rank <= 3 && <Text style={styles.rank}>{s.rank}</Text>}
                    <Text style={styles.suspectName}>{s.name}</Text>
                    <View style={[styles.badge, { backgroundColor: LEVEL_STYLE[s.level].bg }]}>
                      <Text style={[styles.badgeText, { color: LEVEL_STYLE[s.level].fg }]}>확인 {s.level}</Text>
                    </View>
                  </View>
                  <Text style={styles.note}>
                    {s.hours_before === 0 ? '1시간 안에 먹음' : `${s.hours_before}시간 전에 먹음`}
                    {s.times_eaten > 1 ? `, ${s.times_eaten}번 먹음` : ''}
                    {s.source === 'meal' ? (s.dining_type === 'DINING_OUT' ? ', 외식·배달' : ', 먹은 것 기록') : ', 냉장고 재료'}
                  </Text>
                  {s.reasons.map((r) => (
                    <Text key={r.code} style={styles.reason}>
                      • {r.text}
                    </Text>
                  ))}
                  {s.advice && <Text style={styles.advice}>{s.advice}</Text>}
                  {s.rank <= 3 &&
                    s.notes.map((n) => (
                      <Text key={n} style={styles.noteLine}>
                        알아두기: {n}
                      </Text>
                    ))}
                </View>
              ))
            )}
            <View style={styles.plan}>
              <Text style={styles.cardTitle}>증상 {result.care_day}일째 할 일</Text>
              {result.care.map((c) => (
                <Text key={c} style={styles.reason}>
                  • {c}
                </Text>
              ))}
            </View>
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
              <Chip key={s.value} label={s.label} on={picked.includes(s.value)} onPress={() => toggle(s.value)} multi />
            ))}
          </View>
          <Text style={styles.label}>언제부터</Text>
          <View style={styles.chips} accessibilityRole="radiogroup" accessibilityLabel="언제부터">
            {WHEN.map((w) => (
              <Chip key={w.hours} label={w.label} on={hoursAgo === w.hours} onPress={() => setHoursAgo(w.hours)} />
            ))}
          </View>
          <Text style={styles.label}>정도</Text>
          <View style={styles.chips} accessibilityRole="radiogroup" accessibilityLabel="정도">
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

        <Pressable accessibilityRole="button" onPress={onMeal} style={styles.mealLink}>
          <Text style={styles.secondaryText}>냉장고 밖에서 먹은 음식 기록하기</Text>
        </Pressable>

        {profileItems.some((p) => p.count >= 2) && (
          <View style={styles.card}>
            <Text style={styles.cardTitle}>내 기록에서 반복된 특징</Text>
            {profileItems
              .filter((p) => p.count >= 2)
              .map((p) => (
                <Text key={p.label} style={styles.reason}>
                  • 불편감 기록 {p.total}번 중 {p.count}번, {p.label}이 원인 후보에 올랐어요
                </Text>
              ))}
            <Text style={styles.note}>음식 불내증 같은 진단이 아니에요. 계속 관찰해 보세요.</Text>
          </View>
        )}

        <View style={styles.card}>
          <Pressable accessibilityRole="button" onPress={() => setShowAllergy(!showAllergy)} style={styles.allergyHead}>
            <Text style={styles.cardTitle}>알레르기 재료</Text>
            <Text style={styles.note}>{allergens.length ? `${allergens.length}개 선택` : '고르지 않음'}</Text>
          </Pressable>
          {showAllergy && (
            <>
              <View style={styles.chips}>
                {allergenOptions.map((o) => (
                  <Chip key={o.code} label={o.label} on={allergens.includes(o.code)} onPress={() => toggleAllergen(o.code)} multi />
                ))}
              </View>
            </>
          )}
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
        <Pressable accessibilityRole="button" onPress={onClose} hitSlop={12} style={styles.closeButton}>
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
  close: { fontSize: 14, fontWeight: '700', color: colors.text },
  closeButton: { ...pillBase, minHeight: 38, paddingHorizontal: space.md },
  title: { fontSize: 20, fontWeight: '800', color: colors.text, letterSpacing: -0.3 },
  content: { paddingHorizontal: space.lg, gap: space.md, paddingBottom: space.xl, maxWidth: 560, width: '100%', alignSelf: 'center' },
  card: {
    backgroundColor: '#F7FBFD', // 보건실 기록지 (차분하게, 장식 없음)
    borderRadius: radius.md,
    padding: space.md,
    borderWidth: stroke.thin,
    borderColor: colors.outline,
    gap: space.sm,
  },
  cardTitle: { fontSize: 15, fontWeight: '700', color: colors.text },
  body: { fontSize: 14, color: colors.text, lineHeight: 21 },
  note: { fontSize: 14, color: colors.text, lineHeight: 21 },
  label: { fontSize: 13, color: colors.sub, marginTop: space.xs },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  chip: {
    borderWidth: stroke.thin,
    borderColor: colors.outline,
    borderRadius: radius.lg,
    paddingHorizontal: space.md,
    paddingVertical: space.xs + 2,
    backgroundColor: colors.card,
  },
  chipOn: { borderColor: colors.outline, backgroundColor: colors.soft },
  chipText: { fontSize: 14, color: colors.text },
  chipTextOn: { color: colors.primary, fontWeight: '600' },
  primary: {
    alignSelf: 'flex-start',
    backgroundColor: colors.primary,
    borderRadius: radius.pill,
    borderWidth: stroke.thin,
    borderColor: colors.outline,
    ...pop,
    paddingHorizontal: space.md,
    paddingVertical: space.sm,
    marginTop: space.xs,
  },
  primaryText: { color: colors.primaryText, fontSize: 14, fontWeight: '600' },
  danger: { backgroundColor: colors.danger, borderRadius: radius.pill, borderWidth: stroke.thin, borderColor: colors.outline, paddingHorizontal: space.md, paddingVertical: space.sm },
  suspect: { borderTopWidth: 1, borderTopColor: colors.line, paddingTop: space.sm, gap: 2 },
  suspectHead: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: space.sm },
  suspectName: { fontSize: 15, fontWeight: '700', color: colors.text, flex: 1 },
  badge: { borderRadius: radius.sm, paddingHorizontal: space.sm, paddingVertical: 2 },
  badgeText: { fontSize: 12, fontWeight: '700' },
  reason: { fontSize: 14, color: colors.text, lineHeight: 20 },
  care: { backgroundColor: colors.bg, borderRadius: radius.sm, padding: space.sm, marginTop: space.xs },
  careStrong: { backgroundColor: colors.warnSoft },
  rank: {
    width: 24,
    height: 24,
    borderRadius: 12,
    backgroundColor: colors.primary,
    color: colors.primaryText,
    fontSize: 12,
    fontWeight: '700',
    textAlign: 'center',
    lineHeight: 24,
    overflow: 'hidden',
  },
  advice: { fontSize: 14, color: colors.text, backgroundColor: colors.soft, borderRadius: radius.sm, padding: space.sm, marginTop: space.xs },
  noteLine: { fontSize: 14, color: colors.text, lineHeight: 21 },
  secondaryText: { color: colors.primary, fontSize: 14, fontWeight: '700' },
  plan: { borderTopWidth: 1, borderTopColor: colors.line, paddingTop: space.md, gap: space.xs },
  mealLink: {
    minHeight: 48,
    borderRadius: radius.md,
    borderWidth: stroke.thin,
    borderColor: colors.outline,
    backgroundColor: colors.surface,
    alignItems: 'center',
    justifyContent: 'center',
  },
  allergyHead: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', minHeight: 44 },
  careText: { fontSize: 13, color: colors.text, lineHeight: 19 },
  historyRow: { flexDirection: 'row', alignItems: 'center', gap: space.md },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.md },
  cancel: { fontSize: 14, color: colors.sub },
  offLink: { alignSelf: 'center', padding: space.sm },
  error: { fontSize: 13, color: colors.danger },
});
