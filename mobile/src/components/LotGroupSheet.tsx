// QA-01: 이름이 같은 구매분 묶음 펼치기. 화면에서만 모아 보여 줄 뿐, 구매분 기록(id·기한·보관 이력·사용량·섭취 연결)은 합치지 않는다.
// 한 줄 = 구매분 하나. 누르면 그 구매분의 기존 상세(개봉·위치 변경·버림·나눔 등은 구매분마다)로 간다.
// 관리 필요 표시는 서버 공통 정책(/storage/items)의 그 구매분 결과만 쓴다(한 구매분 문제를 묶음 전체에 붙이지 않음).
import { useEffect, useState } from 'react';
import { Modal, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';

import { InventoryItem, StorageRow, api } from '../api';
import { sticker } from './FridgeView';
import { colors, font, ink, radius, space, stroke, keepAll } from '../theme';

const LOC: Record<string, string> = { FRIDGE: '냉장', FREEZER: '냉동', PANTRY: '실온' };
// 공통 정책 결과 중 화면에 '관리 필요'로 강조할 등급(회수·폐기·보관 위반·정보 부족·임박)
const ATTENTION = new Set(['F', 'C', 'D', 'E', 'B']);

function qty(it: InventoryItem): string | null {
  const unit = it.quantity_unit ?? '';
  if (it.quantity_remaining != null && it.quantity != null) return `남은 양 ${Number(it.quantity_remaining)}${unit} / ${Number(it.quantity)}${unit}`;
  if (it.quantity != null) return `수량 ${Number(it.quantity)}${unit}`;
  return null;
}

export function LotGroupSheet({ token, items, zoneTitle, onPick, onClose }: {
  token: string; items: InventoryItem[] | null; zoneTitle: string; onPick: (item: InventoryItem) => void; onClose: () => void;
}) {
  const [rows, setRows] = useState<Record<string, StorageRow>>({});
  useEffect(() => {
    if (!items) return;
    let alive = true;
    api.storageItems(token).then((rs) => alive && setRows(Object.fromEntries(rs.map((r) => [r.id, r])))).catch(() => undefined);
    return () => { alive = false; };
  }, [items, token]);
  if (!items) return null;
  const sorted = [...items].sort((a, b) => (a.expiry_date ?? '9999').localeCompare(b.expiry_date ?? '9999'));
  const makers = new Set(items.map((i) => i.manufacturer ?? ''));
  return (
    <Modal visible transparent animationType="slide" onRequestClose={onClose}>
      <Pressable style={styles.backdrop} onPress={onClose} accessibilityLabel="닫기" />
      <View style={styles.sheet} accessibilityViewIsModal accessibilityLabel={`${items[0].custom_name} 구매분 목록`}>
        <View style={styles.head}>
          <Text style={styles.title}>{items[0].custom_name} · {zoneTitle} {items.length}개</Text>
          <Pressable accessibilityRole="button" onPress={onClose} style={styles.close}><Text style={styles.closeText}>닫기</Text></Pressable>
        </View>
        <Text style={styles.meta}>
          구매 기록 {items.length}건 · 구매분마다 기록이 따로예요{makers.size > 1 ? ' · 제조사가 달라요' : ''}
        </Text>
        <ScrollView style={{ flexGrow: 0 }} contentContainerStyle={{ gap: space.sm }}>
          {sorted.map((it, i) => {
            const tag = sticker(it.expiry_date);
            const r = rows[it.id];
            const warn = r && ATTENTION.has(r.overall);
            const q = qty(it);
            return (
              <Pressable
                key={it.id}
                accessibilityRole="button"
                accessibilityLabel={`구매분 ${i + 1}: ${it.custom_name}${it.manufacturer ? ` ${it.manufacturer}` : ''}${tag ? `, ${tag.text}` : ''}${it.opened_date ? ', 개봉' : ', 미개봉'}${warn ? `, ${r.overall_label}` : ''}`}
                onPress={() => onPick(it)}
                style={({ pressed }) => [styles.row, warn && styles.rowWarn, pressed && { opacity: 0.85 }]}
              >
                <View style={[styles.lid, { backgroundColor: tag?.lid ?? colors.lidNone }]} />
                <View style={styles.rowBody}>
                  <Text style={styles.rowTitle}>구매분 {i + 1}{it.manufacturer ? ` · ${it.manufacturer}` : ''}</Text>
                  <Text style={styles.line}>
                    {it.expiry_date ? `소비기한 ${it.expiry_date}${tag ? ` (${tag.text})` : ''}` : '소비기한 없음'}
                    {it.purchase_date ? ` · 산 날 ${it.purchase_date}` : ''}
                  </Text>
                  <Text style={styles.line}>
                    {it.opened_date ? `개봉 ${it.opened_date}` : '미개봉'} · {it.storage_type ? LOC[it.storage_type] : '자리 모름'}{q ? ` · ${q}` : ''}
                  </Text>
                  {r && <Text style={[styles.line, warn && styles.warnText]}>{r.overall_label}</Text>}
                </View>
              </Pressable>
            );
          })}
        </ScrollView>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  backdrop: { flex: 1, backgroundColor: colors.backdrop },
  sheet: {
    backgroundColor: colors.surface, borderTopLeftRadius: radius.lg + 4, borderTopRightRadius: radius.lg + 4, borderWidth: stroke.bold,
    borderBottomWidth: 0, borderColor: colors.outline, paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: space.xxl,
    gap: space.sm, width: '100%', maxWidth: 560, alignSelf: 'center', maxHeight: '85%',
  },
  head: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: space.sm },
  title: { fontSize: font.lg, fontWeight: '800', color: colors.text, flex: 1 },
  close: { minHeight: 44, minWidth: 44, justifyContent: 'center', alignItems: 'flex-end' },
  closeText: { fontSize: font.sm, fontWeight: '700', color: colors.primary },
  meta: { fontSize: font.sm, color: colors.sub },
  row: { ...ink, borderRadius: radius.md, overflow: 'hidden', backgroundColor: colors.card },
  rowWarn: { borderColor: colors.warn, borderWidth: stroke.bold },
  lid: { height: 7, borderBottomWidth: stroke.thin, borderBottomColor: colors.outline },
  rowBody: { padding: space.sm, gap: 2 },
  rowTitle: { fontSize: font.base, fontWeight: '800', color: colors.text, ...keepAll },
  line: { fontSize: font.sm, color: colors.text },
  warnText: { color: colors.warn, fontWeight: '700' },
});
