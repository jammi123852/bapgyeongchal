// QA-01: 남은 음식 '언제 다시 먹을 예정인가요?'(선택) + 보관 방법 안내. 예정은 저장하지 않고(실제 섭취·보관 기록 아님),
// 실제로 넣은 곳은 사용자가 따로 고른다. 안내 계산은 서버(app/services/leftover_plan.py: 식품별 공식 보관 지식 + 공통 정책).
import { useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { LeftoverPlan, PlanAdvice } from '../api';
import { colors, font, pillBase, pillOn, radius, space, stroke } from '../theme';

const PLANS: { value: LeftoverPlan; label: string }[] = [
  { value: 'TODAY', label: '오늘' }, { value: 'TOMORROW', label: '내일' }, { value: 'IN_2', label: '모레' },
  { value: 'IN_3_4', label: '3~4일 뒤' }, { value: 'IN_5_PLUS', label: '5일 이상 뒤' }, { value: 'UNKNOWN', label: '모르겠어요' },
];

export function LeftoverPlanPicker({ load }: { load: (plan: LeftoverPlan) => Promise<PlanAdvice> }) {
  const [plan, setPlan] = useState<LeftoverPlan | null>(null);
  const [advice, setAdvice] = useState<PlanAdvice | null>(null);
  const [err, setErr] = useState<string | null>(null);
  async function pick(p: LeftoverPlan) {
    if (plan === p) { setPlan(null); setAdvice(null); return; }
    setPlan(p); setErr(null);
    try { setAdvice(await load(p)); } catch { setAdvice(null); setErr('안내를 불러오지 못했어요.'); }
  }
  return (
    <View style={{ gap: space.xs }} accessibilityLabel="다시 먹을 예정">
      <Text style={styles.sub}>언제 다시 먹을 예정인가요? (선택 · 기록하지 않고 보관 방법만 안내해요)</Text>
      <View style={styles.row}>
        {PLANS.map((p) => (
          <Pressable key={p.value} accessibilityRole="button" accessibilityState={{ selected: plan === p.value }} onPress={() => pick(p.value)}
            style={[styles.pill, plan === p.value && pillOn]}>
            <Text style={[styles.pillText, plan === p.value && { color: colors.primaryText }]}>{p.label}</Text>
          </Pressable>
        ))}
      </View>
      {err && <Text style={styles.err}>{err}</Text>}
      {advice && (
        <View style={[styles.box, advice.recommend === null && styles.boxWarn]} accessibilityLiveRegion="polite">
          <Text style={styles.text}>{advice.text}</Text>
          {advice.general_note && <Text style={styles.meta}>{advice.general_note}</Text>}
          {advice.fridge_window && <Text style={styles.meta}>근거: {advice.fridge_window.basis}</Text>}
          <Text style={styles.meta}>{advice.notice}</Text>
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  sub: { fontSize: font.sm, color: colors.text, fontWeight: '700' },
  row: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  pill: { ...pillBase, minHeight: 44, justifyContent: 'center' },
  pillText: { fontSize: font.sm, fontWeight: '700', color: colors.text },
  box: { backgroundColor: colors.soft, borderRadius: radius.md, borderWidth: stroke.thin, borderColor: colors.outline, padding: space.sm, gap: 2 },
  boxWarn: { backgroundColor: colors.warnSoft, borderColor: colors.warn },
  text: { fontSize: font.sm, color: colors.text, fontWeight: '700' },
  meta: { fontSize: font.sm, color: colors.sub },
  err: { fontSize: font.sm, color: colors.warn, fontWeight: '700' },
});
