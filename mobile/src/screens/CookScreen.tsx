// 요리: 임박 재료로 / 냉장고 재료로 / 조금만 사면 — 분류 칩 — 요리 카드(재료·장보기 가격·조리 순서·유튜브·이 요리 했어요).
// 추천은 화면에 그려진 뒤에만 노출로 기록한다 (POST /recipes/suggest → /batches/{id}/shown).
import { useCallback, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';

import { RecipeCard } from '../components/RecipeCard';
import { StyleChips } from '../components/StyleChips';
import { ApiError, RecipeEventType, RecipeMode, RecipeSuggestion, ShopSort, StyleCount, api } from '../api';
import { colors, font, radius, space } from '../theme';

interface Props {
  token: string;
  onClose: () => void;
  onUnauthorized: () => void;
}

const MODES: { value: RecipeMode; label: string; help: string }[] = [
  { value: 'urgent', label: '임박 재료로', help: '기한이 3일 안으로 남은 재료가 들어가는 요리' },
  { value: 'fridge', label: '냉장고 재료로', help: '지금 냉장고 재료로 만들 수 있는 요리, 더 살 재료가 적은 순' },
  { value: 'shop', label: '조금만 사면', help: '냉장고 재료에 몇 가지만 더 사면 되는 요리' },
];

const SORTS: { value: ShopSort; label: string }[] = [
  { value: 'count', label: '적게 사는 순' },
  { value: 'price', label: '싸게 사는 순' },
];

const EMPTY_TEXT: Record<RecipeMode, string> = {
  urgent: '기한이 3일 안으로 남은 재료가 없어요. “냉장고 재료로”에서 지금 만들 수 있는 요리를 볼 수 있어요.',
  fridge: '냉장고 재료로 만들 수 있는 요리를 찾지 못했어요. 음식 이름을 “두부”, “계란”처럼 재료 이름으로 적으면 더 잘 찾아요.',
  shop: '조금만 사면 되는 요리를 찾지 못했어요.',
};

export function CookScreen({ token, onClose, onUnauthorized }: Props) {
  const [mode, setMode] = useState<RecipeMode>('urgent');
  const [sort, setSort] = useState<ShopSort>('count');
  const [style, setStyle] = useState<string | null>(null);
  const [styleCounts, setStyleCounts] = useState<StyleCount[]>([]);
  const [recipes, setRecipes] = useState<RecipeSuggestion[]>([]);
  const [batchId, setBatchId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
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

  async function cook(recipe: RecipeSuggestion, itemIds: string[]) {
    setBusyId(recipe.recipe_id);
    setMessage(null);
    try {
      await api.cooked(token, recipe.recipe_id, itemIds, recipe.recommendation_id);
      setMessage(`${recipe.name}: 재료 ${itemIds.length}개를 다 먹음으로 기록했어요`);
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
      <View style={styles.topBar}>
        <Pressable accessibilityRole="button" onPress={onClose} style={styles.closeButton}>
          <Text style={styles.close}>닫기</Text>
        </Pressable>
        <Text style={styles.title}>요리하기</Text>
        <View style={{ width: 44 }} />
      </View>
      <ScrollView contentContainerStyle={styles.content}>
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
        <Text style={styles.help}>{current.help}</Text>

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
          <>
            {recipes.map((r) => (
              <RecipeCard
                key={r.recipe_id}
                recipe={r}
                busy={busyId === r.recipe_id}
                onCooked={cook}
                onEvent={recipeEvent}
              />
            ))}
            {recipes.some((r) => r.source === 'FOODSAFETY') && (
              <Text style={styles.source}>레시피 출처: 식품의약품안전처 식품안전나라 조리식품 레시피</Text>
            )}
          </>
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
  closeButton: { minHeight: 44, minWidth: 44, justifyContent: 'center' },
  close: { fontSize: font.sm, fontWeight: '600', color: colors.text },
  title: { fontSize: font.lg, fontWeight: '700', color: colors.text },
  content: { paddingHorizontal: space.lg, gap: space.md, maxWidth: 560, width: '100%', alignSelf: 'center' },
  modes: {
    flexDirection: 'row',
    backgroundColor: colors.surface,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.line,
    padding: space.xs,
    gap: space.xs,
  },
  mode: { flex: 1, minHeight: 44, borderRadius: radius.md - space.xs, alignItems: 'center', justifyContent: 'center' },
  modeOn: { backgroundColor: colors.primary },
  modeText: { fontSize: font.sm, fontWeight: '600', color: colors.text },
  modeTextOn: { color: colors.primaryText },
  help: { fontSize: font.sm, color: colors.sub, lineHeight: 20 },
  sorts: { flexDirection: 'row', gap: space.sm },
  sort: {
    minHeight: 44,
    paddingHorizontal: space.md,
    borderRadius: 999,
    borderWidth: 1,
    borderColor: colors.line,
    backgroundColor: colors.surface,
    justifyContent: 'center',
  },
  sortOn: { borderColor: colors.primary, backgroundColor: colors.primary },
  sortText: { fontSize: font.sm, fontWeight: '600', color: colors.text },
  sortTextOn: { color: colors.primaryText, fontWeight: '600' },
  toast: { backgroundColor: colors.soft, borderRadius: radius.md, padding: space.md },
  toastText: { fontSize: font.sm, color: colors.primary },
  error: { fontSize: font.sm, color: colors.danger, flex: 1 },
  errorBox: { flexDirection: 'row', alignItems: 'center', gap: space.md },
  retry: {
    minHeight: 44,
    justifyContent: 'center',
    paddingHorizontal: space.md,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.line,
    backgroundColor: colors.surface,
  },
  retryText: { fontSize: font.sm, fontWeight: '600', color: colors.text },
  source: { fontSize: font.xs, color: colors.sub, textAlign: 'center', paddingTop: space.sm },
  empty: { fontSize: font.sm, color: colors.sub, lineHeight: 21, paddingVertical: space.lg },
});
