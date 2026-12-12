// 홈: 오늘 먼저 먹을 것(상위 3개 + 이유) → 임박 재료로 만들 요리 → 나머지 냉장고 목록. 모든 항목에서 원탭 기록.
import { useCallback, useEffect, useRef, useState } from 'react';
import {
  ActivityIndicator,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from 'react-native';

import { ActionButtons } from '../components/ActionButtons';
import { RecipeCard } from '../components/RecipeCard';
import { StyleChips } from '../components/StyleChips';
import {
  ActionType,
  ApiError,
  EatFirstBatch,
  InventoryItem,
  RecipeEventType,
  RecipeSuggestion,
  StyleCount,
  api,
} from '../api';
import { dDayLabel } from '../dates';
import { rescheduleReminders } from '../reminders';

const REMAINING_LABEL: Record<string, string> = { '0.75': '3/4 남음', '0.50': '절반 남음', '0.25': '1/4 남음' };

function remainingLabel(ratio: string | null): string | null {
  if (ratio === null || Number(ratio) >= 1) return null;
  return REMAINING_LABEL[ratio] ?? `${Math.round(Number(ratio) * 100)}% 남음`;
}
import { colors, radius, space } from '../theme';

interface Props {
  token: string;
  onAdd: () => void;
  onInfo: () => void;
  onStats: () => void;
  onSymptom: () => void;
  onUnauthorized: () => void;
}

const ACTION_DONE_TEXT: Record<ActionType, string> = {
  CONSUMED: '다 먹음으로 기록했어요',
  PARTIALLY_CONSUMED: '남은 양을 기록했어요',
  DISCARDED: '버림으로 기록했어요',
  MARKED_EXPIRED: '기한 지남으로 기록했어요',
};

export function HomeScreen({ token, onAdd, onInfo, onStats, onSymptom, onUnauthorized }: Props) {
  const [batch, setBatch] = useState<EatFirstBatch | null>(null);
  const [items, setItems] = useState<InventoryItem[]>([]);
  const [recipes, setRecipes] = useState<RecipeSuggestion[]>([]);
  const [recipeBatchId, setRecipeBatchId] = useState<string | null>(null);
  const [recipeStyles, setRecipeStyles] = useState<StyleCount[]>([]);
  // 보관위치 필터 (냉장고 나머지 목록만, 이미 받은 목록을 화면에서 거른다). null = 전체
  const [storageFilter, setStorageFilter] = useState<string | null>(null);
  const [style, setStyle] = useState<string | null>(null); // null = 전체
  const styleRef = useRef<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleError = useCallback(
    (e: unknown) => {
      if (e instanceof ApiError && e.status === 401) {
        onUnauthorized();
        return;
      }
      setError(e instanceof ApiError ? e.message : '불러오지 못했어요.');
    },
    [onUnauthorized],
  );

  // 요리 추천은 부가 기능: 실패해도 홈은 그대로 보여준다.
  // 분류만 바꿀 때는 이것만 다시 부른다 (Eat-First 를 다시 계산하면 추천 기록이 쌓인다).
  const loadRecipes = useCallback(
    (nextStyle: string | null) => {
      api
        .recipeStyles(token)
        .then((counts) => {
          setRecipeStyles(counts);
          // 고른 분류가 비면 전체로 돌아간다 (예: 그 재료를 다 먹음)
          const keep = nextStyle && counts.some((c) => c.style === nextStyle && c.count > 0) ? nextStyle : null;
          styleRef.current = keep;
          setStyle(keep);
          return api.suggestRecipes(token, keep);
        })
        .then((next) => {
          setRecipes(next.suggestions);
          setRecipeBatchId(next.batch_id);
        })
        .catch(() => {
          setRecipeStyles([]);
          setRecipes([]);
          setRecipeBatchId(null);
        });
    },
    [token],
  );

  const load = useCallback(async () => {
    setError(null);
    try {
      const [nextBatch, nextItems] = await Promise.all([api.eatFirst(token), api.listItems(token)]);
      setBatch(nextBatch);
      setItems(nextItems);
      loadRecipes(styleRef.current);
      rescheduleReminders(token).catch(() => undefined); // 켜져 있을 때만, 실패해도 홈은 그대로
    } catch (e) {
      handleError(e);
    } finally {
      setLoading(false);
    }
  }, [token, handleError, loadRecipes]);

  useEffect(() => {
    load();
  }, [load]);

  // 추천이 화면에 그려진 뒤에만 노출로 기록한다 (계산만 되고 안 보인 추천은 노출 아님).
  useEffect(() => {
    if (batch && batch.entries.length > 0) {
      api.markShown(token, batch.batch_id).catch(() => undefined);
    }
  }, [batch, token]);

  // 요리 카드도 화면에 그려진 뒤에만 노출로 기록한다 (분류를 바꾸면 새 batch).
  useEffect(() => {
    if (recipeBatchId && recipes.length > 0) {
      api.markRecipesShown(token, recipeBatchId).catch(() => undefined);
    }
  }, [recipeBatchId, recipes.length, token]);

  // 카드 펼침·유튜브 버튼 기록. 실패해도 화면 동작에는 영향 없음.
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
      await load();
    } catch (e) {
      handleError(e);
    } finally {
      setBusyId(null);
    }
  }

  async function act(
    item: InventoryItem,
    action: ActionType,
    remainingRatio?: string,
    recommendationId?: string,
  ) {
    setBusyId(item.id);
    setMessage(null);
    try {
      await api.act(token, item.id, action, { remainingRatio, recommendationId });
      setMessage(`${item.custom_name}: ${ACTION_DONE_TEXT[action]}`);
      await load();
    } catch (e) {
      handleError(e);
    } finally {
      setBusyId(null);
    }
  }

  const recommendedIds = new Set(batch?.entries.map((e) => e.item.id) ?? []);
  const rest = items.filter((i) => !recommendedIds.has(i.id));
  const storageCounts: StyleCount[] = STORAGE_FILTERS.map((f) => ({
    style: f.label,
    count: rest.filter((i) => i.storage_type === f.value).length,
  }));
  // 고른 칸이 비면(예: 그 음식을 다 먹음) 전체로 보여준다
  const activeStorage = storageCounts.some((c) => c.style === storageFilter && c.count > 0) ? storageFilter : null;
  const activeValue = STORAGE_FILTERS.find((f) => f.label === activeStorage)?.value;
  const shown = activeStorage === null ? rest : rest.filter((i) => i.storage_type === activeValue);

  return (
    <View style={styles.screen}>
      <View style={styles.topBar}>
        <Text style={styles.brand}>SoloSafe</Text>
        <View style={styles.topLinks}>
          <Pressable accessibilityRole="button" onPress={onSymptom} hitSlop={12}>
            <Text style={styles.info}>배 아파요</Text>
          </Pressable>
          <Pressable accessibilityRole="button" onPress={onStats} hitSlop={12}>
            <Text style={styles.info}>성적표</Text>
          </Pressable>
          <Pressable accessibilityRole="button" onPress={onInfo} hitSlop={12}>
            <Text style={styles.info}>정보</Text>
          </Pressable>
        </View>
      </View>

      <ScrollView
        contentContainerStyle={styles.content}
        refreshControl={<RefreshControl refreshing={false} onRefresh={load} />}
      >
        {message && (
          <View style={styles.toast} accessibilityLiveRegion="polite">
            <Text style={styles.toastText}>{message}</Text>
          </View>
        )}
        {error && <Text style={styles.error}>{error}</Text>}

        <Text style={styles.sectionTitle}>오늘 먼저 먹을 것</Text>
        {loading ? (
          <ActivityIndicator style={{ marginVertical: space.xl }} color={colors.primary} />
        ) : batch && batch.entries.length > 0 ? (
          batch.entries.map((entry) => (
            <View key={entry.recommendation_id} style={styles.recCard}>
              <View style={styles.cardHead}>
                <Text style={styles.rank}>{entry.rank}</Text>
                <Text style={styles.recName}>{entry.item.custom_name}</Text>
                <Text style={styles.dday}>{dDayLabel(entry.item.expiry_date)}</Text>
              </View>
              {remainingLabel(entry.item.remaining_ratio) && (
                <Text style={styles.remaining}>{remainingLabel(entry.item.remaining_ratio)}</Text>
              )}
              {entry.reasons.map((r) => (
                <Text key={r.code} style={styles.reason}>
                  · {r.text}
                </Text>
              ))}
              <ActionButtons
                itemName={entry.item.custom_name}
                currentRatio={entry.item.remaining_ratio}
                disabled={busyId === entry.item.id}
                onAction={(action, ratio) =>
                  act(entry.item, action, ratio, entry.recommendation_id)
                }
              />
            </View>
          ))
        ) : (
          <View style={styles.empty}>
            <Text style={styles.emptyText}>냉장고가 비어 있어요.</Text>
            <Text style={styles.emptySub}>아래 + 버튼으로 음식을 추가해 보세요.</Text>
          </View>
        )}

        {recipes.length > 0 && (
          <>
            <Text style={styles.sectionTitle}>임박 재료로 만들 요리</Text>
            <StyleChips styles={recipeStyles} selected={style} onSelect={loadRecipes} />
            {recipes.map((r) => (
              <RecipeCard
                key={r.recipe_id}
                recipe={r}
                busy={busyId === r.recipe_id}
                onCooked={cook}
                onEvent={recipeEvent}
              />
            ))}
          </>
        )}

        {rest.length > 0 && <Text style={styles.sectionTitle}>냉장고 나머지</Text>}
        {rest.length > 0 && storageCounts.some((c) => c.count > 0 && c.count < rest.length) && (
          <StyleChips styles={storageCounts} selected={activeStorage} onSelect={setStorageFilter} />
        )}
        {shown.map((item) => (
          <View key={item.id} style={styles.card}>
            <View style={styles.cardHead}>
              <Text style={styles.name}>{item.custom_name}</Text>
              <Text style={styles.ddaySub}>{dDayLabel(item.expiry_date)}</Text>
            </View>
            {remainingLabel(item.remaining_ratio) && (
              <Text style={styles.remaining}>{remainingLabel(item.remaining_ratio)}</Text>
            )}
            <ActionButtons
              itemName={item.custom_name}
              currentRatio={item.remaining_ratio}
              disabled={busyId === item.id}
              onAction={(action, ratio) => act(item, action, ratio)}
            />
          </View>
        ))}
        <View style={{ height: 96 }} />
      </ScrollView>

      <Pressable
        accessibilityRole="button"
        accessibilityLabel="음식 추가"
        style={({ pressed }) => [styles.fab, pressed && { opacity: 0.85 }]}
        onPress={onAdd}
      >
        <Text style={styles.fabText}>+ 음식 추가</Text>
      </Pressable>
    </View>
  );
}

