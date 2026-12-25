// 홈 첫 화면 = 문을 연 냉장고 한 대 (2026-10-03 사용자 요청: "들어오자마자 냉장고처럼, 안에 내가 넣은 재료가 있게").
// 냉장고 몸체: 위 냉동실(서리 낀 칸) + 아래 냉장실(유리 선반 여러 단, 비어 있어도 선반은 보인다).
// 몸체 밖: 실온 선반(나무) · 자리 안 정함 쟁반. 재료 하나 = 뚜껑 달린 밀폐용기 + 기한 스티커.
// 먼저 먹을 재료는 용기 위에 "먼저 1" 딱지 (Eat-First 추천, 누르면 추천 id 와 함께 시트를 연다). 기준: DESIGN.md
import type { ReactNode } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import type { InventoryItem } from '../api';
import { daysLeft } from '../dates';
import { colors, font, radius, shadow, space } from '../theme';

const COLUMNS = 3;
const MIN_FRIDGE_SHELVES = 3; // 비어 있어도 냉장실 선반 3단은 그린다 (냉장고로 보이게)
const MIN_FREEZER_SHELVES = 1;

export function sticker(expiry: string | null): { text: string; bg: string; ink: string } | null {
  const days = daysLeft(expiry);
  if (days === null) return null;
  if (days < 0) return { text: `${-days}일 지남`, bg: colors.dangerSoft, ink: colors.danger };
  if (days === 0) return { text: '오늘까지', bg: colors.urgent, ink: colors.urgentInk };
  if (days === 1) return { text: '내일까지', bg: colors.urgent, ink: colors.urgentInk };
  if (days <= 3) return { text: `D-${days}`, bg: colors.soon, ink: colors.soonInk };
  return { text: `D-${days}`, bg: 'transparent', ink: colors.sub };
}

// 용기 뚜껑 색: 칸마다 다른 밀폐용기처럼 보이되 의미 색(urgent·danger)은 쓰지 않는다
const LID: Record<string, string> = {
  FREEZER: '#B9CFDD',
  FRIDGE: '#C9D6CE',
  PANTRY: '#D9C7AE',
  NONE: '#D3DAD5',
};

interface JarProps {
  item: InventoryItem;
  zoneTitle: string;
  rank?: number;
  onPick: (item: InventoryItem) => void;
}

function Jar({ item, zoneTitle, rank, onPick }: JarProps) {
  const tag = sticker(item.expiry_date);
  const partial = item.remaining_ratio !== null && Number(item.remaining_ratio) < 1;
  const lid = LID[item.storage_type ?? 'NONE'];
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`${zoneTitle} ${item.custom_name}${tag ? `, ${tag.text}` : ''}${rank ? `, 먼저 먹을 것 ${rank}번` : ''}`}
      onPress={() => onPick(item)}
      style={({ pressed }) => [styles.jar, rank !== undefined && styles.jarFirst, pressed && { opacity: 0.85 }]}
    >
      <View style={[styles.lid, { backgroundColor: lid }]} />
      {rank !== undefined && (
        <Text style={styles.firstBadge} accessible={false}>
          먼저 {rank}
        </Text>
      )}
      <View style={styles.jarBody}>
        <Text style={styles.jarName} numberOfLines={2}>
          {item.custom_name}
        </Text>
        <View style={styles.jarFoot}>
          {tag ? (
            <Text style={[styles.tag, { backgroundColor: tag.bg, color: tag.ink }, tag.bg === 'transparent' && styles.tagPlain]}>
              {tag.text}
            </Text>
          ) : (
            <Text style={styles.noDate}>기한 없음</Text>
          )}
          {partial && <Text style={styles.partial}>{Math.round(Number(item.remaining_ratio) * 100)}%</Text>}
        </View>
      </View>
    </Pressable>
  );
}

