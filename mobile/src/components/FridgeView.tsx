// 홈 첫 화면 = 문을 연 냉장고 한 대 (2026-10-03 사용자 요청: "들어오자마자 냉장고처럼, 안에 내가 넣은 재료가 있게").
// 냉장고 몸체: 위 냉동실(서리 낀 칸) + 아래 냉장실(유리 선반 여러 단, 비어 있어도 선반은 보인다).
// 몸체 밖: 실온 선반(나무) · 자리 안 정함 쟁반. 재료 하나 = 뚜껑 달린 밀폐용기 + 기한 스티커.
// 먼저 먹을 재료는 용기 위에 "먼저 1" 딱지 (Eat-First 추천, 누르면 추천 id 와 함께 시트를 연다). 기준: DESIGN.md
import type { ReactNode } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import type { InventoryItem } from '../api';
import { daysLeft } from '../dates';
import { colors, font, pop, radius, space, stroke } from '../theme';

const COLUMNS = 3;
const MIN_FRIDGE_SHELVES = 3; // 비어 있어도 냉장실 선반 3단은 그린다 (냉장고로 보이게)
const MIN_FREEZER_SHELVES = 1;

export function sticker(expiry: string | null): { text: string; bg: string; ink: string; lid: string } | null {
  const days = daysLeft(expiry);
  if (days === null) return null;
  if (days < 0) return { text: `${-days}일 지남`, bg: colors.dangerSoft, ink: colors.danger, lid: colors.lidOver };
  if (days === 0) return { text: '오늘까지', bg: colors.urgent, ink: colors.urgentInk, lid: colors.urgent };
  if (days === 1) return { text: '내일까지', bg: colors.urgent, ink: colors.urgentInk, lid: colors.urgent };
  if (days <= 3) return { text: `D-${days}`, bg: colors.soon, ink: colors.soonInk, lid: colors.lidSoon };
  return { text: `D-${days}`, bg: 'transparent', ink: colors.sub, lid: colors.lidCalm };
}
interface JarProps {
  item: InventoryItem;
  zoneTitle: string;
  rank?: number;
  onPick: (item: InventoryItem) => void;
}

function Jar({ item, zoneTitle, rank, onPick }: JarProps) {
  const tag = sticker(item.expiry_date);
  const ratio = item.remaining_ratio === null ? 1 : Number(item.remaining_ratio);
  const partial = ratio < 1;
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`${zoneTitle} ${item.custom_name}${tag ? `, ${tag.text}` : ''}${rank ? `, 먼저 먹을 것 ${rank}번` : ''}`}
      onPress={() => onPick(item)}
      style={({ pressed }) => [styles.jar, rank !== undefined && styles.jarFirst, pressed && styles.jarPressed]}
    >
      {/* 남은 양만큼 용기 아래가 차 있다 */}
      {partial && <View style={[styles.fill, { height: `${Math.max(8, Math.round(ratio * 100))}%` }]} />}
      {/* 뚜껑 색 = 기한 (지남·오늘내일·이삼일·여유·모름) */}
      <View style={[styles.lid, { backgroundColor: tag?.lid ?? colors.lidNone }]} />
      <View style={styles.jarBody}>
        {rank !== undefined && (
          <Text style={styles.firstBadge} accessible={false}>
            먼저 {rank}
          </Text>
        )}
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
          {partial && <Text style={styles.partial}>{Math.round(ratio * 100)}% 남음</Text>}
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
  wood = false,
  bare = false,
  ranks,
  onPick,
}: {
  items: InventoryItem[];
  zoneTitle: string;
  minShelves: number;
  glass: boolean;
  wood?: boolean; // 실온: 나무 선반 판
  bare?: boolean; // 쟁반: 선반 판 없음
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
          {/* 선반 판: 냉장실 유리 · 냉동실 서리 · 실온 나무 · 쟁반은 없음 */}
          {!bare && <View style={wood ? styles.woodShelf : glass ? styles.glassShelf : styles.frostShelf} />}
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
  memo?: ReactNode; // 냉장고 문에 붙인 메모지 (오늘 상황)
  minHeight?: number; // 화면을 채울 냉장고 몸체 최소 높이
  emptyNote?: string; // 몸체 안이 비었을 때 문구
  emptyAction?: { label: string; onPress: () => void; disabled?: boolean }; // 빈 냉장고 안 보조 버튼 (예시로 채우기)
}

