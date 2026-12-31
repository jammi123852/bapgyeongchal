// 홈 첫 화면 = 문을 연 냉장고 한 대 (2026-10-03 사용자 요청: "들어오자마자 냉장고처럼, 안에 내가 넣은 재료가 있게").
// 냉장고 몸체: 위 냉동실(서리 낀 칸) + 아래 냉장실(유리 선반 여러 단, 비어 있어도 선반은 보인다).
// 몸체 밖: 실온 선반(나무) · 자리 안 정함 쟁반. 재료 하나 = 뚜껑 달린 밀폐용기 + 기한 스티커.
// 먼저 먹을 재료는 용기 위에 "먼저 1" 딱지 (Eat-First 추천, 누르면 추천 id 와 함께 시트를 연다). 기준: DESIGN.md
import { useState } from 'react';
import type { ReactNode } from 'react';
import { Platform, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';

import type { InventoryItem } from '../api';
import { daysLeft } from '../dates';
import { colors, font, pop, radius, space, stroke } from '../theme';

const DEFAULT_COLUMNS = 3; // 모바일 3칸. PC 넓은 화면은 columns 로 늘린다 (FINAL-1)
const MIN_FRIDGE_SHELVES = 3; // 비어 있어도 냉장실 선반 3단은 그린다 (냉장고로 보이게)
const MIN_FREEZER_SHELVES = 1;
// QA-01: 칸마다 이 단 수를 넘으면 그 칸 안에서만 스크롤(냉동실이 길어져도 냉장실·실온 선반이 밀려나지 않게)
// QA-01 추가 피드백: 겹친 스크롤을 줄이려 상한을 넉넉히 — 식품이 아주 많을 때만 칸 안 스크롤이 생긴다
const MAX_SHELVES = { freezer: 6, fridge: 12, pantry: 12, tray: 4 }; // 2차 측정(2026-12-01): 33개에서도 칸 안 스크롤이 생겨 스크롤 수가 2→3 으로 늘어 상한을 더 올림
const COMPACT_CAP_W = 640; // QA-02: 이 폭 이상이면 냉장고 윗면을 한 줄로 합침
const SHELF_ROW_H = 100; // 선반 한 단(용기 80 + 선반 판·간격) 대략 높이

// QA-01: 화면 묶음 표시용 — 이름이 같은 구매분을 한 칸에 모은다(띄어쓰기·대소문자 무시). 데이터는 합치지 않는다
export function sameNameKey(name: string): string {
  return name.replace(/\s+/g, '').toLowerCase();
}
type Entry = { key: string; items: InventoryItem[] };
function groupEntries(items: InventoryItem[]): Entry[] {
  const order: Entry[] = [];
  const by: Record<string, Entry> = {};
  for (const it of items) {
    const k = sameNameKey(it.custom_name);
    if (!by[k]) {
      by[k] = { key: k, items: [] };
      order.push(by[k]);
    }
    by[k].items.push(it);
  }
  return order;
}

// 이름이 같은 구매분 묶음 한 칸: 가장 이른 기한 스티커, 가장 앞선 '먼저 n', 구매 기록 수·개봉 수. 누르면 구매분 목록
function GroupJar({ items, zoneTitle, ranks, onOpen, selectedId }: { items: InventoryItem[]; zoneTitle: string; ranks: Record<string, number>; onOpen: (items: InventoryItem[], zoneTitle: string) => void; selectedId?: string | null }) {
  const selected = !!selectedId && items.some((i) => i.id === selectedId);
  const sorted = [...items].sort((a, b) => (a.expiry_date ?? '9999').localeCompare(b.expiry_date ?? '9999'));
  const tag = sticker(sorted[0].expiry_date);
  const rs = items.map((i) => ranks[i.id]).filter((r): r is number => r !== undefined);
  const rank = rs.length ? Math.min(...rs) : undefined;
  const opened = items.filter((i) => i.opened_date).length;
  const name = items[0].custom_name;
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`${zoneTitle} ${name} ${items.length}개 묶음, 구매 기록 ${items.length}건${opened ? `, 개봉 ${opened}개` : ''}${tag ? `, 가장 이른 기한 ${tag.text}` : ''}${rank ? `, 먼저 먹을 것 ${rank}번` : ''}`}
      onPress={() => onOpen(items, zoneTitle)}
      aria-current={selected ? 'true' : undefined}
      style={({ pressed }) => [styles.jar, rank !== undefined && styles.jarFirst, selected && styles.jarSelected, pressed && styles.jarPressed]}
    >
      <View style={[styles.lid, { backgroundColor: tag?.lid ?? colors.lidNone }]} />
      <View style={styles.jarBody}>
        {rank !== undefined && (
          <Text style={styles.firstBadge} accessible={false}>
            먼저 {rank}
          </Text>
        )}
        <Text style={styles.jarName} numberOfLines={2}>
          {name} <Text style={styles.groupCount}>{items.length}개</Text>
        </Text>
        <View style={styles.jarFoot}>
          {tag ? (
            <Text style={[styles.tag, { backgroundColor: tag.bg, color: tag.ink }, tag.bg === 'transparent' && styles.tagPlain]}>{tag.text}</Text>
          ) : (
            <Text style={styles.noDate}>기한 없음</Text>
          )}
          <Text style={styles.partial}>구매 {items.length}건{opened ? ` · 개봉 ${opened}` : ''}</Text>
        </View>
      </View>
    </Pressable>
  );
}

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