// 3칸씩 한 선반. 선반 수가 모자라면 빈 선반을 더 그려 칸 높이를 채운다.
function Shelves({
  items,
  zoneTitle,
  minShelves,
  glass,
  ranks,
  onPick,
}: {
  items: InventoryItem[];
  zoneTitle: string;
  minShelves: number;
  glass: boolean;
  ranks: Record<string, number>;
  onPick: (item: InventoryItem) => void;
}) {
  const rows: InventoryItem[][] = [];
  for (let i = 0; i < items.length; i += COLUMNS) rows.push(items.slice(i, i + COLUMNS));
  while (rows.length < minShelves) rows.push([]);
  return (
    <View style={styles.shelves}>
      {rows.map((row, r) => (
        <View key={r} style={styles.shelfWrap}>
          <View style={styles.shelfRow}>
            {row.map((item) => (
              <Jar key={item.id} item={item} zoneTitle={zoneTitle} rank={ranks[item.id]} onPick={onPick} />
            ))}
            {Array.from({ length: COLUMNS - row.length }).map((_, k) => (
              <View key={`gap-${k}`} style={styles.jarGap} />
            ))}
          </View>
          {/* 선반 판: 유리(냉장실)는 밝은 윗줄 + 선, 냉동실은 서리색 선 */}
          <View style={glass ? styles.glassShelf : styles.frostShelf} />
        </View>
      ))}
    </View>
  );
}

interface Props {
  items: InventoryItem[];
  onPick: (item: InventoryItem) => void;
  ranks?: Record<string, number>; // item id → 먼저 먹을 순위
  header?: ReactNode; // 냉장고 윗면(이름·찾기)
  minHeight?: number; // 화면을 채울 냉장고 몸체 최소 높이
  emptyNote?: string; // 몸체 안이 비었을 때 문구
  emptyAction?: { label: string; onPress: () => void; disabled?: boolean }; // 빈 냉장고 안 보조 버튼 (예시로 채우기)
}

