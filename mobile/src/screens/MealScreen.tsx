// 먹은 것 기록: 냉장고 밖에서 먹은 음식(외식·배달·직접 조리). 이름을 적으면 먹기 전 경고를 바로 보여준다.
// 배 아파요 분석이 냉장고 '다 먹음' 기록과 함께 이 기록도 본다 (밥경찰 기능, 2026-10-02).
import { useCallback, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';

import { ApiError, DiningType, FoodWarning, Meal, MealFeature, api } from '../api';
import { PostMealCheck } from '../components/PostMealCheck';
import { SHARED_MEAL_ENABLED } from '../features';
import { SharedMealPanel } from '../components/SharedMealPanel';
import { QuickMeals } from '../components/QuickMeals';
import { formatMonthDayTime } from '../dates';
import { colors, font, pillBase, pop, radius, space, stroke } from '../theme';
import { WIDTH, frame, useLayout } from '../layout';

interface Props {
  token: string;
  onClose: () => void;
  onUnauthorized: () => void;
  onSymptom?: () => void; // M1.4: 식후 '불편했어요' → 배 아파요로 이어 기록
}

const WHEN = [
  { hours: 0, label: '지금' },
  { hours: 1, label: '1시간 전' },
  { hours: 3, label: '3시간 전' },
  { hours: 6, label: '6시간 전' },
  { hours: 12, label: '12시간 전' },
  { hours: 24, label: '어제' },
];
const DINING: { value: DiningType; label: string }[] = [
  { value: 'DINING_OUT', label: '외식·배달' },
  { value: 'DIRECT_COOK', label: '직접 만듦' },
  { value: 'UNKNOWN', label: '모름' },
];
const FEATURES: { value: MealFeature; label: string }[] = [
  { value: 'SPICY', label: '매웠음' },
  { value: 'OILY', label: '기름졌음' },
  { value: 'RAW', label: '날것' },
  { value: 'UNDERCOOKED', label: '덜 익은 듯' },
  { value: 'LONG_STORED', label: '오래 둔 음식' },
  { value: 'DOUBTFUL', label: '상태가 애매' },
];
const DINING_LABEL = Object.fromEntries(DINING.map((d) => [d.value, d.label])) as Record<DiningType, string>;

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

function when(iso: string): string {
  return formatMonthDayTime(iso);
}

export function MealScreen({ token, onClose, onUnauthorized, onSymptom }: Props) {
  const { wide, tablet } = useLayout(); // PC 웹 폭 단계 (FINAL-1)
  const [name, setName] = useState('');
  const [hoursAgo, setHoursAgo] = useState(0);
  const [dining, setDining] = useState<DiningType>('UNKNOWN');
  const [features, setFeatures] = useState<MealFeature[]>([]);
  const [ingredients, setIngredients] = useState('');
  const [warnings, setWarnings] = useState<FoodWarning[]>([]);
  const [meals, setMeals] = useState<Meal[]>([]);
  const [saved, setSaved] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const seq = useRef(0);

  const fail = useCallback(
    (e: unknown) => {
      if (e instanceof ApiError && e.status === 401) onUnauthorized();
      else setError(e instanceof ApiError ? e.message : '잠시 후 다시 시도해 주세요.');
    },
    [onUnauthorized],
  );

  const loadMeals = useCallback(() => {
    api.listMeals(token).then(setMeals).catch(fail);
  }, [token, fail]);

  useEffect(loadMeals, [loadMeals]);

  const ingredientList = ingredients
    .split(/[,，、\s]+/)
    .map((t) => t.trim())
    .filter(Boolean);

  // 먹기 전 경고: 이름·주재료가 바뀌면 잠깐 뒤 확인 (늦게 온 응답은 무시)
  useEffect(() => {
    const id = ++seq.current;
    const q = name.trim();
    if (!q) {
      setWarnings([]);
      return;
    }
    const timer = setTimeout(() => {
      api
        .foodWarnings(token, q, ingredientList)
        .then((w) => {
          if (id === seq.current) setWarnings(w);
        })
        .catch(() => undefined);
    }, 300);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [name, ingredients, token]);

  async function save() {
    setError(null);
    if (!name.trim()) {
      setError('먹은 음식 이름을 입력해 주세요.');
      return;
    }
    setBusy(true);
    try {
      const result = await api.createMeal(token, {
        name: name.trim(),
        hours_ago: hoursAgo,
        dining_type: dining,
        features,
        main_ingredients: ingredientList.length ? ingredientList : null,
      });
      setSaved(`기록했어요: ${result.meal.name}`);
      setName('');
      setIngredients('');
      setFeatures([]);
      setHoursAgo(0);
      setDining('UNKNOWN');
      loadMeals();
    } catch (e) {
      fail(e);
    } finally {
      setBusy(false);
    }
  }

  async function remove(meal: Meal) {
    try {
      await api.deleteMeal(token, meal.id);
      loadMeals();
    } catch (e) {
      fail(e);
    }
  }

  return (
    <View style={styles.screen}>
      <View style={[styles.topBar, frame(WIDTH.medium, wide, tablet)]}>
        <Pressable accessibilityRole="button" onPress={onClose} style={styles.closeButton}>
          <Text style={styles.close}>닫기</Text>
        </Pressable>
        <Text style={styles.title} accessibilityRole="header">
          먹은 것 기록
        </Text>
        <View style={{ width: 44 }} />
      </View>
      <ScrollView contentContainerStyle={[styles.content, frame(WIDTH.medium, wide, tablet)]} keyboardShouldPersistTaps="handled">
        {saved && (
          <View style={styles.toast} accessibilityLiveRegion="polite">
            <Text style={styles.toastText}>{saved}</Text>
          </View>
        )}

        {/* PC: 왼쪽 = 기록 입력, 오른쪽 = 식후 상태·최근 기록 (FINAL-1). 모바일은 기존 순서 그대로 */}
        <View style={wide ? styles.wideRow : styles.stack}>
        <View style={wide ? styles.wideLeft : styles.stack}>
        <QuickMeals token={token} onSaved={(m) => { setSaved(m); loadMeals(); }} />
        {!wide && <PostMealCheck token={token} onSaved={setSaved} onSymptom={onSymptom} />}
        {!wide && <SharedMealEntry token={token} />}

        <Text style={styles.label}>직접 입력: 무엇을 먹었나요?</Text>
        <TextInput
          value={name}
          onChangeText={(t) => {
            setName(t);
            setSaved(null);
          }}
          placeholder="예: 닭갈비, 김치찌개, 연어초밥"
          accessibilityLabel="먹은 음식 이름"
          autoCorrect={false}
          maxLength={60}
          style={styles.input}
        />
        {warnings.length > 0 && (
          <View style={styles.warnBox} accessibilityLiveRegion="polite">
            {warnings.map((w) => (
              <Text key={w.code} style={styles.warnText}>
                {w.text}
              </Text>
            ))}
          </View>
        )}

        <Text style={styles.label}>언제</Text>
        <View style={styles.chips} accessibilityRole="radiogroup" accessibilityLabel="언제">
          {WHEN.map((w) => (
            <Chip key={w.hours} label={w.label} on={hoursAgo === w.hours} onPress={() => setHoursAgo(w.hours)} />
          ))}
        </View>

        <Text style={styles.label}>어디서</Text>
        <View style={styles.chips} accessibilityRole="radiogroup" accessibilityLabel="어디서">
          {DINING.map((d) => (
            <Chip key={d.value} label={d.label} on={dining === d.value} onPress={() => setDining(d.value)} />
          ))}
        </View>

        <Text style={styles.label}>특징 (해당하면 고르세요)</Text>
        <View style={styles.chips}>
          {FEATURES.map((f) => {
            const on = features.includes(f.value);
            return (
              <Chip
                key={f.value}
                label={f.label}
                on={on}
                onPress={() => setFeatures(on ? features.filter((x) => x !== f.value) : [...features, f.value])}
                multi
              />
            );
          })}
        </View>

        <Text style={styles.label}>주재료 (쉼표로 구분, 선택)</Text>
        <TextInput
          value={ingredients}
          onChangeText={setIngredients}
          placeholder="예: 닭고기, 양배추"
          accessibilityLabel="주재료"
          autoCorrect={false}
          maxLength={100}
          style={styles.input}
        />

        {error && (
          <Text style={styles.error} accessibilityLiveRegion="assertive" accessibilityRole="alert">
            {error}
          </Text>
        )}
        <Pressable
          accessibilityRole="button"
          disabled={busy}
          onPress={save}
          style={({ pressed }) => [styles.save, (pressed || busy) && { opacity: 0.7 }]}
        >
          {busy ? <ActivityIndicator color={colors.primaryText} accessibilityLabel="저장 중" /> : <Text style={styles.saveText}>기록하기</Text>}
        </Pressable>
        </View>

        <View style={wide ? styles.wideRight : styles.stack}>
        {wide && <PostMealCheck token={token} onSaved={setSaved} onSymptom={onSymptom} />}
        {wide && <SharedMealEntry token={token} />}
        {meals.length > 0 && (
          <View style={styles.card}>
            <Text style={styles.cardTitle}>최근 7일 기록</Text>
            {/* FINAL-2: 먹은 시각을 모르는 기록은 날짜 흐름에 섞지 않고 맨 아래 '먹은 시각 모름'으로 (기록한 시각을 먹은 시각처럼 보이지 않게) */}
            {[...meals.filter((m) => m.eaten_precision !== 'UNKNOWN'), ...meals.filter((m) => m.eaten_precision === 'UNKNOWN')].map((m, i, arr) => (
              <View key={m.id}>
              {(i === 0 || headOf(arr[i - 1]) !== headOf(m)) && <Text style={styles.dayHead}>{headOf(m)}</Text>}
              <View style={styles.row}>
                <View style={{ flex: 1 }}>
                  <Text style={styles.mealName}>{m.name}</Text>
                  <Text style={styles.meta}>
                    {m.eaten_precision === 'UNKNOWN' ? `먹은 시각 모름 (기록 ${when(m.recorded_at ?? m.eaten_at)})` : when(m.eaten_at)}, {DINING_LABEL[m.dining_type]}
                    {m.features.length ? `, ${m.features.map((f) => FEATURES.find((x) => x.value === f)?.label).join('·')}` : ''}
                  </Text>
                </View>
                <Pressable accessibilityRole="button" accessibilityLabel={`${m.name} 기록 지우기`} onPress={() => remove(m)} style={styles.del}>
                  <Text style={styles.delText}>지우기</Text>
                </Pressable>
              </View>
              </View>
            ))}
          </View>
        )}
        </View>
        </View>
        <View style={{ height: space.xxl }} />
      </ScrollView>
    </View>
  );
}

function headOf(m: { eaten_at: string; eaten_precision?: string | null }): string {
  return m.eaten_precision === 'UNKNOWN' ? '먹은 시각 모름' : dayKey(m.eaten_at);
}

function dayKey(iso: string): string {
  const d = new Date(iso);
  return `${d.getMonth() + 1}월 ${d.getDate()}일 (${'일월화수목금토'[d.getDay()]})`;
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg },
  stack: { gap: space.sm },
  wideRow: { flexDirection: 'row', alignItems: 'flex-start', gap: space.lg },
  wideLeft: { width: 520, gap: space.sm },
  wideRight: { flex: 1, minWidth: 0, gap: space.md },
  dayHead: { fontSize: font.sm, fontWeight: '700', color: colors.text, marginTop: space.sm },
  topBar: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    paddingHorizontal: space.lg,
    paddingTop: space.xl + space.md,
    paddingBottom: space.md,
    width: '100%',
    maxWidth: 560,
    alignSelf: 'center',
  },
  closeButton: { ...pillBase, minHeight: 38, paddingHorizontal: space.md },
  close: { fontSize: font.sm, fontWeight: '700', color: colors.text },
  title: { fontSize: font.lg + 1, fontWeight: '800', color: colors.text, letterSpacing: -0.3 },
  content: { paddingHorizontal: space.lg, gap: space.sm, maxWidth: 560, width: '100%', alignSelf: 'center' },
  help: { fontSize: font.sm, color: colors.sub, lineHeight: 20 },
  label: { fontSize: font.sm, fontWeight: '600', color: colors.sub, marginTop: space.sm },
  input: {
    minHeight: 48,
    borderWidth: stroke.thin,
    borderColor: colors.outline,
    borderRadius: radius.md,
    paddingHorizontal: space.md,
    fontSize: font.base,
    color: colors.text,
    backgroundColor: colors.surface,
  },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  chip: {
    minHeight: 44,
    justifyContent: 'center',
    borderWidth: stroke.thin,
    borderColor: colors.outline,
    borderRadius: 999,
    paddingHorizontal: space.md,
    backgroundColor: colors.surface,
  },
  chipOn: { borderColor: colors.outline, backgroundColor: colors.primary },
  chipText: { fontSize: font.sm, fontWeight: '600', color: colors.text },
  chipTextOn: { color: colors.primaryText },
  warnBox: { backgroundColor: colors.warnSoft, borderRadius: radius.md, padding: space.md, gap: space.xs, borderWidth: stroke.thin, borderColor: colors.warn },
  warnText: { fontSize: font.sm, color: colors.warn, lineHeight: 20 },
  error: { fontSize: font.sm, color: colors.danger },
  save: {
    marginTop: space.md,
    minHeight: 48,
    borderRadius: radius.pill,
    backgroundColor: colors.primary,
    borderWidth: stroke.thin,
    borderColor: colors.outline,
    ...pop,
    alignItems: 'center',
    justifyContent: 'center',
  },
  saveText: { color: colors.primaryText, fontSize: font.base, fontWeight: '700' },
  toast: { backgroundColor: colors.soft, borderRadius: radius.md, padding: space.md, borderWidth: stroke.thin, borderColor: colors.outline },
  toastText: { fontSize: font.sm, color: colors.primary },
  card: {
    marginTop: space.lg,
    backgroundColor: colors.diaryBg, // 일기장 종이
    borderRadius: radius.lg,
    borderWidth: stroke.thin,
    borderColor: colors.outline,
    borderLeftWidth: 10, // 일기장 제본 띠
    ...pop,
    padding: space.lg,
    gap: space.md,
  },
  cardTitle: { fontSize: font.base + 1, fontWeight: '800', color: colors.text },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.md },
  mealName: { fontSize: font.sm, fontWeight: '600', color: colors.text },
  meta: { fontSize: font.sm, color: colors.sub, marginTop: 2 },
  del: { minHeight: 44, justifyContent: 'center', paddingHorizontal: space.sm },
  delText: { fontSize: font.sm, color: colors.sub },
});


// M2: 먹은 것 화면 — 함께 먹은 식사(접힘, 원할 때만)
function SharedMealEntry({ token }: { token: string }) {
  const [open, setOpen] = useState(false);
  if (!SHARED_MEAL_ENABLED) return null; // M6: 공동 섭취자 기능 제외(코드 보존)
  return (
    <View style={{ gap: 8 }}>
      <Pressable accessibilityRole="button" onPress={() => setOpen(!open)} style={{ minHeight: 44, justifyContent: 'center' }}>
        <Text style={{ fontSize: 16, fontWeight: '800' }}>함께 먹은 식사 · 초대 코드 {open ? '▲' : '▼'}</Text>
      </Pressable>
      {open && <SharedMealPanel token={token} ask={false} />}
    </View>
  );
}
