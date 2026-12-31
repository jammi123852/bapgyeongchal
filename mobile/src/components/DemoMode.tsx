// FINAL-1 데모 모드 조각: 화면 맨 위 데모 띠 · 체험 메뉴(기능별 바로가기 · 원인 비교 사례) · 초기화/끝내기 확인.
// 데모 기록은 모두 서버가 만든 가상 기록이고, 화면의 상태·분석은 일반 모드와 같은 서버 기능이 계산한다.
// 디자인은 기존 토큰(theme.ts)·알약 버튼·외곽선을 그대로 쓴다.
import { useState } from 'react';
import { Modal, Pressable, ScrollView, StyleSheet, Text, View, useWindowDimensions } from 'react-native';

import { colors, font, ink, pillBase, pillOn, radius, space, stroke } from '../theme';

export type DemoDest = 'home' | 'cook' | 'symptom' | 'meal' | 'share' | 'stats' | 'add';

// 같은 데모 안에서 화면만 옮기는 바로가기 (기능 동작은 일반 모드와 같음)
export const DEMO_TOURS: { label: string; dest: DemoDest; hint: string }[] = [
  { label: '전체 서비스 둘러보기', dest: 'home', hint: '냉장고 첫 화면' },
  { label: '냉장고·소비기한 관리', dest: 'home', hint: '칸별 재료·기한 스티커·먼저 먹을 것' },
  { label: '보관 위치와 경과 시간', dest: 'home', hint: '보관 점검 · 재료를 누르면 보관 이력' },
  { label: '소비기한 사진 인식', dest: 'add', hint: '예시 사진으로 실제 인식 서버 호출' },
  { label: '레시피·식재료 부분 사용', dest: 'cook', hint: '구매분별 사용량 · 예상 비용' },
  { label: '남은 음식 시계열 역추적', dest: 'meal', hint: '같은 조리분을 두 번 먹은 기록' },
  { label: '식중독 발생 기전 비교', dest: 'symptom', hint: '가상 증상 기록 · 추가 질문' },
  { label: '반복 배탈과 공통 식재료', dest: 'symptom', hint: '같은 계란 구매분이 여러 요리에' },
  { label: '공식 회수 식품', dest: 'home', hint: '실제 공고 + 데모 전용 가상 공고(구분 표시)' },
  { label: '이웃 나눔', dest: 'share', hint: '같은 데모 안의 가상 이웃만 보여요' },
  { label: '기록 요약·성적표', dest: 'stats', hint: '데모 기록에서 계산한 숫자' },
];

// 따로 격리된 데모로 새로 시작하는 원인 비교 사례 (지금 데모는 끝난다)
export const DEMO_CASES: { key: string; label: string }[] = [
  { key: 'mech_rice', label: '볶음밥을 실온에 둔 뒤 다시 먹은 사례' },
  { key: 'mech_soup', label: '고깃국을 끓인 뒤 실온에 오래 둔 사례' },
  { key: 'mech_poultry', label: '닭고기 익힘 상태를 모르는 사례' },
  { key: 'direct', label: '조리하지 않고 바로 먹은 식품 사례' },
  { key: 'sparse', label: '식사 기록이 부족한 사례' },
  { key: 'redflag', label: '위험 신호가 있어 진료 안내가 먼저인 사례' },
  { key: 'full', label: '전체 서비스 체험 데모로 돌아가기' },
];

export function DemoBar({ label, onMenu, onReset, onEnd, busy }: { label: string; onMenu: () => void; onReset: () => void; onEnd: () => void; busy: boolean }) {
  const [confirm, setConfirm] = useState<'reset' | 'end' | null>(null);
  const narrow = useWindowDimensions().width < 640; // 폰: 안내 글을 한 줄 전부 보이게, 버튼은 아랫줄
  return (
    <View style={styles.bar} accessibilityRole="summary" accessibilityLabel={`데모 모드, ${label}. 모든 기록은 가상이에요.`}>
      <View style={[styles.barInner, narrow && styles.barNarrow]}>
        <View style={[styles.row, narrow ? styles.rowFull : styles.rowMain]}>
        <View style={styles.badge}>
          <Text style={styles.badgeText}>데모</Text>
        </View>
        <Text style={styles.barText} numberOfLines={2}>
          {confirm === 'reset'
            ? '이 데모의 변경 내용을 지우고 처음 상태로 돌릴까요?'
            : confirm === 'end'
              ? '데모를 끝내고 내 일반 냉장고로 돌아갈까요?'
              : narrow ? `모든 기록은 가상이에요 · ${label}` : `${label} · 모든 식재료·식사·증상 기록은 가상이에요`}
        </Text>
        </View>
        <View style={[styles.row, narrow && styles.rowEnd]}>
        {confirm ? (
          <>
            <Pressable accessibilityRole="button" disabled={busy} onPress={() => { const c = confirm; setConfirm(null); (c === 'reset' ? onReset : onEnd)(); }} style={[styles.pill, pillOn]}>
              <Text style={[styles.pillText, { color: colors.primaryText }]}>{confirm === 'reset' ? '초기화' : '끝내기'}</Text>
            </Pressable>
            <Pressable accessibilityRole="button" onPress={() => setConfirm(null)} style={styles.pill}>
              <Text style={styles.pillText}>취소</Text>
            </Pressable>
          </>
        ) : (
          <>
            <Pressable accessibilityRole="button" accessibilityLabel="데모 체험 메뉴 열기" disabled={busy} onPress={onMenu} style={[styles.pill, pillOn]}>
              <Text style={[styles.pillText, { color: colors.primaryText }]}>체험 메뉴</Text>
            </Pressable>
            <Pressable accessibilityRole="button" accessibilityLabel="데모 초기화" disabled={busy} onPress={() => setConfirm('reset')} style={styles.pill}>
              <Text style={styles.pillText}>{busy ? '준비 중…' : '초기화'}</Text>
            </Pressable>
            <Pressable accessibilityRole="button" accessibilityLabel="데모 끝내기" disabled={busy} onPress={() => setConfirm('end')} style={styles.pill}>
              <Text style={styles.pillText}>끝내기</Text>
            </Pressable>
          </>
        )}
        </View>
      </View>
    </View>
  );
}