export function FridgeView({ items, onPick, ranks = {}, header, minHeight, emptyNote, emptyAction }: Props) {
  const freezer = items.filter((i) => i.storage_type === 'FREEZER');
  const fridge = items.filter((i) => i.storage_type === 'FRIDGE');
  const pantry = items.filter((i) => i.storage_type === 'PANTRY');
  const unplaced = items.filter((i) => i.storage_type === null);
  const inside = freezer.length + fridge.length;

  return (
    <View style={styles.wrap}>
      <View style={[styles.cabinet, minHeight ? { minHeight } : null]}>
        {header && <View style={styles.cabinetTop}>{header}</View>}
        <View style={[styles.freezer, styles.compartment]}>
          <View style={styles.zoneHead}>
            <Text style={[styles.zoneTitle, { color: colors.freezerInk }]}>냉동실</Text>
            <Text style={styles.zoneCount}>{freezer.length}개</Text>
          </View>
          <Shelves items={freezer} zoneTitle="냉동실" minShelves={MIN_FREEZER_SHELVES} glass={false} ranks={ranks} onPick={onPick} />
        </View>
        <View style={[styles.fridge, styles.compartment]}>
          {/* 냉장실 천장 조명 */}
          <View style={styles.light} />
          <View style={styles.zoneHead}>
            <Text style={styles.zoneTitle}>냉장실</Text>
            <Text style={styles.zoneCount}>{fridge.length}개</Text>
          </View>
          <Shelves items={fridge} zoneTitle="냉장실" minShelves={MIN_FRIDGE_SHELVES} glass ranks={ranks} onPick={onPick} />
          {inside === 0 && emptyNote ? <Text style={styles.emptyNote}>{emptyNote}</Text> : null}
          {inside === 0 && emptyAction ? (
            <Pressable
              accessibilityRole="button"
              accessibilityState={{ disabled: !!emptyAction.disabled }}
              disabled={emptyAction.disabled}
              onPress={emptyAction.onPress}
              style={[styles.emptyAction, emptyAction.disabled && styles.emptyActionBusy]}
            >
              <Text style={styles.emptyActionText}>{emptyAction.label}</Text>
            </Pressable>
          ) : null}
        </View>
      </View>
      {/* 냉장고 다리 */}
      <View style={styles.feet} accessible={false}>
        <View style={styles.foot} />
        <View style={styles.foot} />
      </View>

      {pantry.length > 0 && (
        <View style={styles.pantry}>
          <View style={styles.zoneHead}>
            <Text style={[styles.zoneTitle, { color: colors.pantryInk }]}>실온 선반</Text>
            <Text style={styles.zoneCount}>{pantry.length}개</Text>
          </View>
          <Shelves items={pantry} zoneTitle="실온" minShelves={1} glass={false} ranks={ranks} onPick={onPick} />
        </View>
      )}
      {unplaced.length > 0 && (
        <View style={styles.tray}>
          <View style={styles.zoneHead}>
            <Text style={styles.zoneTitle}>자리 안 정함</Text>
            <Text style={styles.zoneCount}>{unplaced.length}개</Text>
          </View>
          <Shelves items={unplaced} zoneTitle="자리 안 정함" minShelves={1} glass={false} ranks={ranks} onPick={onPick} />
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { gap: space.md },
  feet: { flexDirection: 'row', justifyContent: 'space-between', paddingHorizontal: space.xl, marginTop: -space.md },
  foot: { width: 28, height: 8, borderBottomLeftRadius: 4, borderBottomRightRadius: 4, backgroundColor: '#B8C2BC' },
  // 냉장고 몸체: 흰 외장 + 두꺼운 테두리 안쪽에 칸 두 개
  cabinet: {
    backgroundColor: colors.surface,
    borderRadius: radius.lg + 6,
    borderWidth: 2,
    borderColor: '#C5CEC8', // 냉장고 외장 테두리 (칸보다 진하게)
    padding: space.sm,
    gap: space.sm,
    ...shadow,
  },
  cabinetTop: { paddingHorizontal: space.sm, paddingTop: space.xs },
  compartment: { borderRadius: radius.lg - space.sm + 6, padding: space.md, gap: space.sm, overflow: 'hidden' },
  freezer: { backgroundColor: colors.freezer, borderWidth: 1, borderColor: '#CFDFEA' },
  fridge: { flex: 1, backgroundColor: colors.interior, borderWidth: 1, borderColor: '#E1E8E3' },
  light: {
    position: 'absolute',
    top: 0,
    left: '30%',
    right: '30%',
    height: 4,
    borderBottomLeftRadius: 4,
    borderBottomRightRadius: 4,
    backgroundColor: '#FFFFFF',
  },
  zoneHead: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'baseline' },
  zoneTitle: { fontSize: font.base, fontWeight: '700', color: colors.text },
  zoneCount: { fontSize: font.xs, color: colors.sub, fontVariant: ['tabular-nums'] },
  shelves: { gap: space.sm },
  shelfWrap: { gap: 0 },
  shelfRow: { flexDirection: 'row', gap: space.sm, minHeight: 84, alignItems: 'flex-end', paddingBottom: space.xs },
  glassShelf: {
    height: 6,
    borderRadius: 3,
    backgroundColor: '#E6EEEA',
    borderTopWidth: 2,
    borderTopColor: '#FFFFFF',
    borderBottomWidth: 1,
    borderBottomColor: colors.line,
  },
  frostShelf: { height: 4, borderRadius: 2, backgroundColor: '#CADCE8' },
  jar: {
    flex: 1,
    minHeight: 76,
    backgroundColor: colors.surface,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.line,
    overflow: 'hidden',
  },
  jarFirst: { borderColor: colors.urgentInk, borderWidth: 1.5 },
  lid: { height: 8 },
  jarBody: { flex: 1, padding: space.sm, paddingTop: space.xs + 2, justifyContent: 'space-between', gap: space.xs },
  jarGap: { flex: 1 },
  jarName: { fontSize: font.sm, fontWeight: '600', color: colors.text },
  jarFoot: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: space.xs },
  firstBadge: {
    position: 'absolute',
    top: 0,
    right: 0,
    zIndex: 1,
    backgroundColor: colors.urgent,
    color: colors.urgentInk,
    fontSize: font.xs,
    fontWeight: '700',
    paddingHorizontal: space.xs + 2,
    paddingVertical: 1,
    borderBottomLeftRadius: radius.sm,
    overflow: 'hidden',
  },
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
  emptyNote: { fontSize: font.sm, color: colors.sub, textAlign: 'center', paddingVertical: space.sm },
  emptyAction: {
    alignSelf: 'center',
    minHeight: 44,
    justifyContent: 'center',
    paddingHorizontal: space.lg,
    borderRadius: radius.md,
    backgroundColor: colors.soft,
  },
  emptyActionBusy: { opacity: 0.5 },
  emptyActionText: { fontSize: font.sm, fontWeight: '600', color: colors.primary },
  pantry: {
    backgroundColor: colors.pantry,
    borderRadius: radius.lg,
    padding: space.md,
    gap: space.sm,
    borderBottomWidth: 6,
    borderBottomColor: '#DCCBB2', // 나무 선반 판
  },
  tray: {
    borderRadius: radius.lg,
    borderWidth: 1,
    borderColor: colors.line,
    borderStyle: 'dashed',
    padding: space.md,
    gap: space.sm,
  },
});