function Jar({ item, zoneTitle, rank, onPick, selected }: JarProps & { selected?: boolean }) {
  const tag = sticker(item.expiry_date);
  const ratio = item.remaining_ratio === null ? 1 : Number(item.remaining_ratio);
  const partial = ratio < 1;
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`${zoneTitle} ${item.custom_name}${tag ? `, ${tag.text}` : ''}${rank ? `, 먼저 먹을 것 ${rank}번` : ''}${selected ? ', 지금 보는 중' : ''}`}
      aria-current={selected ? 'true' : undefined}
      onPress={() => onPick(item)}
      style={({ pressed }) => [styles.jar, rank !== undefined && styles.jarFirst, selected && styles.jarSelected, pressed && styles.jarPressed]}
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
  onPickGroup,
  maxShelves,
  selectedId,
  columns = DEFAULT_COLUMNS,
}: {
  columns?: number;
  selectedId?: string | null;
  onPickGroup?: (items: InventoryItem[], zoneTitle: string) => void;
  maxShelves?: number;
  items: InventoryItem[];
  zoneTitle: string;
  minShelves: number;
  glass: boolean;
  wood?: boolean; // 실온: 나무 선반 판
  bare?: boolean; // 쟁반: 선반 판 없음
  ranks: Record<string, number>;
  onPick: (item: InventoryItem) => void;
}) {
  // 묶음 표시는 onPickGroup 이 있을 때만(없으면 예전처럼 구매분마다 한 칸)
  const entries: Entry[] = onPickGroup ? groupEntries(items) : items.map((it) => ({ key: it.id, items: [it] }));
  const rows: Entry[][] = [];
  for (let i = 0; i < entries.length; i += columns) rows.push(entries.slice(i, i + columns));
  while (rows.length < minShelves) rows.push([]);
  const body = (
    <View style={styles.shelves}>
      {rows.map((row, r) => (
        <View key={r} style={styles.shelfWrap}>
          <View style={styles.shelfRow}>
            {row.map((en) =>
              en.items.length > 1 && onPickGroup ? (
                <GroupJar key={`g-${en.key}`} items={en.items} zoneTitle={zoneTitle} ranks={ranks} onOpen={onPickGroup} selectedId={selectedId} />
              ) : (
                <Jar key={en.items[0].id} item={en.items[0]} zoneTitle={zoneTitle} rank={ranks[en.items[0].id]} onPick={onPick} selected={selectedId === en.items[0].id} />
              ),
            )}
            {Array.from({ length: columns - row.length }).map((_, k) => (
              <View key={`gap-${k}`} style={styles.jarGap} />
            ))}
          </View>
          {/* 선반 판: 냉장실 유리 · 냉동실 서리 · 실온 나무 · 쟁반은 없음 */}
          {!bare && <View style={wood ? styles.woodShelf : glass ? styles.glassShelf : styles.frostShelf} />}
        </View>
      ))}
    </View>
  );
  // QA-01: 단 수가 많으면 이 칸 안에서만 스크롤(전체 화면이 끝없이 길어지지 않게)
  if (maxShelves && rows.length > maxShelves) {
    return (
      <ScrollView style={{ maxHeight: maxShelves * SHELF_ROW_H }} nestedScrollEnabled accessibilityLabel={`${zoneTitle} 목록, ${entries.length}칸 · 칸 안에서 스크롤`}>
        {body}
      </ScrollView>
    );
  }
  return body;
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
  emptyAction2?: { label: string; onPress: () => void; disabled?: boolean }; // FINAL-1: 데모로 모든 기능 체험하기
  columns?: number; // 선반 한 단의 칸 수 (기본 3, PC 넓은 화면은 더 많이)
  besideFridge?: boolean; // PC: 실온 선반·쟁반을 냉장고 옆에 둔다
  onPickGroup?: (items: InventoryItem[], zoneTitle: string) => void; // QA-01: 이름이 같은 구매분 묶음을 눌렀을 때(없으면 묶지 않음)
  selectedId?: string | null; // QA-01: 상세에서 보고 있는 구매분 id(이름이 아니라 id 로 표시)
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

export function FridgeView({ items, onPick, ranks = {}, header, memo, minHeight, emptyNote, emptyAction, emptyAction2, columns = DEFAULT_COLUMNS, besideFridge = false, onPickGroup, selectedId }: Props) {
  const outsideColumns = besideFridge ? Math.max(2, Math.floor(columns / 2)) : columns;
  const freezer = items.filter((i) => i.storage_type === 'FREEZER');
  const fridge = items.filter((i) => i.storage_type === 'FRIDGE');
  const pantry = items.filter((i) => i.storage_type === 'PANTRY');
  const unplaced = items.filter((i) => i.storage_type === null);
  const inside = freezer.length + fridge.length;
  // QA-02: 냉장고 몸체 폭이 넉넉하면(≥ COMPACT_CAP_W) '내 냉장고 n개·찾기' 줄을 얼굴 아래·메모 왼쪽에 둔다(메모 높이만큼 비던 자리 사용 → 첫 화면 카드 한 단 더).
  // 좁은 화면(폰)은 버튼 줄이 메모 옆에 들어가지 않아 예전 배치 그대로.
  const [capW, setCapW] = useState(0);
  const compactCap = !!(memo && header) && capW >= COMPACT_CAP_W;

  return (
    <View style={[styles.wrap, besideFridge && styles.wrapRow]}>
      <View style={besideFridge ? styles.mainCol : undefined}>
      <View style={[styles.cabinet, minHeight ? { minHeight } : null]} onLayout={(e) => setCapW(e.nativeEvent.layout.width)}>
        {/* 몸체 위쪽 밝은 띠 (민트 몸체에 입체감) */}
        <View style={styles.bodyShine} accessible={false} />
        <View style={styles.cap}>
          {compactCap ? (
            <View style={styles.capLeft}>
              <Face />
              <View style={styles.capHeader}>{header}</View>
            </View>
          ) : (
            <Face />
          )}
          {memo ? <View style={styles.memoSlot}>{memo}</View> : null}
        </View>
        {header && !compactCap && <View style={styles.cabinetTop}>{header}</View>}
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
          <Shelves items={freezer} zoneTitle="냉동실" minShelves={MIN_FREEZER_SHELVES} glass={false} ranks={ranks} onPick={onPick} onPickGroup={onPickGroup} selectedId={selectedId} maxShelves={MAX_SHELVES.freezer} columns={columns} />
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
          {inside === 0 && emptyAction2 ? (
            <Pressable
              accessibilityRole="button"
              accessibilityState={{ disabled: !!emptyAction2.disabled }}
              disabled={emptyAction2.disabled}
              onPress={emptyAction2.onPress}
              style={[styles.emptyAction, styles.emptyActionStrong, emptyAction2.disabled && styles.emptyActionBusy]}
            >
              <Text style={[styles.emptyActionText, styles.emptyActionStrongText]}>{emptyAction2.label}</Text>
            </Pressable>
          ) : null}
          <Shelves items={fridge} zoneTitle="냉장실" minShelves={MIN_FRIDGE_SHELVES} glass ranks={ranks} onPick={onPick} onPickGroup={onPickGroup} selectedId={selectedId} maxShelves={MAX_SHELVES.fridge} columns={columns} />
          {/* 야채칸 */}
          <View style={styles.crisperRow} accessible={false}>
            {/* QA-01: 냉장고 그림의 야채칸(장식). 입력 칸으로 오해하지 않게 이름을 적는다 */}
            <View style={styles.crisper}><Text style={styles.crisperText}>야채칸</Text></View>
            <View style={styles.crisper}><Text style={styles.crisperText}>야채칸</Text></View>
          </View>
        </View>
      </View>
      {/* 냉장고 다리 */}
      <View style={styles.feet} accessible={false}>
        <View style={styles.foot} />
        <View style={styles.foot} />
      </View>
      </View>

      <View style={besideFridge ? styles.sideCol : undefined}>
      {pantry.length > 0 && (
        <View style={styles.outside}>
          <View style={styles.zoneHead}>
            <Text style={[styles.zoneTitle, { color: colors.pantryInk }]}>실온 선반</Text>
            <Text style={styles.zoneCount}>{pantry.length}</Text>
          </View>
          <Shelves items={pantry} zoneTitle="실온" minShelves={1} glass={false} wood ranks={ranks} onPick={onPick} onPickGroup={onPickGroup} selectedId={selectedId} maxShelves={MAX_SHELVES.pantry} columns={outsideColumns} />
        </View>
      )}
      {unplaced.length > 0 && (
        <View style={styles.outside}>
          <View style={styles.zoneHead}>
            <Text style={styles.zoneTitle}>자리 안 정함</Text>
            <Text style={styles.zoneCount}>{unplaced.length}</Text>
          </View>
          <View style={styles.tray}>
            <Shelves items={unplaced} zoneTitle="자리 안 정함" minShelves={1} glass={false} bare ranks={ranks} onPick={onPick} onPickGroup={onPickGroup} selectedId={selectedId} maxShelves={MAX_SHELVES.tray} columns={outsideColumns} />
          </View>
        </View>
      )}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { gap: 0 },
  emptyActionStrong: { backgroundColor: colors.primary },
  emptyActionStrongText: { color: colors.primaryText },
  // PC: 냉장고 몸체 옆에 실온 선반·쟁반 (FINAL-1)
  wrapRow: { flexDirection: 'row', alignItems: 'flex-start', gap: space.lg },
  mainCol: { flex: 2.2, minWidth: 0 },
  // QA-01: 넓은 화면에서 실온 선반 열은 냉장고를 내려도 화면에 붙어 있다(옆이 비어 보이지 않게, 웹만)
  sideCol: { flex: 1, minWidth: 0, ...(Platform.OS === 'web' ? ({ position: 'sticky', top: 8 } as object) : {}) },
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
  capLeft: { flex: 1, gap: space.xs },
  capHeader: { marginTop: 'auto' },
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
  frost: { position: 'absolute', backgroundColor: colors.frost, opacity: 0.9 },
  fridge: { flex: 1, backgroundColor: colors.interior },
  handleSlot: { height: 14, zIndex: 2 },
  handle: {
    position: 'absolute',
    right: -space.md - 9,
    top: -34,
    width: 12,
    height: 76,
    borderRadius: 6,
    backgroundColor: colors.handleBg,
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
    backgroundColor: colors.lamp,
    opacity: 0.7,
  },
  zoneHead: { flexDirection: 'row', alignItems: 'center', gap: space.sm, paddingHorizontal: 2 },
  zoneTitle: { fontSize: font.base - 1, fontWeight: '800', color: colors.text },
  zoneCount: {
    fontSize: font.xs,
    fontWeight: '700',
    color: colors.text,
    backgroundColor: colors.countBg,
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
    backgroundColor: colors.frostShelf,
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
  crisperText: { fontSize: font.xs, color: colors.text, opacity: 0.75, textAlign: 'center', lineHeight: 26 },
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
    backgroundColor: colors.drawer,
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
  jarSelected: { borderWidth: 4, borderColor: colors.primary, backgroundColor: colors.jarFill },
  fill: { position: 'absolute', left: 0, right: 0, bottom: 0, backgroundColor: colors.jarFill },
  lid: { height: 9, borderBottomWidth: stroke.thin, borderBottomColor: colors.outline },
  jarBody: { flex: 1, padding: space.sm, paddingTop: space.xs + 2, justifyContent: 'space-between', gap: space.xs, alignItems: 'flex-start' },
  jarGap: { flex: 1 },
  groupCount: { fontSize: font.sm, fontWeight: '800', color: colors.primary },
  // QA-01: 한글 이름을 단어 중간에서 자르지 않는다(웹 keep-all). 공백 없는 아주 긴 이름은 두 줄 뒤 말줄임(전체 이름은 상세에서)
  jarName: { fontSize: font.sm + 1, fontWeight: '700', color: colors.text, letterSpacing: -0.2, ...(Platform.OS === 'web' ? ({ wordBreak: 'keep-all', overflowWrap: 'anywhere' } as object) : {}) },
  jarFoot: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: space.xs },
  firstBadge: {
    backgroundColor: colors.text,
    color: colors.onBadge,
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
  // QA-01: 같은 이름 구매분을 가르는 보조 정보라 조금 더 크고 진하게(본문색)
  noDate: { fontSize: font.xs + 1, color: colors.text, fontWeight: '600' },
  partial: { fontSize: font.xs + 1, color: colors.text, fontWeight: '600', fontVariant: ['tabular-nums'] },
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
    borderColor: colors.trayLine,
    borderStyle: 'dashed',
    backgroundColor: colors.surface,
    padding: space.md,
  },
});
