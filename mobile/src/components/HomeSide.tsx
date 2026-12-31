// PC 넓은 화면 홈 오른쪽 칸 (FINAL-1): 모바일에서 버튼을 눌러야 펼치던 기존 조각(보관 점검·회수 확인)과
// 남은 음식·이번 달 기록을 냉장고 옆에 같이 둔다. 새 지표를 만들지 않고 기존 API 값만 보여 준다.
import { useEffect, useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { Leftover, MonthSummary, api } from '../api';
import { colors, font, ink, radius, space } from '../theme';
import { RecallPanel } from './RecallPanel';
import { StorageCheckPanel } from './StoragePanels';

interface Props {
  token: string;
  onPickItem: (id: string) => void;
  onMeal: () => void;
  onStats: () => void;
  reloadKey?: number;
}

export function HomeSide({ token, onPickItem, onMeal, onStats, reloadKey }: Props) {
  const [leftovers, setLeftovers] = useState<Leftover[] | null>(null);
  const [month, setMonth] = useState<MonthSummary | null>(null);
  useEffect(() => {
    api.leftovers(token).then(setLeftovers).catch(() => setLeftovers([]));
    api.monthStats(token).then((m) => setMonth(m.current)).catch(() => setMonth(null));
  }, [token, reloadKey]);
  return (
    <View style={styles.wrap}>
      {/* 기존 조각 그대로 (자체 제목·안내 포함) */}
      <StorageCheckPanel key={`s${reloadKey ?? 0}`} token={token} onPick={onPickItem} />
      <RecallPanel token={token} />
      <View style={styles.card}>
        <View style={styles.headRow}>
          <Text style={styles.title}>남은 음식</Text>
          <Pressable accessibilityRole="button" accessibilityLabel="먹은 것 보기, 남은 음식 기록 화면" onPress={onMeal} hitSlop={8}>
            <Text style={styles.link}>먹은 것 보기</Text>
          </Pressable>
        </View>
        {leftovers === null ? (
          <Text style={styles.meta}>불러오는 중…</Text>
        ) : leftovers.length === 0 ? (
          <Text style={styles.meta}>보관 중인 남은 음식이 없어요.</Text>
        ) : (
          leftovers.slice(0, 6).map((l) => (
            <View key={l.id} style={styles.row}>
              <Text style={styles.name} numberOfLines={1}>{l.name}</Text>
              <Text style={styles.meta}>{[l.storage_label, l.status_label].filter(Boolean).join(' · ')}</Text>
            </View>
          ))
        )}
      </View>
      {month && (
        <Pressable accessibilityRole="button" onPress={onStats} style={styles.card}>
          <View style={styles.headRow}>
            <Text style={styles.title}>이번 달 기록</Text>
            <Text style={styles.link}>성적표</Text>
          </View>
          <Text style={styles.meta}>
            다 먹음 {month.eaten} · 일부 {month.partial} · 버림 {month.discarded} · 기한 지남 {month.expired}
          </Text>
        </Pressable>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { gap: space.md },
  card: { backgroundColor: colors.card, borderRadius: radius.md, padding: space.md, gap: space.sm, ...ink },
  headRow: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  title: { fontSize: font.base, fontWeight: '700', color: colors.text },
  link: { fontSize: font.sm, fontWeight: '600', color: colors.primary },
  row: { flexDirection: 'row', justifyContent: 'space-between', gap: space.sm, minHeight: 28, alignItems: 'center' },
  name: { flex: 1, fontSize: font.sm, fontWeight: '600', color: colors.text },
  meta: { fontSize: font.sm, color: colors.sub, fontVariant: ['tabular-nums'] },
});