// 냉장고 얼굴: 눈 둘 + 웃는 입 + 볼터치 (장식, 스크린리더 제외)
function Face() {
  return (
    <View style={styles.face} accessible={false} importantForAccessibility="no-hide-descendants">
      <View style={[styles.cheek, { left: 0 }]} />
      <View style={[styles.eye, { left: 12 }]} />
      <View style={styles.smile} />
      <View style={[styles.eye, { left: 40 }]} />
      <View style={[styles.cheek, { left: 52 }]} />
    </View>
  );
}

const FROST = [
  { left: '10%', top: 14, size: 6 },
  { left: '86%', top: 30, size: 5 },
  { left: '64%', top: 70, size: 6 },
  { left: '30%', top: 86, size: 4 },
] as const;

export function FridgeView({ items, onPick, ranks = {}, header, memo, minHeight, emptyNote, emptyAction }: Props) {
  const freezer = items.filter((i) => i.storage_type === 'FREEZER');
  const fridge = items.filter((i) => i.storage_type === 'FRIDGE');
  const pantry = items.filter((i) => i.storage_type === 'PANTRY');
  const unplaced = items.filter((i) => i.storage_type === null);
  const inside = freezer.length + fridge.length;

  return (
    <View style={styles.wrap}>
      <View style={[styles.cabinet, minHeight ? { minHeight } : null]}>
        {/* 몸체 위쪽 밝은 띠 (민트 몸체에 입체감) */}
        <View style={styles.bodyShine} accessible={false} />
        <View style={styles.cap}>
          <Face />
          {memo ? <View style={styles.memoSlot}>{memo}</View> : null}
        </View>
        {header && <View style={styles.cabinetTop}>{header}</View>}
        <View style={[styles.freezer, styles.compartment]}>
          {FROST.map((f, i) => (
            <View
              key={i}
              accessible={false}
              style={[styles.frost, { left: f.left, top: f.top, width: f.size, height: f.size, borderRadius: f.size / 2 }]}
            />
          ))}
          <View style={styles.zoneHead}>
            <Text style={[styles.zoneTitle, { color: colors.freezerInk }]}>냉동실</Text>
            <Text style={styles.zoneCount}>{freezer.length}</Text>
          </View>
          <Shelves items={freezer} zoneTitle="냉동실" minShelves={MIN_FREEZER_SHELVES} glass={false} ranks={ranks} onPick={onPick} />
        </View>
        {/* 냉장실 문 손잡이 */}
        <View style={styles.handleSlot} accessible={false}>
          <View style={styles.handle} />
        </View>
        <View style={[styles.fridge, styles.compartment]}>
          {/* 냉장실 천장 조명 */}
          <View style={styles.light} />
          <View style={styles.zoneHead}>
            <Text style={styles.zoneTitle}>냉장실</Text>
            <Text style={styles.zoneCount}>{fridge.length}</Text>
          </View>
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
          <Shelves items={fridge} zoneTitle="냉장실" minShelves={MIN_FRIDGE_SHELVES} glass ranks={ranks} onPick={onPick} />
          {/* 야채칸 */}
          <View style={styles.crisperRow} accessible={false}>
            <View style={styles.crisper} />
            <View style={styles.crisper} />
          </View>
        </View>
      </View>
      {/* 냉장고 다리 */}
      <View style={styles.feet} accessible={false}>
        <View style={styles.foot} />
        <View style={styles.foot} />
      </View>

      {pantry.length > 0 && (
        <View style={styles.outside}>
          <View style={styles.zoneHead}>
            <Text style={[styles.zoneTitle, { color: colors.pantryInk }]}>실온 선반</Text>
            <Text style={styles.zoneCount}>{pantry.length}</Text>
          </View>
          <Shelves items={pantry} zoneTitle="실온" minShelves={1} glass={false} wood ranks={ranks} onPick={onPick} />
        </View>
      )}
      {unplaced.length > 0 && (
        <View style={styles.outside}>
          <View style={styles.zoneHead}>
            <Text style={styles.zoneTitle}>자리 안 정함</Text>
            <Text style={styles.zoneCount}>{unplaced.length}</Text>
          </View>
          <View style={styles.tray}>
            <Shelves items={unplaced} zoneTitle="자리 안 정함" minShelves={1} glass={false} bare ranks={ranks} onPick={onPick} />
          </View>
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { gap: 0 },
  // 냉장고 몸체: 민트 + 진한 외곽선 + 아래로 떨어지는 그림자
  cabinet: {
    backgroundColor: colors.body,
    borderRadius: 34,
    borderBottomLeftRadius: 26,
    borderBottomRightRadius: 26,
    borderWidth: stroke.bold,
    borderColor: colors.outline,
    padding: space.md,
    paddingTop: space.sm,
    gap: 0,
    ...pop,
  },
  bodyShine: {
    position: 'absolute',
    top: 10,
    bottom: 10,
    left: 6,
    width: 18,
    borderRadius: 9,
    backgroundColor: colors.bodyHi,
    opacity: 0.8,
  },
  cap: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'flex-start', gap: space.md, paddingHorizontal: space.xs, paddingTop: space.xs, paddingBottom: space.sm },
  memoSlot: { flexShrink: 1, maxWidth: '66%' },
  face: { width: 64, height: 34, marginTop: space.sm },
  eye: { position: 'absolute', top: 6, width: 8, height: 10, borderRadius: 5, backgroundColor: colors.outline },
  smile: {
    position: 'absolute',
    left: 24,
    top: 15,
    width: 16,
    height: 9,
    borderWidth: 3,
    borderTopWidth: 0,
    borderColor: colors.outline,
    borderBottomLeftRadius: 10,
    borderBottomRightRadius: 10,
  },
  cheek: { position: 'absolute', top: 18, width: 12, height: 6, borderRadius: 3, backgroundColor: colors.pin, opacity: 0.6 },
  cabinetTop: { paddingHorizontal: space.xs, paddingBottom: space.sm },
  compartment: {
    borderRadius: 18,
    borderWidth: stroke.bold,
    borderColor: colors.outline,
    padding: space.md,
    paddingHorizontal: space.sm + 2,
    gap: space.sm,
    overflow: 'hidden',
  },
  freezer: { backgroundColor: colors.freezer },
  frost: { position: 'absolute', backgroundColor: '#FFFFFF', opacity: 0.9 },
  fridge: { flex: 1, backgroundColor: colors.interior },
  handleSlot: { height: 14, zIndex: 2 },
  handle: {
    position: 'absolute',
    right: -space.md - 9,
    top: -34,
    width: 12,
    height: 76,
    borderRadius: 6,
    backgroundColor: '#F7FBF9',
    borderWidth: stroke.bold,
    borderColor: colors.outline,
  },
  light: {
    position: 'absolute',
    top: 0,
    left: '20%',
    right: '20%',
    height: 40,
    borderBottomLeftRadius: 40,
    borderBottomRightRadius: 40,
    backgroundColor: '#FFF8DC',
    opacity: 0.7,
  },
  zoneHead: { flexDirection: 'row', alignItems: 'center', gap: space.sm, paddingHorizontal: 2 },
  zoneTitle: { fontSize: font.base - 1, fontWeight: '800', color: colors.text },
  zoneCount: {
    fontSize: font.xs,
    fontWeight: '700',
    color: colors.text,
    backgroundColor: 'rgba(255,255,255,0.75)',
    borderRadius: radius.pill,
    paddingHorizontal: space.sm,
    paddingVertical: 1,
    overflow: 'hidden',
    fontVariant: ['tabular-nums'],
  },
  shelves: { gap: space.sm + 2 },
  shelfWrap: { gap: space.xs + 2 },
  shelfRow: { flexDirection: 'row', gap: space.sm, minHeight: 80, alignItems: 'flex-end', paddingHorizontal: 2 },
  glassShelf: {
    height: 8,
    marginHorizontal: -space.xs,
    borderRadius: 4,
    backgroundColor: colors.glass,
    borderWidth: stroke.thin,
    borderColor: colors.glassEdge,
  },
  frostShelf: {
    height: 8,
    marginHorizontal: -space.xs,
    borderRadius: 4,
    backgroundColor: '#EAF5FB',
    borderWidth: stroke.thin,
    borderColor: colors.glassEdge,
  },
  woodShelf: {
    height: 16,
    marginHorizontal: -space.xs,
    borderRadius: radius.sm,
    backgroundColor: colors.wood,
    borderWidth: stroke.bold,
    borderColor: colors.outline,
    borderBottomWidth: 7,
    borderBottomColor: colors.woodLo,
  },
  crisperRow: { flexDirection: 'row', gap: space.sm, marginTop: 'auto', paddingTop: space.xs },
  crisper: {
    flex: 1,
    height: 28,
    borderWidth: stroke.thin,
    borderColor: colors.glassEdge,
    borderTopLeftRadius: radius.sm,
    borderTopRightRadius: radius.sm,
    borderBottomLeftRadius: 12,
    borderBottomRightRadius: 12,
    backgroundColor: '#E9F6EC',
  },
  feet: { flexDirection: 'row', justifyContent: 'space-between', paddingHorizontal: space.xxl + 2, marginBottom: space.lg },
  foot: { width: 30, height: 12, borderBottomLeftRadius: 10, borderBottomRightRadius: 10, backgroundColor: colors.outline },
  // 뚜껑 달린 용기: 진한 외곽선 + 기한 색 뚜껑
  jar: {
    flex: 1,
    minHeight: 76,
    backgroundColor: colors.surface,
    borderTopLeftRadius: 10,
    borderTopRightRadius: 10,
    borderBottomLeftRadius: radius.md,
    borderBottomRightRadius: radius.md,
    borderWidth: stroke.thin,
    borderColor: colors.outline,
    overflow: 'hidden',
  },
  jarFirst: { borderWidth: stroke.bold, ...pop },
  jarPressed: { transform: [{ scale: 0.97 }], opacity: 0.92 },
  fill: { position: 'absolute', left: 0, right: 0, bottom: 0, backgroundColor: '#EAF4EE' },
  lid: { height: 9, borderBottomWidth: stroke.thin, borderBottomColor: colors.outline },
  jarBody: { flex: 1, padding: space.sm, paddingTop: space.xs + 2, justifyContent: 'space-between', gap: space.xs, alignItems: 'flex-start' },
  jarGap: { flex: 1 },
  jarName: { fontSize: font.sm + 1, fontWeight: '700', color: colors.text, letterSpacing: -0.2 },
  jarFoot: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: space.xs },
  firstBadge: {
    backgroundColor: colors.text,
    color: '#FFFFFF',
    fontSize: 11,
    fontWeight: '800',
    paddingHorizontal: 7,
    paddingVertical: 1,
    borderRadius: radius.pill,
    overflow: 'hidden',
  },
  tag: {
    fontSize: font.xs,
    fontWeight: '700',
    borderRadius: radius.pill,
    paddingHorizontal: space.sm - 1,
    paddingVertical: 1,
    overflow: 'hidden',
    fontVariant: ['tabular-nums'],
  },
  tagPlain: { paddingHorizontal: 0 },
  noDate: { fontSize: font.xs, color: colors.sub },
  partial: { fontSize: 11, color: colors.sub, fontVariant: ['tabular-nums'] },
  emptyNote: { fontSize: font.sm, color: colors.sub, textAlign: 'center', paddingVertical: space.sm, lineHeight: 21 },
  emptyAction: {
    alignSelf: 'center',
    minHeight: 44,
    justifyContent: 'center',
    paddingHorizontal: space.lg,
    borderRadius: radius.pill,
    backgroundColor: colors.memo,
    borderWidth: stroke.thin,
    borderColor: colors.outline,
  },
  emptyActionBusy: { opacity: 0.5 },
  emptyActionText: { fontSize: font.sm, fontWeight: '700', color: colors.text },
  outside: { gap: space.sm, marginBottom: space.lg },
  tray: {
    borderRadius: radius.lg - 6,
    borderWidth: stroke.thin,
    borderColor: '#9AA59F',
    borderStyle: 'dashed',
    backgroundColor: colors.surface,
    padding: space.md,
  },
});
