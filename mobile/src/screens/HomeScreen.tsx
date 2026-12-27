// 홈: 오늘 먼저 먹을 것(상위 3개 + 이유 + 원탭) → 냉장고(냉동실·냉장실·실온·자리 안 정함) → 하단 바(요리하기 · + 음식 추가).
// 냉장고 칸의 재료를 누르면 시트에서 원탭 처리. 요리 추천은 요리 화면으로 옮김(2026-10-02, DESIGN.md).
import { useCallback, useEffect, useState } from 'react';
import {
  ActivityIndicator,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
  useWindowDimensions,
} from 'react-native';

import { FridgeView } from '../components/FridgeView';
import { ItemSheet } from '../components/ItemSheet';
import { ActionType, ApiError, EatFirstBatch, FoodWarning, InventoryItem, api } from '../api';
import { IS_DEMO } from '../demo/server';
import { rescheduleReminders } from '../reminders';
import { daysLeft } from '../dates';
import { colors, font, pop, radius, space, stroke } from '../theme';

const REMAINING_LABEL: Record<string, string> = { '0.75': '3/4 남음', '0.50': '절반 남음', '0.25': '1/4 남음' };

// 냉장고 검색: 띄어쓰기·대소문자 무시, 이름과 주재료에서 찾는다.
function squash(text: string): string {
  return text.replace(/\s+/g, '').toLowerCase();
}

function matchesQuery(item: InventoryItem, query: string): boolean {
  const q = squash(query);
  if (!q) return true;
  return [item.custom_name, ...(item.main_ingredients ?? [])].some((t) => squash(t).includes(q));
}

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
  onShare: (item: InventoryItem | null) => void; // 이웃 나눔 (냉장고 음식에서 오면 그 음식)
  onUnauthorized: () => void;
}

const ACTION_DONE_TEXT: Record<ActionType, string> = {
  CONSUMED: '다 먹음으로 기록했어요',
  PARTIALLY_CONSUMED: '남은 양을 기록했어요',
  DISCARDED: '버림으로 기록했어요',
  MARKED_EXPIRED: '기한 지남으로 기록했어요',
};

