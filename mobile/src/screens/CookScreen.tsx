// 요리: 임박 재료로 / 냉장고 재료로 / 재료 조금 부족(QA-01: 예전 이름 '조금만 사면') — 분류 칩 — 요리 카드(재료·장보기 가격·조리 순서·유튜브·이 요리 했어요).
// 추천은 화면에 그려진 뒤에만 노출로 기록한다 (POST /recipes/suggest → /batches/{id}/shown).
import { useCallback, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';

import { RecipeCard } from '../components/RecipeCard';
import { StyleChips } from '../components/StyleChips';
import { ApiError, ItemUseInput, RecipeEventType, RecipeMode, RecipeSuggestion, ShopSort, StyleCount, api, newRequestKey } from '../api';
import type { UseResult } from '../api';
import { CookOutcome } from '../components/CookOutcome';
import { colors, font, ink, pillBase, pillOn, radius, space, stroke } from '../theme';
import { WIDTH, frame, useLayout } from '../layout';
import { Grid } from '../components/Grid';

interface Props {
  token: string;
  onClose: () => void;
  onUnauthorized: () => void;
}

const MODES: { value: RecipeMode; label: string; help: string }[] = [
  { value: 'urgent', label: '임박 재료로', help: '기한이 3일 안으로 남은 재료가 들어가는 요리' },
  { value: 'fridge', label: '냉장고 재료로', help: '지금 냉장고 재료로 만들 수 있는 요리, 더 살 재료가 적은 순' },
  { value: 'shop', label: '재료 조금 부족', help: '냉장고 재료에 몇 가지만 더 사면 만들 수 있는 요리' },
];

const SORTS: { value: ShopSort; label: string }[] = [
  { value: 'count', label: '적게 사는 순' },
  { value: 'price', label: '싸게 사는 순' },
];

const EMPTY_TEXT: Record<RecipeMode, string> = {
  urgent: '기한이 3일 안 남은 재료가 없어요.',
  fridge: '만들 수 있는 요리를 못 찾았어요. 음식 이름을 “두부”처럼 재료 이름으로 적어 보세요.',
  shop: '재료가 조금만 부족한 요리를 찾지 못했어요.',
};

export function CookScreen({ token, onClose, onUnauthorized }: Props) {
  const { wide, tablet } = useLayout(); // PC 웹 폭 단계 (FINAL-1)
  const [mode, setMode] = useState<RecipeMode>('urgent');
  const [sort, setSort] = useState<ShopSort>('count');
  const [style, setStyle] = useState<string | null>(null);
  const [styleCounts, setStyleCounts] = useState<StyleCount[]>([]);
  const [recipes, setRecipes] = useState<RecipeSuggestion[]>([]);
  const [batchId, setBatchId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  // QA-01: 방금 남긴 조리 기록(되돌리기용). 먹은 기록·남은 음식을 남기면 서버가 되돌리기를 거절한다
  const [lastCook, setLastCook] = useState<{ ref: string; name: string } | null>(null);
  const [undoingCook, setUndoingCook] = useState(false);
  async function undoCook() {
    if (!lastCook || undoingCook) return;
    setUndoingCook(true);
    try {
      const r = await api.undoCook(token, lastCook.ref);
      setMessage(`${lastCook.name} 기록을 되돌렸어요: ${r.restored.map((x) => `${x.name}${x.remaining != null ? ` 남은 ${x.remaining}${x.unit ?? ''}` : ''}`).join(', ')}`);
      setLastCook(null);
      setIntakeAsk(null);
      await load(mode, sort, style);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) onUnauthorized();
      else setMessage(e instanceof ApiError ? e.message : '되돌리지 못했어요.');
      setLastCook(null);
    } finally {
      setUndoingCook(false);
    }
  }
  // M1.1: '이 요리 했어요' 뒤 선택 질문 — 실제로 먹었는지 (조리 기록 ≠ 섭취 기록). 건너뛰어도 된다
  const [intakeAsk, setIntakeAsk] = useState<{ ref: string; name: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const request = useRef(0); // 늦게 온 응답 무시

  const load = useCallback(
    async (nextMode: RecipeMode, nextSort: ShopSort, nextStyle: string | null) => {
      const id = ++request.current;
      setLoading(true);
      setError(null);
      try {
        const counts = await api.recipeStyles(token, nextMode);
        // 고른 분류가 이 방식에서 비면 전체로
        const keep = nextStyle && counts.some((c) => c.style === nextStyle && c.count > 0) ? nextStyle : null;
        const batch = await api.suggestRecipes(token, keep, 10, nextMode, nextSort);
        if (id !== request.current) return;
        setStyleCounts(counts);
        setStyle(keep);
        setRecipes(batch.suggestions);
        setBatchId(batch.batch_id);
      } catch (e) {
        if (id !== request.current) return;
        if (e instanceof ApiError && e.status === 401) onUnauthorized();
        else setError(e instanceof ApiError ? e.message : '요리를 불러오지 못했어요.');
      } finally {
        if (id === request.current) setLoading(false);
      }
    },
    [token, onUnauthorized],
  );

  useEffect(() => {
    load(mode, sort, style);
    // 방식·정렬·분류가 바뀔 때만 다시 부른다
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mode, sort]);

  useEffect(() => {
    if (batchId && recipes.length > 0) {
      api.markRecipesShown(token, batchId).catch(() => undefined);
    }
  }, [batchId, recipes.length, token]);

  function recipeEvent(recipe: RecipeSuggestion, eventType: RecipeEventType) {
    if (recipe.recommendation_id) {
      api.recipeEvent(token, recipe.recommendation_id, eventType).catch(() => undefined);
    }
  }

  // M1.5: 요리 기록 요청마다 키 하나(두 번 누름·실패 뒤 재시도 → 한 번만 차감). 성공하면 새 키.
  const cookKey = useRef<string>(newRequestKey());
  async function cook(recipe: RecipeSuggestion, itemIds: string[], uses?: ItemUseInput[]) {
    if (busyId) return;
    setBusyId(recipe.recipe_id);
    setMessage(null);
    try {
      const done = await api.cooked(token, recipe.recipe_id, itemIds, recipe.recommendation_id, uses, cookKey.current);
      cookKey.current = newRequestKey();
      // QA-01: 실제 저장된 결과를 재료마다 모두 보여 준다(다 써서 냉장고에서 빠진 재료도 빠뜨리지 않음)
      const cost = (done.uses ?? []).filter((u) => u.cost_low != null);
      const line = (u: UseResult) => {
        const gone = u.status === 'CONSUMED';
        if (u.mode === 'ALL') return `${u.name} 다 씀 · 냉장고에서 빠졌어요`;
        if (u.mode === 'UNKNOWN') return `${u.name} 쓴 양 모름 · 남은 양 그대로`;
        return `${u.name} ${Number(u.amount)}${u.unit ?? ''} 씀 · ${gone ? '모두 써서 냉장고에서 빠졌어요' : `남은 ${u.remaining == null ? '양 모름' : `${Number(u.remaining)}${u.unit ?? ''}`}`}`;
      };
      const lines = (done.uses ?? []).map(line);
      setMessage(`${recipe.name} 기록: ${lines.length ? lines.join(' / ') : `재료 ${itemIds.length}개를 다 씀으로 기록했어요`}`
        + (cost.length ? ` · 쓴 만큼 약 ${cost.reduce((a, u) => a + (u.cost_low ?? 0), 0).toLocaleString()}~${cost.reduce((a, u) => a + (u.cost_high ?? 0), 0).toLocaleString()}원(참가격 기준 추정)` : ''));
      setIntakeAsk(done.cook_ref ? { ref: done.cook_ref, name: recipe.name } : null);
      setLastCook(done.cook_ref ? { ref: done.cook_ref, name: recipe.name } : null);
      await load(mode, sort, style);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) onUnauthorized();
      else setError(e instanceof ApiError ? e.message : '기록하지 못했어요.');
    } finally {
      setBusyId(null);
    }
  }

  const current = MODES.find((m) => m.value === mode)!;

  return (
    <View style={styles.screen}>
      <View style={[styles.topBar, frame(WIDTH.wide, wide, tablet)]}>
        <Pressable accessibilityRole="button" onPress={onClose} style={styles.closeButton}>
          <Text style={styles.close}>닫기</Text>
        </Pressable>
        <Text style={styles.title}>요리하기</Text>
        <View style={{ width: 44 }} />
      </View>
      <ScrollView contentContainerStyle={[styles.content, frame(WIDTH.wide, wide, tablet)]}>
        <View style={styles.modes} accessibilityRole="tablist">
          {MODES.map((m) => {
            const on = m.value === mode;
            return (
              <Pressable
                key={m.value}
                accessibilityRole="tab"
                accessibilityState={{ selected: on }}
                aria-selected={on}
                onPress={() => setMode(m.value)}
                style={[styles.mode, on && styles.modeOn]}
              >
                <Text style={[styles.modeText, on && styles.modeTextOn]}>{m.label}</Text>
              </Pressable>
            );
          })}
        </View>

        {mode === 'shop' && (
          <View style={styles.sorts} accessibilityRole="radiogroup" accessibilityLabel="정렬">
            {SORTS.map((s) => {
              const on = s.value === sort;
              return (
                <Pressable
                  key={s.value}
                  accessibilityRole="radio"
                  accessibilityState={{ checked: on }}
                  aria-checked={on}
                  onPress={() => setSort(s.value)}
                  style={[styles.sort, on && styles.sortOn]}
                >
                  <Text style={[styles.sortText, on && styles.sortTextOn]}>{s.label}</Text>
                </Pressable>
              );
            })}
          </View>
        )}

        {styleCounts.some((c) => c.count > 0) && (
          <StyleChips styles={styleCounts} selected={style} onSelect={(next) => load(mode, sort, next)} />
        )}

        {message && (
          <View style={styles.toast} accessibilityLiveRegion="polite">
            <Text style={styles.toastText}>{message}</Text>
            {lastCook && (
              <Pressable accessibilityRole="button" accessibilityLabel={`${lastCook.name} 요리 기록 되돌리기`} disabled={undoingCook} onPress={undoCook}
                style={({ pressed }) => [styles.undoCook, (pressed || undoingCook) && { opacity: 0.85 }]}>
                <Text style={styles.undoCookText}>{undoingCook ? '되돌리는 중…' : '요리 기록 되돌리기(재료 양 원래대로)'}</Text>
              </Pressable>
            )}
            {intakeAsk && (
              <CookOutcome
                token={token}
                cookRef={intakeAsk.ref}
                name={intakeAsk.name}
                onDone={(msg) => {
                  setIntakeAsk(null);
                  if (msg) setLastCook(null); // 먹은 기록·남은 음식이 생기면 통째 되돌리기는 하지 않는다(서버도 거절)
                  if (msg) setMessage(msg);
                }}
              />
            )}
          </View>
        )}
        {error && (
          <View style={styles.errorBox} accessibilityLiveRegion="assertive">
            <Text style={styles.error} accessibilityRole="alert">
              {error}
            </Text>
            <Pressable accessibilityRole="button" onPress={() => load(mode, sort, style)} style={styles.retry}>
              <Text style={styles.retryText}>다시 불러오기</Text>
            </Pressable>
          </View>
        )}

        {loading ? (
          <ActivityIndicator style={{ marginVertical: space.xl }} color={colors.primary} accessibilityLabel="요리 불러오는 중" />
        ) : recipes.length === 0 ? (
          <Text style={styles.empty}>{EMPTY_TEXT[mode]}</Text>
        ) : (
          <Grid cols={wide ? 3 : tablet ? 2 : 1}>
            {recipes.map((r) => (
              <RecipeCard
                key={r.recipe_id}
                recipe={r}
                busy={busyId === r.recipe_id}
                onCooked={cook}
                onEvent={recipeEvent}
              />
            ))}
          </Grid>
        )}
        {recipes.some((r) => r.source === 'FOODSAFETY') && (
          <Text style={styles.source}>레시피 출처: 식품의약품안전처 식품안전나라 조리식품 레시피</Text>
        )}
        <View style={{ height: space.xxl }} />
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
    width: '100%',
    maxWidth: 560,
    alignSelf: 'center',
  },
  closeButton: { ...pillBase, minHeight: 38, paddingHorizontal: space.md },
  close: { fontSize: font.sm, fontWeight: '700', color: colors.text },
  title: { fontSize: font.lg + 1, fontWeight: '800', color: colors.text, letterSpacing: -0.3 },
  content: { paddingHorizontal: space.lg, gap: space.md, maxWidth: 560, width: '100%', alignSelf: 'center' },
  modes: {
    flexDirection: 'row',
    backgroundColor: colors.surface,
    borderRadius: radius.pill,
    borderWidth: stroke.thin,
    borderColor: colors.outline,
    padding: space.xs,
    gap: space.xs,
  },
  mode: { flex: 1, minHeight: 42, borderRadius: radius.pill, alignItems: 'center', justifyContent: 'center' },
  modeOn: { backgroundColor: colors.primary },
  modeText: { fontSize: font.sm, fontWeight: '700', color: colors.text },
  modeTextOn: { color: colors.primaryText },
  help: { fontSize: font.sm, color: colors.sub, lineHeight: 20 },
  sorts: { flexDirection: 'row', gap: space.sm },
  sort: { ...pillBase },
  sortOn: { ...pillOn },
  sortText: { fontSize: font.sm, fontWeight: '700', color: colors.text },
  sortTextOn: { color: colors.primaryText, fontWeight: '600' },
  toast: { backgroundColor: colors.soft, borderRadius: radius.md, padding: space.md, ...ink },
  toastText: { fontSize: font.sm, color: colors.primary },
  intakeChip: { ...pillBase, minHeight: 44, justifyContent: 'center' },
  intakeChipText: { fontSize: font.sm, fontWeight: '700', color: colors.text },
  error: { fontSize: font.sm, color: colors.danger, flex: 1 },
  errorBox: { flexDirection: 'row', alignItems: 'center', gap: space.md },
  retry: { ...pillBase },
  retryText: { fontSize: font.sm, fontWeight: '600', color: colors.text },
  source: { fontSize: font.sm, color: colors.text, textAlign: 'center', paddingTop: space.sm },
  empty: { fontSize: font.sm, color: colors.sub, lineHeight: 21, paddingVertical: space.lg },
  undoCook: { alignSelf: 'flex-start', minHeight: 40, paddingHorizontal: space.md, justifyContent: 'center', borderRadius: 999, borderWidth: 2, borderColor: colors.outline, backgroundColor: colors.card },
  undoCookText: { fontSize: font.sm, fontWeight: '700', color: colors.primary },
});