// 보관위치 칩 (등록 화면의 보관 선택과 같은 값). null = 보관위치를 안 고른 음식
const STORAGE_FILTERS: { label: string; value: InventoryItem['storage_type'] }[] = [
  { label: '냉장', value: 'FRIDGE' },
  { label: '냉동', value: 'FREEZER' },
  { label: '실온', value: 'PANTRY' },
  { label: '안 고름', value: null },
];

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
  brand: { fontSize: 20, fontWeight: '800', color: colors.primary },
  info: { fontSize: 14, color: colors.sub },
  topLinks: { flexDirection: 'row', gap: space.lg },
  content: { paddingHorizontal: space.lg, gap: space.md, maxWidth: 560, width: '100%', alignSelf: 'center' },
  sectionTitle: { fontSize: 17, fontWeight: '700', color: colors.text, marginTop: space.md },
  recCard: {
    backgroundColor: colors.card,
    borderRadius: radius.md,
    padding: space.lg,
    borderWidth: 1,
    borderColor: colors.line,
  },
  card: {
    backgroundColor: colors.card,
    borderRadius: radius.md,
    padding: space.md,
    borderWidth: 1,
    borderColor: colors.line,
  },
  cardHead: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  rank: {
    width: 26,
    height: 26,
    borderRadius: 13,
    backgroundColor: colors.soft,
    color: colors.primary,
    textAlign: 'center',
    lineHeight: 26,
    fontWeight: '800',
    overflow: 'hidden',
  },
  recName: { flex: 1, fontSize: 18, fontWeight: '700', color: colors.text },
  name: { flex: 1, fontSize: 16, fontWeight: '600', color: colors.text },
  dday: { fontSize: 14, fontWeight: '700', color: colors.warn },
  ddaySub: { fontSize: 13, color: colors.sub },
  reason: { fontSize: 14, color: colors.sub, marginTop: space.xs },
  remaining: { fontSize: 13, color: colors.primary, fontWeight: '600', marginTop: space.xs },
  empty: { paddingVertical: space.xl, alignItems: 'center', gap: space.xs },
  emptyText: { fontSize: 16, color: colors.text },
  emptySub: { fontSize: 14, color: colors.sub },
  toast: { backgroundColor: colors.soft, borderRadius: radius.sm, padding: space.md },
  toastText: { color: colors.primary, fontSize: 14 },
  error: { color: colors.danger, fontSize: 14 },
  fab: {
    position: 'absolute',
    right: space.lg,
    bottom: space.xl,
    backgroundColor: colors.primary,
    borderRadius: 28,
    paddingHorizontal: space.xl,
    minHeight: 56,
    justifyContent: 'center',
    boxShadow: '0 4px 8px rgba(0, 0, 0, 0.15)',
  },
  fabText: { color: colors.primaryText, fontSize: 16, fontWeight: '700' },
});