export function HomeScreen({ token, onAdd, onCook, onInfo, onStats, onSymptom, onMeal, onShare, onUnauthorized }: Props) {
  const [batch, setBatch] = useState<EatFirstBatch | null>(null);
  const [items, setItems] = useState<InventoryItem[]>([]);
  // 시트로 연 재료. 오늘 먼저 먹을 것에서 열었으면 그 추천 id 도 같이 기록한다 (귀속)
  const [picked, setPicked] = useState<{ item: InventoryItem; recommendationId?: string; reasons?: string } | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [sheetWarnings, setSheetWarnings] = useState<FoodWarning[]>([]);
  const [query, setQuery] = useState('');
  const [searchOpen, setSearchOpen] = useState(false);
  const { height: windowHeight } = useWindowDimensions();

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
  const [seeding, setSeeding] = useState(false);
  const [shareBadge, setShareBadge] = useState(0); // 이웃 나눔: 안 읽은 채팅 + 남길 후기 + 새 후기
  const [message, setMessage] = useState<string | null>(null);
  // 방금 남긴 기록 (되돌리기 버튼용). 다른 기록을 하거나 되돌리면 지운다
  const [lastAction, setLastAction] = useState<{ itemId: string; actionId: string; name: string } | null>(null);
  const [undoing, setUndoing] = useState(false);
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
      api.shareBadges(token).then((b) => setShareBadge(b.total)).catch(() => undefined);
    } catch (e) {
      handleError(e);
    } finally {
      setLoading(false);
    }
  }, [token, handleError]);

  // 시연용: 빈 냉장고에 예시 재료를 한 번에 넣는다 (음식을 넣은 적 없는 계정에서만 서버가 허용)
  const fillDemo = useCallback(async () => {
    setSeeding(true);
    try {
      await api.seedDemo(token);
      await load();
    } catch (e) {
      handleError(e);
    } finally {
      setSeeding(false);
    }
  }, [token, load, handleError]);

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
    setLastAction(null);
    try {
      const done = await api.act(token, item.id, action, { remainingRatio, recommendationId });
      setMessage(`${item.custom_name}: ${ACTION_DONE_TEXT[action]}`);
      setLastAction({ itemId: item.id, actionId: done.action_id, name: item.custom_name });
      setPicked(null);
      await load();
    } catch (e) {
      handleError(e);
    } finally {
      setBusyId(null);
    }
  }

  async function undo() {
    if (!lastAction) return;
    setUndoing(true);
    try {
      await api.undoAction(token, lastAction.itemId, lastAction.actionId);
      setMessage(`${lastAction.name}: 기록을 되돌렸어요`);
      setLastAction(null);
      await load();
    } catch (e) {
      // 10분이 지났거나 그 뒤에 다른 기록이 있으면 서버가 409 로 이유를 알려준다
      setLastAction(null);
      handleError(e);
    } finally {
      setUndoing(false);
    }
  }

  // 먼저 먹을 재료는 냉장고 안 용기에 "먼저 n" 딱지로 보인다 (2026-10-03, 별도 카드 없음)
  const ranks: Record<string, number> = {};
  const entryByItem: Record<string, { recommendationId: string; reasons: string }> = {};
  for (const e of batch?.entries ?? []) {
    ranks[e.item.id] = e.rank;
    entryByItem[e.item.id] = {
      recommendationId: e.recommendation_id,
      reasons: [remainingLabel(e.item.remaining_ratio), ...e.reasons.map((r) => r.text)].filter(Boolean).join(', '),
    };
  }
  const searching = query.trim().length > 0;
  // 냉장고 문 메모지: 이틀 안에 끝나는 것 / 이미 지난 것
  const soonCount = items.filter((i) => {
    const d = daysLeft(i.expiry_date);
    return d !== null && d >= 0 && d <= 2;
  }).length;
  const overCount = items.filter((i) => {
    const d = daysLeft(i.expiry_date);
    return d !== null && d < 0;
  }).length;
  const memo =
    items.length > 0 && !searching ? (
      <View style={styles.memo} accessibilityRole="text">
        <View style={styles.pin} accessible={false} />
        {soonCount > 0 ? (
          <>
            <Text style={styles.memoBig}>{soonCount}개</Text>
            <Text style={styles.memoMain}>이틀 안에 끝나요</Text>
          </>
        ) : (
          <Text style={styles.memoMain}>이틀 안에 끝나는 건 없어요</Text>
        )}
        <Text style={styles.memoSub}>
          지난 것 <Text style={overCount > 0 ? styles.memoOver : undefined}>{overCount}개</Text> · 전체 {items.length}개
        </Text>
      </View>
    ) : undefined;
  const shown = searching ? items.filter((i) => matchesQuery(i, query)) : items;
  // 화면을 채우는 냉장고 높이 (위 막대·아래 버튼 바를 뺀 나머지)
  const fridgeMinHeight = Math.max(420, windowHeight - 96 - 92 - space.md);
  const openItem = (item: InventoryItem) => {
    const entry = entryByItem[item.id];
    setPicked(entry ? { item, recommendationId: entry.recommendationId, reasons: entry.reasons } : { item });
  };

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
        ) : (
          <FridgeView
            items={shown}
            ranks={ranks}
            onPick={openItem}
            minHeight={fridgeMinHeight}
            memo={memo}
            emptyNote={
              searching
                ? `“${query.trim()}” 이름의 음식이 냉장고에 없어요.`
                : items.length === 0
                  ? IS_DEMO
                    ? '공개 체험판이에요. 넣은 내용은 이 브라우저에만 저장돼요. 아래 버튼으로 예시 재료를 채워 보세요.'
                    : '냉장고가 비어 있어요. 아래 “+ 음식 추가”로 장 본 음식을 넣어 보세요.'
                  : undefined
            }
            emptyAction={
              !searching && items.length === 0
                ? { label: seeding ? '채우는 중…' : '예시 재료로 채워 보기', onPress: fillDemo, disabled: seeding }
                : undefined
            }
            header={
              <View style={styles.fridgeTop}>
                <View style={styles.fridgeTopRow}>
                  <Text style={styles.sectionTitle}>
                    내 냉장고 <Text style={styles.count}>{items.length}개</Text>
                  </Text>
                  {items.length > 0 && (
                    <Pressable
                      accessibilityRole="button"
                      accessibilityLabel={searchOpen ? '찾기 닫기' : '냉장고에서 찾기 열기'}
                      onPress={() => {
                        if (searchOpen) setQuery('');
                        setSearchOpen(!searchOpen);
                      }}
                      hitSlop={8}
                      style={styles.findButton}
                    >
                      <Text style={styles.findText}>{searchOpen ? '찾기 닫기' : '찾기'}</Text>
                    </Pressable>
                  )}
                </View>
                {searchOpen && (
                  <TextInput
                    style={styles.search}
                    placeholder="이름이나 주재료 (예: 두부)"
                    placeholderTextColor={colors.sub}
                    accessibilityLabel="냉장고에서 찾기"
                    value={query}
                    onChangeText={setQuery}
                    returnKeyType="search"
                    clearButtonMode="while-editing"
                    autoFocus
                    maxLength={40}
                  />
                )}
              </View>
            }
          />
        )}
        <View style={{ height: message ? 104 + 76 : 104 }} />
      </ScrollView>

      <View style={styles.bottomBar}>
        {/* 기록 결과·되돌리기는 스크롤 위치와 상관없이 보이도록 하단 바 위에 둔다 */}
        {message && (
          <View style={[styles.toast, styles.barToast]} accessibilityLiveRegion="polite">
            <Text style={[styles.toastText, { flex: 1 }]}>{message}</Text>
            {lastAction && (
              <Pressable
                accessibilityRole="button"
                accessibilityLabel={`${lastAction.name} 기록 되돌리기`}
                disabled={undoing}
                onPress={undo}
                style={({ pressed }) => [styles.undo, (pressed || undoing) && { opacity: 0.85 }]}
              >
                <Text style={styles.undoText}>{undoing ? '되돌리는 중…' : '되돌리기'}</Text>
              </Pressable>
            )}
          </View>
        )}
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
          accessibilityLabel={shareBadge > 0 ? `이웃 나눔, 확인할 것 ${shareBadge}개` : '이웃 나눔'}
          onPress={() => onShare(null)}
          style={({ pressed }) => [styles.barButton, styles.secondary, pressed && { opacity: 0.85 }]}
        >
          <Text style={styles.secondaryText}>{shareBadge > 0 ? `이웃 나눔 ${shareBadge}` : '이웃 나눔'}</Text>
        </Pressable>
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
        reasons={picked?.reasons}
        onClose={() => setPicked(null)}
        onAction={(item, action, ratio) => act(item, action, ratio, picked?.recommendationId)}
        onShare={(item) => {
          setPicked(null);
          onShare(item);
        }}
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
  brand: { fontSize: font.lg + 2, fontWeight: '800', color: colors.primary, letterSpacing: -0.4 },
  topLinks: { flexDirection: 'row', gap: space.md },
  topLink: { fontSize: font.sm, fontWeight: '600', color: colors.sub, minHeight: 44, lineHeight: 44 },
  memo: {
    backgroundColor: colors.memo,
    borderWidth: stroke.thin,
    borderColor: colors.outline,
    borderRadius: radius.sm,
    paddingHorizontal: space.md + 2,
    paddingTop: space.md,
    paddingBottom: space.sm + 2,
    transform: [{ rotate: '-2deg' }],
    marginTop: space.sm,
    ...pop,
  },
  pin: {
    position: 'absolute',
    top: -10,
    alignSelf: 'center',
    width: 16,
    height: 16,
    borderRadius: 8,
    backgroundColor: colors.pin,
    borderWidth: stroke.thin,
    borderColor: colors.outline,
  },
  memoMain: { fontSize: font.sm + 1, fontWeight: '700', color: colors.text, lineHeight: 22 },
  memoBig: { fontSize: font.xxl, lineHeight: 32, color: colors.text, fontWeight: '800', letterSpacing: -0.5, fontVariant: ['tabular-nums'] },
  memoSub: { marginTop: 2, fontSize: font.xs + 1, color: colors.memoInk, fontVariant: ['tabular-nums'] },
  memoOver: { color: colors.danger, fontWeight: '800' },
  content: { paddingHorizontal: space.lg, gap: space.md, maxWidth: 560, width: '100%', alignSelf: 'center' },
  sectionTitle: { fontSize: font.base, fontWeight: '700', color: colors.text },
  count: { fontSize: font.sm, fontWeight: '400', color: colors.sub, fontVariant: ['tabular-nums'] },
  fridgeTop: { gap: space.sm, paddingBottom: space.xs },
  fridgeTopRow: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', minHeight: 44 },
  findButton: {
    minHeight: 36,
    justifyContent: 'center',
    paddingHorizontal: space.md,
    borderRadius: radius.pill,
    borderWidth: stroke.thin,
    borderColor: colors.outline,
    backgroundColor: colors.surface,
  },
  findText: { fontSize: font.sm, fontWeight: '600', color: colors.text },
  firstHint: { fontSize: font.xs, color: colors.sub },
  search: {
    minHeight: 44,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.line,
    backgroundColor: colors.surface,
    paddingHorizontal: space.md,
    fontSize: font.base,
    color: colors.text,
  },
  toast: {
    backgroundColor: colors.soft,
    borderRadius: radius.md,
    padding: space.md,
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.md,
  },
  undo: {
    minHeight: 44,
    justifyContent: 'center',
    paddingHorizontal: space.md,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.primary,
  },
  undoText: { fontSize: font.sm, fontWeight: '600', color: colors.primary },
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
    backgroundColor: 'rgba(244,241,234,0.96)',
    borderTopWidth: stroke.thin,
    borderTopColor: colors.line,
  },
  barToast: { width: '100%', maxWidth: 560 - space.lg * 2, alignSelf: 'center', marginBottom: space.sm },
  barInner: { flexDirection: 'row', gap: space.sm, width: '100%', maxWidth: 560 - space.lg * 2, alignSelf: 'center' },
  barButton: {
    flex: 1,
    minHeight: 50,
    borderRadius: radius.pill,
    alignItems: 'center',
    justifyContent: 'center',
    borderWidth: stroke.thin,
    borderColor: colors.outline,
  },
  primary: { backgroundColor: colors.primary, flex: 1.25, ...pop },
  primaryText: { color: colors.primaryText, fontSize: font.base, fontWeight: '800' },
  secondary: { backgroundColor: colors.surface },
  secondaryText: { color: colors.text, fontSize: font.base, fontWeight: '700' },
});
