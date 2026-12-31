// 재료 시트(M1.5·M4): 이 구매분의 남은 양 · 쓰인 요리 · 제품 정보(제조사·바코드·제조번호) · 회수 정보. 접혀 있다가 눌렀을 때만 불러온다.
import { useState } from 'react';
import { Pressable, StyleSheet, Text, TextInput, View } from 'react-native';

import { ApiError, InventoryItem, ItemUses, api } from '../api';
import { colors, font, pillBase, radius, space } from '../theme';
import { RecallPanel } from './RecallPanel';

export function PurchaseInfo({ token, item, defaultOpen = false }: { token: string; item: InventoryItem; defaultOpen?: boolean }) {
  const [open, setOpen] = useState(defaultOpen); // PC 상세 칸은 처음부터 펼침 (FINAL-1)
  const [u, setU] = useState<ItemUses | null>(null);
  const [maker, setMaker] = useState(item.manufacturer ?? '');
  const [barcode, setBarcode] = useState(item.barcode ?? '');
  const [lot, setLot] = useState(item.lot_no ?? '');
  const [msg, setMsg] = useState<string | null>(null);
  const [rev, setRev] = useState(0);
  async function toggle() {
    if (!open) api.itemUses(token, item.id).then(setU).catch(() => setU(null));
    setOpen(!open);
  }
  async function save() {
    try {
      await api.updateItem(token, item.id, { manufacturer: maker.trim() || null, barcode: barcode.replace(/\D/g, '') || null, lot_no: lot.trim() || null });
      setMsg('제품 정보를 저장했어요');
      setRev(rev + 1);
    } catch (e) {
      setMsg(e instanceof ApiError ? e.message : '저장하지 못했어요.');
    }
  }
  return (
    <View style={styles.box}>
      <Pressable accessibilityRole="button" onPress={toggle} style={styles.head}>
        <Text style={styles.headText}>구매분 정보 · 회수 확인 {open ? '▲' : '▼'}</Text>
      </Pressable>
      {open && (
        <View style={{ gap: space.xs }}>
          {u && (
            <>
              <Text style={styles.body}>
                {u.quantity ? `처음 ${Number(u.quantity)}${u.unit ?? ''} · 남은 ${u.remaining != null ? `${Number(u.remaining)}${u.unit ?? ''}` : '양 모름'}` : '처음 수량을 적지 않았어요'}
              </Text>
              {u.remaining_note && <Text style={styles.meta}>{u.remaining_note}</Text>}
              {u.uses.length > 0 && <Text style={styles.meta}>이 구매분으로 만든 요리: {u.uses.map((x) => `${x.at} ${x.recipe}(${x.amount ? `${Number(x.amount)}${u.unit ?? ''}` : x.mode})`).join(', ')}</Text>}
            </>
          )}
          <Text style={styles.sub}>제품 정보 (선택 · 포장에 적힌 그대로)</Text>
          <TextInput value={maker} onChangeText={setMaker} placeholder="제조사" accessibilityLabel="제조사" style={styles.input} />
          <TextInput value={barcode} onChangeText={setBarcode} keyboardType="number-pad" placeholder="바코드 숫자" accessibilityLabel="바코드" style={styles.input} />
          <TextInput value={lot} onChangeText={setLot} placeholder="제조번호" accessibilityLabel="제조번호" style={styles.input} />
          <Pressable accessibilityRole="button" onPress={save} style={styles.pill}><Text style={styles.pillText}>제품 정보 저장</Text></Pressable>
          {msg && <Text style={styles.meta}>{msg}</Text>}
          <RecallPanel key={rev} token={token} itemId={item.id} compact />
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  box: { borderTopWidth: 1, borderTopColor: colors.line, paddingTop: space.xs, gap: space.xs },
  head: { minHeight: 44, justifyContent: 'center' },
  headText: { fontSize: font.sm, fontWeight: '700', color: colors.primary },
  sub: { fontSize: font.sm, fontWeight: '700', color: colors.text },
  body: { fontSize: font.sm, color: colors.text, lineHeight: 20 },
  meta: { fontSize: font.sm, color: colors.sub, lineHeight: 20 },
  input: { borderWidth: 1, borderColor: colors.line, borderRadius: radius.sm, padding: space.sm, minHeight: 44, fontSize: font.base, color: colors.text, backgroundColor: colors.surface },
  pill: { ...pillBase, minHeight: 44, justifyContent: 'center', alignSelf: 'flex-start' },
  pillText: { fontSize: font.sm, fontWeight: '700', color: colors.text },
});
