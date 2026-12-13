// 홈의 냉장고: 냉동실(위) · 냉장실(가운데, 유리 선반) · 실온 선반 · 자리 안 정함 쟁반.
// 재료 하나 = 밀폐용기 라벨 칸 + 기한 스티커. 누르면 onPick 으로 원탭 처리 시트를 연다. 기준: DESIGN.md
import { Pressable, StyleSheet, Text, View } from 'react-native';

import type { InventoryItem } from '../api';
import { daysLeft } from '../dates';
import { colors, font, radius, shadow, space } from '../theme';

type Zone = { key: string; title: string; storage: InventoryItem['storage_type']; bg: string; ink: string };

const ZONES: Zone[] = [
  { key: 'freezer', title: '냉동실', storage: 'FREEZER', bg: colors.freezer, ink: colors.freezerInk },
  { key: 'fridge', title: '냉장실', storage: 'FRIDGE', bg: colors.interior, ink: colors.text },
  { key: 'pantry', title: '실온', storage: 'PANTRY', bg: colors.pantry, ink: colors.pantryInk },
];

const COLUMNS = 3;

export function sticker(expiry: string | null): { text: string; bg: string; ink: string } | null {
  const days = daysLeft(expiry);
  if (days === null) return null;
  if (days < 0) return { text: `${-days}일 지남`, bg: colors.dangerSoft, ink: colors.danger };
  if (days === 0) return { text: '오늘까지', bg: colors.urgent, ink: colors.urgentInk };
  if (days === 1) return { text: '내일까지', bg: colors.urgent, ink: colors.urgentInk };
  if (days <= 3) return { text: `D-${days}`, bg: colors.soon, ink: colors.soonInk };
  return { text: `D-${days}`, bg: 'transparent', ink: colors.sub };
}

function Shelf({ items, onPick, zoneTitle }: { items: InventoryItem[]; onPick: (i: InventoryItem) => void; zoneTitle: string }) {
  // 3칸씩 한 선반. 마지막 선반의 빈 칸은 자리만 차지해 칸 폭을 맞춘다.
  const rows: InventoryItem[][] = [];
  for (let i = 0; i < items.length; i += COLUMNS) rows.push(items.slice(i, i + COLUMNS));
  return (
    <View>
      {rows.map((row, r) => (
        <View key={r} style={[styles.shelf, r < rows.length - 1 && styles.shelfLine]}>
          {row.map((item) => {
            const tag = sticker(item.expiry_date);
            const partial = item.remaining_ratio !== null && Number(item.remaining_ratio) < 1;
            return (
              <Pressable
                key={item.id}
                accessibilityRole="button"
                accessibilityLabel={`${zoneTitle} ${item.custom_name}${tag ? `, ${tag.text}` : ''}`}
                onPress={() => onPick(item)}
                style={({ pressed }) => [styles.jar, pressed && { opacity: 0.85 }]}
              >
                <Text style={styles.jarName} numberOfLines={2}>
                  {item.custom_name}
                </Text>
                <View style={styles.jarFoot}>
                  {tag ? (
                    <Text
                      style={[styles.tag, { backgroundColor: tag.bg, color: tag.ink }, tag.bg === 'transparent' && styles.tagPlain]}
                    >
                      {tag.text}
                    </Text>
                  ) : (
                    <Text style={styles.noDate}>기한 없음</Text>
                  )}
                  {partial && <Text style={styles.partial}>{Math.round(Number(item.remaining_ratio) * 100)}%</Text>}
                </View>
              </Pressable>
            );
          })}
          {Array.from({ length: COLUMNS - row.length }).map((_, k) => (
            <View key={`gap-${k}`} style={styles.jarGap} />
          ))}
        </View>
      ))}
    </View>
  );
}

interface Props {
  items: InventoryItem[];
  onPick: (item: InventoryItem) => void;
}

export function FridgeView({ items, onPick }: Props) {
  const unplaced = items.filter((i) => i.storage_type === null);
  return (
    <View style={styles.wrap}>
      <View style={styles.cabinet}>
        {ZONES.map((zone, z) => {
          const inZone = items.filter((i) => i.storage_type === zone.storage);
          return (
            <View
              key={zone.key}
              style={[styles.zone, { backgroundColor: zone.bg }, z < ZONES.length - 1 && styles.zoneDivider]}
            >
              <View style={styles.zoneHead}>
                <Text style={[styles.zoneTitle, { color: zone.ink }]}>{zone.title}</Text>
                <Text style={styles.zoneCount}>{inZone.length}개</Text>
              </View>
              {inZone.length > 0 ? (
                <Shelf items={inZone} onPick={onPick} zoneTitle={zone.title} />
              ) : (
                <Text style={styles.zoneEmpty}>비어 있어요</Text>
              )}
            </View>
          );
        })}
      </View>
      {unplaced.length > 0 && (
        <View style={styles.tray}>
          <View style={styles.zoneHead}>
            <Text style={styles.zoneTitle}>자리 안 정함</Text>
            <Text style={styles.zoneCount}>{unplaced.length}개</Text>
          </View>
          <Shelf items={unplaced} onPick={onPick} zoneTitle="자리 안 정함" />
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { gap: space.md },
  cabinet: {
    backgroundColor: colors.surface,
    borderRadius: radius.lg,
    borderWidth: 1,
    borderColor: colors.line,
    padding: space.xs,
    gap: 0,
    ...shadow,
  },
  zone: { borderRadius: radius.lg - space.xs, padding: space.md, gap: space.sm },
  zoneDivider: { marginBottom: space.xs },
  zoneHead: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'baseline' },
  zoneTitle: { fontSize: font.base, fontWeight: '700', color: colors.text },
  zoneCount: { fontSize: font.xs, color: colors.sub, fontVariant: ['tabular-nums'] },
  zoneEmpty: { fontSize: font.sm, color: colors.sub, paddingVertical: space.xs },
  shelf: { flexDirection: 'row', gap: space.sm, paddingBottom: space.sm },
  shelfLine: { borderBottomWidth: 1, borderBottomColor: colors.line, marginBottom: space.sm },
  jar: {
    flex: 1,
    minHeight: 72,
    backgroundColor: colors.surface,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.line,
    padding: space.sm,
    justifyContent: 'space-between',
    gap: space.xs,
  },
  jarGap: { flex: 1 },
  jarName: { fontSize: font.sm, fontWeight: '600', color: colors.text },
  jarFoot: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: space.xs },
  tag: {
    fontSize: font.xs,
    fontWeight: '600',
    borderRadius: radius.sm,
    paddingHorizontal: space.xs + 2,
    paddingVertical: 2,
    overflow: 'hidden',
    fontVariant: ['tabular-nums'],
  },
  tagPlain: { paddingHorizontal: 0 },
  noDate: { fontSize: font.xs, color: colors.sub },
  partial: { fontSize: font.xs, color: colors.sub, fontVariant: ['tabular-nums'] },
  tray: {
    borderRadius: radius.lg,
    borderWidth: 1,
    borderColor: colors.line,
    borderStyle: 'dashed',
    // 냉장고 칸 안쪽 시작선(몸체 테두리 1 + 여백 4 + 칸 여백 12)과 맞춘다
    paddingVertical: space.md,
    paddingHorizontal: space.md + space.xs + 1,
    gap: space.sm,
  },
});
