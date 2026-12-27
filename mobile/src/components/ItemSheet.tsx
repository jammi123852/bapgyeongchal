// 냉장고 칸의 재료를 누르면 아래에서 올라오는 시트: 이름·기한·남은 양 + 원탭 처리(먹음 / 일부 / 버림 / 기한 지남).
import { Modal, Pressable, StyleSheet, Text, View } from 'react-native';

import type { ActionType, FoodWarning, InventoryItem } from '../api';
import { daysLeft, formatMonthDay } from '../dates';
import { colors, font, ink, pillBase, radius, space, stroke } from '../theme';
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

export function ItemSheet({ item, busy, warnings = [], reasons, onClose, onAction, onShare }: Props) {
  return (
    <Modal visible={item !== null} transparent animationType="slide" onRequestClose={onClose}>
      <Pressable style={styles.backdrop} onPress={onClose} accessibilityLabel="닫기" />
      {item && (
        <View style={styles.sheet} accessibilityViewIsModal>
          {/* 용기 뚜껑 색 띠: 냉장고 칸의 뚜껑과 같은 기한 색 */}
          <View style={[styles.lid, { backgroundColor: sticker(item.expiry_date)?.lid ?? colors.lidNone }]} accessible={false} />
          <View style={styles.grip} />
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
          <Pressable accessibilityRole="button" onPress={onClose} style={styles.close}>
            <Text style={styles.closeText}>닫기</Text>
          </Pressable>
        </View>
      )}
    </Modal>
  );
}

const styles = StyleSheet.create({
  backdrop: { flex: 1, backgroundColor: 'rgba(29,36,32,0.35)' },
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
  lid: { position: 'absolute', top: 0, left: 0, right: 0, height: 14, borderBottomWidth: stroke.thin, borderBottomColor: colors.outline },
  grip: { alignSelf: 'center', width: 40, height: 5, borderRadius: 3, backgroundColor: colors.outline, opacity: 0.35, marginTop: space.md },
  head: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: space.md },
  name: { fontSize: font.xl + 1, fontWeight: '800', color: colors.text, flex: 1, letterSpacing: -0.4 },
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
  meta: { fontSize: font.sm, color: colors.sub },
  reasons: { fontSize: font.sm, color: colors.text, backgroundColor: colors.memo, borderRadius: radius.md, padding: space.md, lineHeight: 20, overflow: 'hidden', ...ink },
  share: { ...pillBase, minHeight: 46, backgroundColor: colors.soft },
  shareText: { fontSize: font.sm, fontWeight: '700', color: colors.primary },
  close: { alignSelf: 'center', paddingVertical: space.sm, paddingHorizontal: space.lg, minHeight: 44, justifyContent: 'center' },
  closeText: { fontSize: font.sm, color: colors.sub },
});