export function DemoMenu({ visible, current, onClose, onGo, onCase }: {
  visible: boolean; current: string | null; onClose: () => void; onGo: (d: DemoDest) => void; onCase: (key: string) => void;
}) {
  return (
    <Modal visible={visible} transparent animationType="fade" onRequestClose={onClose}>
      <View style={styles.center}>
      <Pressable style={styles.backdrop} onPress={onClose} accessibilityLabel="닫기" />
      <View style={styles.sheet} accessibilityViewIsModal>
        <ScrollView style={styles.sheetScroll} contentContainerStyle={{ gap: space.md }}>
          <Text style={styles.title}>체험 메뉴</Text>
          <Text style={styles.meta}>보고 싶은 기능으로 바로 가요.</Text>
          {current === 'full' ? (
            <View style={styles.grid}>
              {DEMO_TOURS.map((t) => (
                <Pressable key={t.label} accessibilityRole="button" accessibilityHint={t.hint} onPress={() => onGo(t.dest)} style={styles.tour}>
                  <Text style={styles.tourTitle}>{t.label}</Text>
                  <Text style={styles.meta}>{t.hint}</Text>
                </Pressable>
              ))}
            </View>
          ) : (
            <Pressable accessibilityRole="button" onPress={() => onGo('symptom')} style={styles.tour}>
              <Text style={styles.tourTitle}>이 사례의 배 아파요 분석 보기</Text>
            </Pressable>
          )}
          <Text style={styles.subTitle}>원인별 비교 사례 (따로 만든 데모)</Text>
          <Text style={styles.meta}>고르면 지금 데모를 끝내고 그 사례만 담은 데모를 새로 만들어요.</Text>
          {DEMO_CASES.filter((c) => c.key !== current).map((c) => (
            <Pressable key={c.key} accessibilityRole="button" onPress={() => onCase(c.key)} style={styles.caseRow}>
              <Text style={styles.tourTitle}>{c.label}</Text>
            </Pressable>
          ))}
          <Pressable accessibilityRole="button" onPress={onClose} style={styles.close}>
            <Text style={styles.pillText}>닫기</Text>
          </Pressable>
        </ScrollView>
      </View>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  bar: { backgroundColor: colors.memo, borderBottomWidth: stroke.thin, borderBottomColor: colors.outline, paddingHorizontal: space.lg, paddingVertical: space.sm },
  barInner: { flexDirection: 'row', alignItems: 'center', gap: space.sm, width: '100%', maxWidth: 1440, alignSelf: 'center' },
  badge: { ...ink, borderRadius: radius.sm, backgroundColor: colors.surface, paddingHorizontal: space.sm, paddingVertical: 2 },
  badgeText: { fontSize: font.xs, fontWeight: '800', color: colors.text },
  barNarrow: { flexDirection: 'column', alignItems: 'stretch', gap: space.xs },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  rowFull: { width: '100%' },
  rowMain: { flex: 1, minWidth: 0 },
  rowEnd: { justifyContent: 'flex-end' },
  barText: { flex: 1, fontSize: font.sm, fontWeight: '600', color: colors.memoInk },
  pill: { ...pillBase, minHeight: 36, paddingHorizontal: space.md },
  pillText: { fontSize: font.sm, fontWeight: '700', color: colors.text },
  backdrop: { position: 'absolute', top: 0, left: 0, right: 0, bottom: 0, backgroundColor: colors.backdrop },
  // 화면 가운데 시트: 화면보다 길면 시트 안에서만 스크롤 (폰에서 아래 항목까지 닿게)
  center: { flex: 1, height: '100%', justifyContent: 'center', alignItems: 'center', padding: space.lg },
  sheetScroll: { flexGrow: 0, flexShrink: 1 },
  sheet: {
    width: '100%', maxWidth: 760, maxHeight: '100%',
    backgroundColor: colors.surface, borderRadius: radius.lg, borderWidth: stroke.bold, borderColor: colors.outline, padding: space.lg,
  },
  title: { fontSize: font.xl, fontWeight: '800', color: colors.text },
  subTitle: { fontSize: font.base, fontWeight: '700', color: colors.text, marginTop: space.sm },
  meta: { fontSize: font.sm, color: colors.sub, lineHeight: 20 },
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  tour: { ...ink, borderRadius: radius.md, padding: space.md, gap: 2, flexGrow: 1, flexBasis: 220, backgroundColor: colors.interior },
  tourTitle: { fontSize: font.sm + 1, fontWeight: '700', color: colors.text },
  caseRow: { ...ink, borderRadius: radius.md, padding: space.md, backgroundColor: colors.surface },
  close: { ...pillBase, alignSelf: 'center', marginTop: space.sm },
});
