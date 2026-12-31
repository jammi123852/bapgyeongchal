// 냉장고 칸의 재료를 누르면 아래에서 올라오는 시트: 이름·기한·남은 양 + 원탭 처리(먹음 / 일부 / 버림 / 기한 지남).
import { PurchaseInfo } from './PurchaseInfo';
import { ItemStorage } from './StoragePanels';
import { useEffect, useState } from 'react';
import { Modal, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';

import { api } from '../api';
import type { ActionType, FoodWarning, InventoryItem, StorageDetail } from '../api';
import { daysLeft, formatMonthDay } from '../dates';
import { colors, font, ink, pillBase, radius, space, stroke, keepAll } from '../theme';
import { ActionButtons } from './ActionButtons';
import { sticker } from './FridgeView';

const STORAGE_LABEL: Record<string, string> = { FRIDGE: '냉장실', FREEZER: '냉동실', PANTRY: '실온' };
const KIND_LABEL: Record<string, string> = {
  KIMCHI: '김치·절임',
  NAMUL: '나물·무침',
  STIR_FRY: '볶음',
  BRAISED: '조림',
  SOUP: '국·찌개',
  FRIED: '전·튀김',
  OTHER: '기타',
};

interface Props {
  item: InventoryItem | null;
  busy: boolean;
  warnings?: FoodWarning[]; // 먹기 전 경고 (알레르기·반복된 특징·회복 중)
  reasons?: string; // 먼저 먹을 것으로 고른 이유 (Eat-First 추천에서 연 경우)
  onClose: () => void;
  onAction: (item: InventoryItem, action: ActionType, ratio?: string) => void;
  onShare?: (item: InventoryItem) => void; // 이웃에게 나눔 (기한이 지나지 않은 음식만)
  token?: string; // M1.5·M4: 구매분 정보·회수 확인(접힘)
  docked?: boolean; // PC 넓은 화면: 아래 시트 대신 냉장고 옆 상세 칸으로 (목록을 가리지 않음, FINAL-1)
  onStorageChanged?: () => void; // QA-01: 보관 위치·개봉·해동 기록이 서버에 저장되면 부모가 목록·상단을 다시 불러온다
}

// 냉장고 칸과 같은 기한 스티커 (기한 표시를 앱 전체에서 하나로)
export function DayTag({ expiry }: { expiry: string | null }) {
  const tag = sticker(expiry);
  if (!tag) return <Text style={styles.noDate}>기한 없음</Text>;
  return (
    <Text style={[styles.tag, { backgroundColor: tag.bg, color: tag.ink }, tag.bg === 'transparent' && styles.tagPlain]}>
      {tag.text}
    </Text>
  );
}

export function ItemSheet(props: Props) {
  const { item, onClose, docked } = props;
  if (docked) {
    // PC: 냉장고 옆 상세 칸. 기본 정보·처리 버튼(왼쪽)과 구매분·보관 이력(오른쪽)을 나란히
    if (!item) return null;
    return (
      <View style={[styles.sheet, styles.docked]} accessibilityLabel={`${item.custom_name} 상세`}>
        <View style={[styles.lid, { backgroundColor: sticker(item.expiry_date)?.lid ?? colors.lidNone }]} accessible={false} />
        {/* QA-01: 상세 칸 위에 늘 보이는 닫기(내용을 스크롤해도 그대로). 아래쪽 '상세 닫기'도 유지 */}
        <View style={styles.dockHead}>
          <Text style={styles.dockTitle} numberOfLines={1}>{item.custom_name} 상세</Text>
          <Pressable accessibilityRole="button" accessibilityLabel="상세 닫기(위)" onPress={onClose} style={styles.dockClose}>
            <Text style={styles.dockCloseText}>✕ 닫기</Text>
          </Pressable>
        </View>
        <ScrollView key={item.id} style={{ flex: 1 }} contentContainerStyle={{ gap: space.md, paddingTop: space.sm }} keyboardShouldPersistTaps="handled">
          <SheetBody {...props} item={item} />
        </ScrollView>
      </View>
    );
  }
  return (
    <Modal visible={item !== null} transparent animationType="slide" onRequestClose={onClose}>
      <Pressable style={styles.backdrop} onPress={onClose} accessibilityLabel="닫기" />
      {item && (
        <View style={[styles.sheet, styles.sheetMax]} accessibilityViewIsModal>
          {/* 용기 뚜껑 색 띠: 냉장고 칸의 뚜껑과 같은 기한 색 */}
          <View style={[styles.lid, { backgroundColor: sticker(item.expiry_date)?.lid ?? colors.lidNone }]} accessible={false} />
          <View style={styles.grip} />
          {/* M6: 보관 방법·이력을 펼치면 화면보다 길어질 수 있어 시트 안을 스크롤 */}
          <ScrollView style={{ flexGrow: 0 }} contentContainerStyle={{ gap: space.md }} keyboardShouldPersistTaps="handled">
            <SheetBody {...props} item={item} />
          </ScrollView>
        </View>
      )}
    </Modal>
  );
}

// QA-03: 안전 판단 요약을 상세 위쪽에 — 좁은 화면에서 '보관 ▼'가 접혀 있어도 보이게.
// 회수 확인·공식 폐기/먹지 않기 권고(F·C·D)와 단순 정보 부족(E, 폐기 권고 아님)을 구분한다. 판정은 서버(보관 상세)와 같은 값.
function SafetyNotice({ token, item }: { token: string; item: InventoryItem }) {
  const [d, setD] = useState<StorageDetail | null>(null);
  useEffect(() => {
    let alive = true;
    api.storageItem(token, item.id).then((x) => { if (alive) setD(x); }).catch(() => { if (alive) setD(null); });
    return () => { alive = false; };
  }, [token, item.id, item.storage_type, item.opened_date, item.expiry_date]);
  if (!d) return null;
  const first = d.actions[0]?.text;
  if (d.overall === 'F' || d.overall === 'C' || d.overall === 'D') {
    const head = d.overall === 'F' ? '회수 확인 필요' : d.overall === 'C' ? '권장 기간·소비기한 지남' : '공식 권고에서 벗어난 보관 기록';
    return (
      <View style={styles.dangerBox} accessibilityRole="alert" accessibilityLabel={`안전 안내: ${head}`}>
        <Text style={styles.dangerHead}>{head}</Text>
        {first ? <Text style={styles.dangerText}>{first}</Text> : null}
      </View>
    );
  }
  if (d.overall === 'E' && (d.policy?.unresolved?.length ?? 0) > 0) {
    return (
      <View style={styles.infoBox} accessibilityLabel="안전 안내: 보관 정보 확인 필요">
        <Text style={styles.infoHead}>보관 정보가 부족해 안전 여부를 판단하지 못했어요</Text>
        <Text style={styles.infoText}>폐기 권고는 아니에요. 아래 ‘보관’에서 둔 곳과 시각을 확인해 주세요.</Text>
      </View>
    );
  }
  return null;
}

function SheetBody({ item, busy, warnings = [], reasons, onClose, onAction, onShare, token, docked, onStorageChanged }: Props & { item: InventoryItem }) {
  return (
    <>
          <View style={styles.head}>
            <Text style={styles.name}>{item.custom_name}</Text>
            <DayTag expiry={item.expiry_date} />
          </View>
          <Text style={styles.meta}>
            {[
              item.storage_type ? STORAGE_LABEL[item.storage_type] : '자리 안 정함',
              item.expiry_date ? `기한 ${formatMonthDay(item.expiry_date)}` : null,
              item.opened_date ? `개봉 ${item.opened_date}` : null,
              item.food_kind ? KIND_LABEL[item.food_kind] : null,
              item.main_ingredients?.length ? `주재료 ${item.main_ingredients.join('·')}` : null,
            ]
              .filter(Boolean)
              .join(', ')}
          </Text>
          {reasons ? <Text style={styles.reasons}>먼저 먹을 이유: {reasons}</Text> : null}
          {warnings.length > 0 && (
            <View style={styles.warnBox} accessibilityLiveRegion="polite">
              {warnings.map((w) => (
                <Text key={w.code} style={styles.warnText}>
                  {w.text}
                </Text>
              ))}
            </View>
          )}
          {token && <SafetyNotice token={token} item={item} />}
          <ActionButtons
            itemName={item.custom_name}
            currentRatio={item.remaining_ratio}
            disabled={busy}
            expired={(daysLeft(item.expiry_date) ?? 0) < 0}
            onAction={(action, ratio) => onAction(item, action, ratio)}
          />
          {onShare && (daysLeft(item.expiry_date) ?? 0) >= 0 ? (
            <Pressable
              accessibilityRole="button"
              accessibilityLabel={`${item.custom_name} 이웃에게 나눔`}
              disabled={busy}
              onPress={() => onShare(item)}
              style={({ pressed }) => [styles.share, pressed && { opacity: 0.85 }]}
            >
              <Text style={styles.shareText}>다 못 먹을 것 같으면 이웃에게 나눔</Text>
            </Pressable>
          ) : null}
          {token && (
            <View style={docked ? styles.dockedHistory : undefined}>
              {/* 보관 상태가 먼저, 제품 정보 입력(바코드 등)은 접어 둔다 */}
              {token && <ItemStorage token={token} itemId={item.id} defaultOpen={docked} onChanged={onStorageChanged} />}
              {token && <PurchaseInfo token={token} item={item} />}
            </View>
          )}
          <Pressable accessibilityRole="button" onPress={onClose} style={styles.close}>
            <Text style={styles.closeText}>{docked ? '상세 닫기' : '닫기'}</Text>
          </Pressable>
    </>
  );
}

const styles = StyleSheet.create({
  backdrop: { flex: 1, backgroundColor: colors.backdrop },
  sheet: {
    backgroundColor: colors.surface,
    borderTopLeftRadius: radius.lg + 4,
    borderTopRightRadius: radius.lg + 4,
    borderWidth: stroke.bold,
    borderBottomWidth: 0,
    borderColor: colors.outline,
    overflow: 'hidden',
    paddingHorizontal: space.lg,
    paddingTop: space.sm,
    paddingBottom: space.xxl,
    gap: space.md,
    width: '100%',
    maxWidth: 560,
    alignSelf: 'center',
  },
  sheetMax: { maxHeight: '90%' },
  dockHead: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: space.sm, paddingTop: space.sm, paddingBottom: space.xs, borderBottomWidth: 1, borderBottomColor: colors.line },
  dockTitle: { flex: 1, fontSize: font.base, fontWeight: '800', color: colors.text },
  dockClose: { minHeight: 40, paddingHorizontal: space.md, justifyContent: 'center', borderRadius: 999, borderWidth: 2, borderColor: colors.outline, backgroundColor: colors.card },
  dockCloseText: { fontSize: font.sm, fontWeight: '800', color: colors.text },
  // PC 상세 칸: 시트와 같은 종이·외곽선, 아래가 아닌 옆에 붙는다
  docked: { maxWidth: undefined, borderBottomWidth: stroke.bold, borderRadius: radius.lg + 4, flex: 1, paddingTop: 0 },
  dockedHistory: { gap: space.md, borderTopWidth: stroke.thin, borderTopColor: colors.line, paddingTop: space.md },
  lid: { position: 'absolute', top: 0, left: 0, right: 0, height: 14, borderBottomWidth: stroke.thin, borderBottomColor: colors.outline },
  grip: { alignSelf: 'center', width: 40, height: 5, borderRadius: 3, backgroundColor: colors.outline, opacity: 0.35, marginTop: space.md },
  head: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: space.md },
  name: { fontSize: font.xl + 1, fontWeight: '800', color: colors.text, flex: 1, letterSpacing: -0.4, ...keepAll },
  tag: {
    fontSize: font.xs,
    fontWeight: '700',
    borderRadius: radius.pill,
    paddingHorizontal: space.sm,
    paddingVertical: 2,
    overflow: 'hidden',
    fontVariant: ['tabular-nums'],
  },
  tagPlain: { paddingHorizontal: 0, fontSize: font.sm },
  noDate: { fontSize: font.sm, color: colors.sub },
  warnBox: { backgroundColor: colors.warnSoft, borderRadius: radius.md, padding: space.md, gap: space.xs, borderWidth: stroke.thin, borderColor: colors.warn },
  warnText: { fontSize: font.sm, color: colors.warn, lineHeight: 20 },
  dangerBox: { backgroundColor: colors.dangerSoft, borderRadius: radius.md, padding: space.md, gap: space.xs, borderWidth: stroke.thin, borderColor: colors.danger },
  dangerHead: { fontSize: font.sm, fontWeight: '800', color: colors.danger, lineHeight: 20, ...keepAll },
  dangerText: { fontSize: font.sm, color: colors.text, lineHeight: 20, ...keepAll },
  infoBox: { backgroundColor: colors.soft, borderRadius: radius.md, padding: space.md, gap: space.xs, borderWidth: stroke.thin, borderColor: colors.line },
  infoHead: { fontSize: font.sm, fontWeight: '700', color: colors.text, lineHeight: 20, ...keepAll },
  infoText: { fontSize: font.sm, color: colors.text, lineHeight: 20, ...keepAll },
  meta: { fontSize: font.sm, color: colors.sub },
  reasons: { fontSize: font.sm, color: colors.text, backgroundColor: colors.memo, borderRadius: radius.md, padding: space.md, lineHeight: 20, overflow: 'hidden', ...ink },
  share: { ...pillBase, minHeight: 46, backgroundColor: colors.soft },
  shareText: { fontSize: font.sm, fontWeight: '700', color: colors.primary },
  close: { alignSelf: 'center', paddingVertical: space.sm, paddingHorizontal: space.lg, minHeight: 44, justifyContent: 'center' },
  closeText: { fontSize: font.sm, color: colors.sub },
});
