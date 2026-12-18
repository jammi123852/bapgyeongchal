// 홈: 오늘 먼저 먹을 것(상위 3개 + 이유 + 원탭) → 냉장고(냉동실·냉장실·실온·자리 안 정함) → 하단 바(요리하기 · + 음식 추가).
// 냉장고 칸의 재료를 누르면 시트에서 원탭 처리. 요리 추천은 요리 화면으로 옮김(2026-10-02, DESIGN.md).
import { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native';

import { ActionButtons } from '../components/ActionButtons';
import { FridgeView } from '../components/FridgeView';
import { DayTag, ItemSheet } from '../components/ItemSheet';
import { ActionType, ApiError, EatFirstBatch, FoodWarning, InventoryItem, api } from '../api';
import { daysLeft } from '../dates';
import { rescheduleReminders } from '../reminders';
import { colors, font, radius, shadow, space } from '../theme';

const REMAINING_LABEL: Record<string, string> = { '0.75': '3/4 남음', '0.50': '절반 남음', '0.25': '1/4 남음' };

function remainingLabel(ratio: string | null): string | null {
  if (ratio === null || Number(ratio) >= 1) return null;
  return REMAINING_LABEL[ratio] ?? `${Math.round(Number(ratio) * 100)}% 남음`;
}

interface Props {
  token: string;
  onAdd: () => void;
  onCook: () => void;
  onInfo: () => void;
  onStats: () => void;
  onSymptom: () => void;
  onMeal: () => void;
  onUnauthorized: () => void;
}

const ACTION_DONE_TEXT: Record<ActionType, string> = {
  CONSUMED: '다 먹음으로 기록했어요',
  PARTIALLY_CONSUMED: '남은 양을 기록했어요',
  DISCARDED: '버림으로 기록했어요',
  MARKED_EXPIRED: '기한 지남으로 기록했어요',
};

export function HomeScreen({ token, onAdd, onCook, onInfo, onStats, onSymptom, onMeal, onUnauthorized }: Props) {
  const [batch, setBatch] = useState<EatFirstBatch | null>(null);
  const [items, setItems] = useState<InventoryItem[]>([]);
  // 시트로 연 재료. 오늘 먼저 먹을 것에서 열었으면 그 추천 id 도 같이 기록한다 (귀속)
  const [picked, setPicked] = useState<{ item: InventoryItem; recommendationId?: string } | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [sheetWarnings, setSheetWarnings] = useState<FoodWarning[]>([]);

  // 시트를 열면 먹기 전 경고를 확인한다 (실패해도 시트는 그대로)
  useEffect(() => {
    setSheetWarnings([]);
    if (!picked) return;
    let alive = true;
    api
      .foodWarnings(token, picked.item.custom_name, picked.item.main_ingredients ?? [])
      .then((w) => alive && setSheetWarnings(w))
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [picked, token]);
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

  const load = useCallback(async () => {
    setError(null);
    try {
      const [nextBatch, nextItems] = await Promise.all([api.eatFirst(token), api.listItems(token)]);
      setBatch(nextBatch);
      setItems(nextItems);
      rescheduleReminders(token).catch(() => undefined); // 켜져 있을 때만, 실패해도 홈은 그대로
    } catch (e) {
      handleError(e);
    } finally {
      setLoading(false);
    }
  }, [token, handleError]);

  useEffect(() => {
    load();
  }, [load]);

  // 추천이 화면에 그려진 뒤에만 노출로 기록한다 (계산만 되고 안 보인 추천은 노출 아님).
  useEffect(() => {
    if (batch && batch.entries.length > 0) {
      api.markShown(token, batch.batch_id).catch(() => undefined);
    }
  }, [batch, token]);

  async function act(item: InventoryItem, action: ActionType, remainingRatio?: string, recommendationId?: string) {
    setBusyId(item.id);
    setMessage(null);
    try {
      await api.act(token, item.id, action, { remainingRatio, recommendationId });
      setMessage(`${item.custom_name}: ${ACTION_DONE_TEXT[action]}`);
      setPicked(null);
      await load();
    } catch (e) {
      handleError(e);
    } finally {
      setBusyId(null);
    }
  }

  const recommendedIds = new Set(batch?.entries.map((e) => e.item.id) ?? []);
  const rest = items.filter((i) => !recommendedIds.has(i.id));

  return (
    <View style={styles.screen}>
      <View style={styles.topBar}>
        <Text style={styles.brand}>밥경찰</Text>
        <View style={styles.topLinks}>
          <Pressable accessibilityRole="button" onPress={onMeal} hitSlop={12}>
            <Text style={styles.topLink}>먹은 것</Text>
          </Pressable>
          <Pressable accessibilityRole="button" onPress={onSymptom} hitSlop={12}>
            <Text style={styles.topLink}>배 아파요</Text>
          </Pressable>
          <Pressable accessibilityRole="button" onPress={onStats} hitSlop={12}>
            <Text style={styles.topLink}>성적표</Text>
          </Pressable>
          <Pressable accessibilityRole="button" onPress={onInfo} hitSlop={12}>
            <Text style={styles.topLink}>정보</Text>
          </Pressable>
        </View>
      </View>

      <ScrollView
        contentContainerStyle={styles.content}
        refreshControl={
          <RefreshControl
            refreshing={refreshing}
            onRefresh={() => {
              setRefreshing(true);
              load().finally(() => setRefreshing(false));
            }}
          />
        }
      >
        {message && (
          <View style={styles.toast} accessibilityLiveRegion="polite">
            <Text style={styles.toastText}>{message}</Text>
          </View>
        )}
        {error && (
          <View style={styles.errorBox}>
            <Text style={styles.error} accessibilityLiveRegion="assertive" accessibilityRole="alert">
              {error}
            </Text>
            <Pressable accessibilityRole="button" onPress={load} style={styles.retry}>
              <Text style={styles.retryText}>다시 불러오기</Text>
            </Pressable>
          </View>
        )}

        {loading ? (
          <ActivityIndicator style={{ marginVertical: space.xl }} color={colors.primary} accessibilityLabel="냉장고 불러오는 중" />
        ) : items.length === 0 ? (
          <View style={styles.empty}>
            <Text style={styles.emptyTitle}>냉장고가 비어 있어요</Text>
            <Text style={styles.emptySub}>
              장 본 음식을 아래 "+ 음식 추가"로 넣으면 먼저 먹을 것과 만들 요리를 알려드려요.
            </Text>
          </View>
        ) : (
          <>
            {batch && batch.entries.length > 0 && (
              <View style={styles.today}>
                <Text style={styles.sectionTitle}>오늘 먼저 먹을 것</Text>
                {batch.entries.map((entry, i) => {
                  const expired = (daysLeft(entry.item.expiry_date) ?? 0) < 0;
                  const head = (
                    <View style={styles.todayHead}>
                      <Text style={styles.rank}>{entry.rank}</Text>
                      <Text style={styles.todayName} numberOfLines={1}>
                        {entry.item.custom_name}
                      </Text>
                      <DayTag expiry={entry.item.expiry_date} />
                    </View>
                  );
                  const reasons = [remainingLabel(entry.item.remaining_ratio), ...entry.reasons.map((r) => r.text)]
                    .filter(Boolean)
                    .join(', ');
                  if (i > 0) {
                    // 2·3등은 한 줄 요약, 누르면 시트에서 처리 (냉장고가 첫 화면에 보이도록)
                    return (
                      <Pressable
                        key={entry.recommendation_id}
                        accessibilityRole="button"
                        accessibilityLabel={`${entry.rank}번 ${entry.item.custom_name} 처리하기`}
                        onPress={() => setPicked({ item: entry.item, recommendationId: entry.recommendation_id })}
                        style={({ pressed }) => [styles.todayRow, styles.todayDivider, pressed && { opacity: 0.85 }]}
                      >
                        {head}
                        <Text style={styles.reason} numberOfLines={1}>
                          {reasons}
                        </Text>
                      </Pressable>
                    );
                  }
                  return (
                    <View key={entry.recommendation_id} style={styles.todayRow}>
                      {head}
                      <Text style={styles.reason}>{reasons}</Text>
                      <ActionButtons
                        itemName={entry.item.custom_name}
                        currentRatio={entry.item.remaining_ratio}
                        disabled={busyId === entry.item.id}
                        expired={expired}
                        onAction={(action, ratio) => act(entry.item, action, ratio, entry.recommendation_id)}
                      />
                    </View>
                  );
                })}
              </View>
            )}

            <Text style={styles.sectionTitle}>내 냉장고</Text>
            {rest.length > 0 ? (
              <FridgeView items={rest} onPick={(item) => setPicked({ item })} />
            ) : (
              <Text style={styles.emptySub}>나머지는 위 "오늘 먼저 먹을 것"에 있어요.</Text>
            )}
          </>
        )}
        <View style={{ height: 104 }} />
      </ScrollView>

      <View style={styles.bottomBar}>
        <View style={styles.barInner}>
        {items.length > 0 && (
          <Pressable
            accessibilityRole="button"
            onPress={onCook}
            style={({ pressed }) => [styles.barButton, styles.secondary, pressed && { opacity: 0.85 }]}
          >
            <Text style={styles.secondaryText}>요리하기</Text>
          </Pressable>
        )}
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="음식 추가"
          onPress={onAdd}
          style={({ pressed }) => [styles.barButton, styles.primary, pressed && { opacity: 0.85 }]}
        >
          <Text style={styles.primaryText}>+ 음식 추가</Text>
        </Pressable>
        </View>
      </View>

      <ItemSheet
        item={picked?.item ?? null}
        busy={picked !== null && busyId === picked.item.id}
        warnings={sheetWarnings}
        onClose={() => setPicked(null)}
        onAction={(item, action, ratio) => act(item, action, ratio, picked?.recommendationId)}
      />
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
  brand: { fontSize: font.lg, fontWeight: '700', color: colors.primary },
  topLinks: { flexDirection: 'row', gap: space.md },
  topLink: { fontSize: font.sm, fontWeight: '600', color: colors.text, minHeight: 44, lineHeight: 44 },
  content: { paddingHorizontal: space.lg, gap: space.md, maxWidth: 560, width: '100%', alignSelf: 'center' },
  sectionTitle: { fontSize: font.base, fontWeight: '700', color: colors.text },
  toast: { backgroundColor: colors.soft, borderRadius: radius.md, padding: space.md },
  toastText: { fontSize: font.sm, color: colors.primary },
  error: { fontSize: font.sm, color: colors.danger, flex: 1 },
  errorBox: { flexDirection: 'row', alignItems: 'center', gap: space.md },
  retry: { minHeight: 44, justifyContent: 'center', paddingHorizontal: space.md, borderRadius: radius.md, borderWidth: 1, borderColor: colors.line, backgroundColor: colors.surface },
  retryText: { fontSize: font.sm, fontWeight: '600', color: colors.text },
  today: {
    backgroundColor: colors.surface,
    borderRadius: radius.lg,
    borderWidth: 1,
    borderColor: colors.line,
    padding: space.lg,
    gap: space.md,
  },
  todayRow: { gap: space.xs, minHeight: 44 },
  todayDivider: { borderTopWidth: 1, borderTopColor: colors.line, paddingTop: space.md },
  todayHead: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  rank: {
    width: 24,
    height: 24,
    borderRadius: 12,
    backgroundColor: colors.soft,
    color: colors.primary,
    fontSize: font.xs,
    fontWeight: '700',
    textAlign: 'center',
    lineHeight: 24,
    overflow: 'hidden',
  },
  todayName: { flex: 1, fontSize: font.base, fontWeight: '700', color: colors.text },
  dday: { fontSize: font.sm, fontWeight: '600', color: colors.sub, fontVariant: ['tabular-nums'] },
  reason: { fontSize: font.sm, color: colors.sub, paddingLeft: 24 + space.sm },
  empty: {
    backgroundColor: colors.surface,
    borderRadius: radius.lg,
    borderWidth: 1,
    borderColor: colors.line,
    padding: space.xl,
    gap: space.sm,
    alignItems: 'flex-start',
  },
  emptyTitle: { fontSize: font.lg, fontWeight: '700', color: colors.text },
  emptySub: { fontSize: font.sm, color: colors.sub, lineHeight: 21 },
  emptyButton: {
    marginTop: space.sm,
    backgroundColor: colors.primary,
    borderRadius: radius.md,
    paddingHorizontal: space.lg,
    minHeight: 44,
    justifyContent: 'center',
  },
  bottomBar: {
    position: 'absolute',
    left: 0,
    right: 0,
    bottom: 0,
    paddingHorizontal: space.lg,
    paddingTop: space.md,
    paddingBottom: space.xl,
    backgroundColor: colors.bg,
    borderTopWidth: 1,
    borderTopColor: colors.line,
  },
  barInner: { flexDirection: 'row', gap: space.sm, width: '100%', maxWidth: 560 - space.lg * 2, alignSelf: 'center' },
  barButton: {
    flex: 1,
    minHeight: 48,
    borderRadius: radius.md,
    alignItems: 'center',
    justifyContent: 'center',
  },
  primary: { backgroundColor: colors.primary, ...shadow },
  primaryText: { color: colors.primaryText, fontSize: font.base, fontWeight: '700' },
  secondary: { backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.primary },
  secondaryText: { color: colors.primary, fontSize: font.base, fontWeight: '700' },
});
