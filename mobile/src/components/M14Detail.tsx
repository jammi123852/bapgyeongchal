// 배 아파요 '더 자세히 확인하기'(M1.4): 식사마다 보관 이력 비교 · 같은 음식 기록 · 식후 상태 · 증상과의 관계 구분.
// 메인 결과와 따로, 펼쳤을 때만 불러온다. 원인·안전·확률을 말하지 않는다.
import { useEffect, useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { M14Detail as Detail, M14Item, api } from '../api';
import { colors, font, ink, radius, space } from '../theme';
import { ContactPanel } from './ContactPanel';
import { EpisodeAsk, PersonalExposure } from './PersonalExposure';
import { MechanismPanel, RepeatPanel } from './StoragePanels';
import { RepeatView } from './PostMealCheck';
import { RecallPanel } from './RecallPanel';
import { SHARED_MEAL_ENABLED } from '../features';
import { SharedMealPanel } from './SharedMealPanel';
import { SummarySheet } from './SummarySheet';
import { Basis } from '../components/Basis';

const TONE: Record<string, string> = { COMPARABLE: '비교 가능', OUTSIDE: '권고와 차이 있음', INSUFFICIENT: '정보 부족', UNKNOWN_STORAGE: '보관 상태 모름', NOT_APPLICABLE: '해당 없음' };

function Item({ it }: { it: M14Item }) {
  const [open, setOpen] = useState(false);
  return (
    <View style={styles.item}>
      <Pressable accessibilityRole="button" onPress={() => setOpen(!open)} style={{ minHeight: 44, justifyContent: 'center' }}>
        <Text style={styles.name}>{it.name} · {it.eaten} {open ? '▲' : '▼'}</Text>
        <Text style={styles.meta}>{it.relation_label}{it.storage ? ` · 보관: ${TONE[it.storage.category] ?? it.storage.label}` : ''}</Text>
      </Pressable>
      {open && (
        <View style={{ gap: space.xs }}>
          {it.storage && (
            <View style={{ gap: 2 }}>
              <Text style={styles.sub}>최초 조리와 보관 이력 · {it.storage.label}</Text>
              {it.storage.timeline.map((t, i) => <Text key={i} style={styles.meta}>{t}</Text>)}
              {it.storage.checks.map((c, i) => <Text key={`c${i}`} style={styles.note}>{c.text}</Text>)}
              {it.storage.missing.length > 0 && <Text style={styles.meta}>모르는 것: {it.storage.missing.join(', ')}</Text>}
              {[...new Map(it.storage.sources.map((s) => [s.url, s])).values()].map((s) => (
                <Text key={s.url} style={styles.meta}>출처: {s.org} 「{s.title}」 {s.date}</Text>
              ))}
            </View>
          )}
          <Text style={styles.sub}>같은 음식·재료 기록</Text>
          <Text style={styles.meta}>{it.repeat_brief}</Text>
          <RepeatView r={it.repeat} />
          <Text style={styles.sub}>식후 상태 기록</Text>
          {it.checks.length === 0 ? <Text style={styles.meta}>남긴 식후 상태 없음(괜찮았다는 뜻 아님)</Text>
            : it.checks.map((c, i) => <Text key={i} style={styles.meta}>{c.observed} {c.label}{c.after_hours != null ? ` (먹고 약 ${c.after_hours}시간 뒤)` : ''}</Text>)}
        </View>
      )}
    </View>
  );
}

export function M14Detail({ token, symptomId }: { token: string; symptomId: string }) {
  const [d, setD] = useState<Detail | null>(null);
  const [more, setMore] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    api.symptomM14(token, symptomId).then(setD).catch(() => setErr('상세 기록을 불러오지 못했어요. 위의 결과는 그대로 볼 수 있어요.'));
  }, [token, symptomId]);
  if (err) return <Text style={styles.meta}>{err}</Text>;
  if (!d) return null;
  return (
    <View style={styles.card} accessibilityLabel="식사별 상세 기록">
      <Text style={styles.title}>식사별 상세 기록</Text>
      <EpisodeAsk token={token} symptomId={symptomId} />
      <Text style={styles.meta}>증상 시작 기준 {d.range.onset}({d.range.onset_basis}) · {d.range.near.label} {d.range.near.from}~{d.range.near.to} · {d.range.far.label} {d.range.far.from}~{d.range.far.to}</Text>
      {d.items.length === 0 && <Text style={styles.meta}>이 기간에 먹은 기록이 없어요.</Text>}
      {d.items.map((it) => <Item key={it.key} it={it} />)}
      {d.time_unknown.length > 0 && <Text style={styles.meta}>먹은 때를 모르는 기록: {d.time_unknown.map((u) => u.name).join(', ')}</Text>}
      <Basis items={[d.scope_note, d.notice]} />
      {/* M5: 혼자서도 쓰는 이전 식사와의 공통점(같은 구매분·종류·조리분) — 눌렀을 때만 */}
      <PersonalExposure token={token} />
      {/* M6: 원인별 발생 조건 비교 · 반복 배탈 — 눌렀을 때만 */}
      <MechanismPanel token={token} symptomId={symptomId} />
      <RepeatPanel token={token} symptomId={symptomId} />
      {/* M2·M3·M4: 원할 때만 펼쳐 보는 상세 확인 */}
      <Pressable accessibilityRole="button" onPress={() => setMore(!more)} style={{ minHeight: 44, justifyContent: 'center' }}>
        <Text style={styles.sub}>{SHARED_MEAL_ENABLED ? (more ? '함께 먹은 사람·조리도구·회수 정보·요약 닫기 ▲' : '함께 먹은 사람·조리도구·회수 정보·요약 보기 ▼') : (more ? '조리도구·회수 정보·요약 닫기 ▲' : '조리도구·회수 정보·요약 보기 ▼')}</Text>
      </Pressable>
      {more && (
        <View style={{ gap: space.sm }}>
          {SHARED_MEAL_ENABLED && <SharedMealPanel token={token} />}
          <ContactPanel token={token} symptomId={symptomId} />
          <RecallPanel token={token} symptomId={symptomId} />
          <SummarySheet token={token} symptomId={symptomId} />
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  card: { backgroundColor: colors.card, borderRadius: radius.md, padding: space.md, gap: space.sm, ...ink },
  title: { fontSize: font.base, fontWeight: '800', color: colors.text },
  sub: { fontSize: font.sm, fontWeight: '700', color: colors.text },
  name: { fontSize: font.base, fontWeight: '700', color: colors.text },
  meta: { fontSize: font.sm, color: colors.sub, lineHeight: 20 },
  note: { fontSize: font.sm, color: colors.text, backgroundColor: colors.soft, padding: space.xs, borderRadius: radius.sm },
  notice: { fontSize: font.sm, color: colors.text, lineHeight: 20 },
  item: { borderTopWidth: 1, borderTopColor: colors.line, paddingTop: space.xs, gap: space.xs },
});
