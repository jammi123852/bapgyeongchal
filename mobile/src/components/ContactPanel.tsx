// 조리도구 접촉 확인(M3): 배 아파요 상세에서만, 원할 때 답한다(위험 신호가 있어도 답하지 않아도 된다).
// '사용했어요'를 고른 경우에만 순서·세척을 더 묻는다. 확인된 연결 / 확인이 필요한 가능 경로 / 세척했다고 답함 / 연결 아님을 구분한다.
import { useCallback, useEffect, useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { ApiError, ContactView, api } from '../api';
import { colors, font, ink, pillBase, pillOn, radius, space } from '../theme';
import { Basis } from '../components/Basis';

function Pill({ label, on, onPress }: { label: string; on?: boolean; onPress: () => void }) {
  return (
    <Pressable accessibilityRole="button" accessibilityState={{ selected: !!on }} onPress={onPress} style={[styles.pill, on && pillOn]}>
      <Text style={[styles.pillText, on && { color: colors.primaryText }]}>{label}</Text>
    </Pressable>
  );
}

export function ContactPanel({ token, symptomId }: { token: string; symptomId: string }) {
  const [d, setD] = useState<ContactView | null>(null);
  const [follow, setFollow] = useState<number | null>(null);
  const [order, setOrder] = useState<string | null>(null);
  const [washed, setWashed] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [showSrc, setShowSrc] = useState(false);
  const load = useCallback(() => { api.contacts(token, symptomId).then(setD).catch(() => setErr('불러오지 못했어요.')); }, [token, symptomId]);
  useEffect(load, [load]);
  if (err) return <Text style={styles.meta}>{err}</Text>;
  if (!d || (d.pairs.length === 0 && d.paths.length === 0)) return null;
  const send = async (i: number, contact: string, extra: Record<string, string | null> = {}) => {
    const p = d.pairs[i];
    try {
      await api.answerContact(token, symptomId, { source_name: p.source.name, source_unit_id: p.source.unit_id, source_cook_ref: p.source.cook_ref,
        target_name: p.target.name, target_cook_ref: p.target.cook_ref, tool: p.tool, contact, ...extra });
      setFollow(null); setOrder(null); setWashed(null); load();
    } catch (e) { setErr(e instanceof ApiError ? e.message : '저장하지 못했어요.'); }
  };
  return (
    <View style={styles.card} accessibilityLabel="조리도구 접촉 확인">
      <Text style={styles.title}>조리도구 확인 (선택)</Text>
      {d.pairs.slice(0, 3).map((p, i) => (
        <View key={`${p.source.name}-${p.target.name}`} style={styles.item}>
          <Text style={styles.body}>{p.question}</Text>
          <Text style={styles.meta}>{p.source.dish} · {p.target.dish}</Text>
          {follow === i ? (
            <View style={{ gap: space.xs }}>
              <Text style={styles.sub}>어느 쪽을 먼저 손질했나요?</Text>
              <View style={styles.row}>
                {[['SOURCE_FIRST', `${p.source.name} 먼저`], ['TARGET_FIRST', `${p.target.name} 먼저`], ['DK', '모르겠어요']].map(([v, l]) => <Pill key={v} label={l} on={order === v} onPress={() => setOrder(v)} />)}
              </View>
              <Text style={styles.sub}>사이에 도마를 씻었나요?</Text>
              <View style={styles.row}>
                {[['WASHED', '씻었어요'], ['NOT_WASHED', '안 씻었어요'], ['DK', '모르겠어요']].map(([v, l]) => <Pill key={v} label={l} on={washed === v} onPress={() => setWashed(v)} />)}
              </View>
              <Pill label="저장" onPress={() => send(i, 'CONFIRMED', { use_order: order, washed })} />
            </View>
          ) : (
            <View style={styles.row}>
              <Pill label="사용했어요" onPress={() => setFollow(i)} />
              <Pill label="따로 사용했어요" onPress={() => send(i, 'SEPARATE')} />
              <Pill label="기억나지 않아요" onPress={() => send(i, 'DK')} />
            </View>
          )}
        </View>
      ))}
      {d.paths.map((p) => (
        <View key={p.id} style={styles.item}>
          <Text style={styles.name}>[{p.state_label}] {p.chain.join(' → ')}</Text>
          <Text style={styles.meta}>{p.text}</Text>
        </View>
      ))}
      <Pressable accessibilityRole="button" onPress={() => setShowSrc(!showSrc)} style={{ minHeight: 44, justifyContent: 'center' }}>
        <Text style={styles.link}>{showSrc ? '공식 예방 권고 닫기' : '공식 예방 권고 보기'}</Text>
      </Pressable>
      {showSrc && d.sources.map((s, i) => <Text key={i} style={styles.meta}>{s.org} 「{s.title}」 {s.date}: “{s.quote}”</Text>)}
      <Basis items={[d.notice]} />
    </View>
  );
}

const styles = StyleSheet.create({
  card: { backgroundColor: colors.card, borderRadius: radius.md, padding: space.md, gap: space.sm, ...ink },
  title: { fontSize: font.base, fontWeight: '800', color: colors.text },
  sub: { fontSize: font.sm, fontWeight: '700', color: colors.text },
  name: { fontSize: font.sm, fontWeight: '700', color: colors.text, lineHeight: 20 },
  body: { fontSize: font.sm, color: colors.text, lineHeight: 20 },
  meta: { fontSize: font.sm, color: colors.sub, lineHeight: 20 },
  notice: { fontSize: font.sm, color: colors.text, lineHeight: 20 },
  link: { fontSize: font.sm, color: colors.primary, fontWeight: '700' },
  item: { borderTopWidth: 1, borderTopColor: colors.line, paddingTop: space.xs, gap: space.xs },
  row: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  pill: { ...pillBase, minHeight: 44, justifyContent: 'center' },
  pillText: { fontSize: font.sm, fontWeight: '700', color: colors.text },
});
