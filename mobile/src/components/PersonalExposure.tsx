// M5 '이전 식사와 공통점 확인': 혼자 기록한 사람도 여러 식사·증상 사이의 같은 구매분·같은 종류 재료·같은 조리분·같은 음식 이름을 본다.
// 배 아파요 상세에서 눌렀을 때만 불러온다(기본 흐름 그대로). 원인·확률·안전 판정 문구를 쓰지 않는다.
import { useEffect, useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { EpisodeQuestion, ExposureDetail, ExposureRow, PersonalExposure as PE, api } from '../api';
import { colors, font, ink, pillBase, pillOn, radius, space } from '../theme';
import { Basis } from '../components/Basis';

const ORDER: Record<string, number> = { PURCHASE: 0, BATCH: 1, KIND: 2, DISH: 3 };

function Pill({ label, on, onPress }: { label: string; on?: boolean; onPress: () => void }) {
  return (
    <Pressable accessibilityRole="button" accessibilityState={{ selected: !!on }} onPress={onPress} style={[styles.pill, on && pillOn]}>
      <Text style={[styles.pillText, on && { color: colors.primaryText }]}>{label}</Text>
    </Pressable>
  );
}

// 앞 증상 기록이 있을 때만 한 번 묻는다. 답하지 않아도 된다.
export function EpisodeAsk({ token, symptomId, onAnswered }: { token: string; symptomId: string; onAnswered?: () => void }) {
  const [q, setQ] = useState<EpisodeQuestion | null>(null);
  const [done, setDone] = useState<string | null>(null);
  useEffect(() => { api.episodeQuestion(token, symptomId).then(setQ).catch(() => setQ(null)); }, [token, symptomId]);
  if (!q || (!q.ask && !done)) return null;
  const prev = q.previous[q.previous.length - 1]?.id;
  return (
    <View style={styles.ask} accessibilityLabel="이전 증상과의 관계">
      <Text style={styles.sub}>{q.question} (선택)</Text>
      {q.previous.length > 0 && <Text style={styles.meta}>앞선 증상 기록: {q.previous.map((p) => p.onset).join(', ')}</Text>}
      <View style={styles.row}>
        {q.options.map(([v, l]) => (
          <Pill key={v} label={l} on={done === v} onPress={async () => {
            await api.answerEpisode(token, symptomId, v, ['CONTINUING', 'RECURRED', 'WORSENED', 'IMPROVED'].includes(v) ? prev : undefined).catch(() => undefined);
            setDone(v); onAnswered?.();
          }} />
        ))}
      </View>
      <Text style={styles.meta}>{done ? '기록했어요.' : q.note}</Text>
    </View>
  );
}

function Detail({ token, row }: { token: string; row: ExposureRow }) {
  const [d, setD] = useState<ExposureDetail | null>(null);
  useEffect(() => { api.exposureDetail(token, row.level, row.key).then(setD).catch(() => setD(null)); }, [token, row.level, row.key]);
  if (!d) return <Text style={styles.meta}>불러오는 중…</Text>;
  return (
    <View style={{ gap: space.xs }}>
      {d.purchase && (
        <View style={styles.box}>
          <Text style={styles.sub}>구매 기록</Text>
          <Text style={styles.meta}>{d.purchase.purchased} · 처음 {d.purchase.quantity} · 남은 양 {d.purchase.remaining}{d.purchase.lot ? ` · 제조번호 ${d.purchase.lot}` : ''}</Text>
          {d.purchase.uses.map((u, i) => <Text key={i} style={styles.meta}>{u.at} 사용 {u.amount}{u.from_recipe ? ' (레시피 양 확인)' : ''}</Text>)}
        </View>
      )}
      {d.timeline.map((t) => (
        <View key={t.key} style={styles.box}>
          <Text style={styles.name}>{t.name} · {t.eaten}{t.leftover ? ' · 남은 음식 다시 먹음' : ''}</Text>
          <Text style={styles.meta}>근거: {t.basis.join(', ')}{t.cook ? ` · 요리 마친 때 ${t.cook.done}` : ''}</Text>
          {t.storage && t.storage.length > 0 && <Text style={styles.meta}>보관 이력: {t.storage.join(' → ')}</Text>}
          <Text style={styles.meta}>식후 상태: {t.checks.length ? t.checks.map((c) => `${c.observed} ${c.state}`).join(', ') : '기록 없음(괜찮았다는 뜻 아님)'}</Text>
          <Text style={styles.meta}>시간상 비교 가능한 증상 사건: {t.episodes.length ? t.episodes.map((e) => `${e.onset}${e.status === 'UNCERTAIN' ? '(관계 미확인)' : ''}`).join(', ') : '없음'}</Text>
        </View>
      ))}
      <Text style={styles.meta}>확인되지 않은 것: {d.unknown.join(' · ')}</Text>
      <Text style={styles.meta}>{d.evidence}</Text>
    </View>
  );
}

function Row({ token, r }: { token: string; r: ExposureRow }) {
  const [open, setOpen] = useState(false);
  const unc = r.checks.uncomfortable + r.checks.mixed;
  return (
    <View style={styles.item}>
      <Pressable accessibilityRole="button" onPress={() => setOpen(!open)} style={{ minHeight: 44, justifyContent: 'center', gap: 2 }}>
        <Text style={styles.tag}>{r.level_label}</Text>
        <Text style={styles.name}>{r.headline} {open ? '▲' : '▼'}</Text>
        <Text style={styles.meta}>{r.name} · 연결된 음식: {r.dish_names.join(', ')}</Text>
        <Text style={styles.meta}>실제 사용·섭취 확인 {r.exposures}건 · 증상 사건 확인 {r.episodes_confirmed}건{r.episodes_uncertain ? ` · 관계 미확인 ${r.episodes_uncertain}건` : ''}</Text>
        <Text style={styles.meta}>식후 불편함 {unc} · 괜찮았다 {r.checks.ok} · 상태 미기록 {r.checks.no_record}{r.uncertain_links ? ` · 재료 연결 불확실 ${r.uncertain_links}` : ''}</Text>
        {(r.level === 'KIND' || r.level === 'PURCHASE') && r.related.total > 0 && (
          <Text style={styles.meta}>증상과 시간상 비교 가능한 식사 {r.related.total}건 중 실제 사용 확인 {r.related.present}건{r.related.unknown ? ` · 재료 기록 없음 ${r.related.unknown}건` : ''}</Text>
        )}
        {r.frequent_note && <Text style={styles.note}>{r.frequent_note}</Text>}
      </Pressable>
      {open && <Detail token={token} row={r} />}
    </View>
  );
}

export function PersonalExposure({ token }: { token: string }) {
  const [open, setOpen] = useState(false);
  const [d, setD] = useState<PE | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [lv, setLv] = useState<string>('ALL');
  useEffect(() => {
    if (open && !d) api.personalExposure(token).then(setD).catch(() => setErr('불러오지 못했어요. 위의 결과는 그대로 볼 수 있어요.'));
  }, [open, d, token]);
  const rows = (d?.common ?? []).filter((r) => lv === 'ALL' || r.level === lv).sort((a, b) => ORDER[a.level] - ORDER[b.level]);
  return (
    <View style={styles.card} accessibilityLabel="이전 식사와 공통점 확인">
      <Pressable accessibilityRole="button" onPress={() => setOpen(!open)} style={{ minHeight: 44, justifyContent: 'center' }}>
        <Text style={styles.title}>이전 식사와 공통점 확인 {open ? '▲' : '▼'}</Text>
      </Pressable>
      {open && err && <Text style={styles.meta}>{err}</Text>}
      {open && d && (
        <View style={{ gap: space.sm }}>
          <Text style={styles.meta}>
            최근 {d.days}일 먹은 기록 {d.intakes}건(재료 기록 {d.intakes_with_ingredients}건) · 증상 기록 {d.episode_counts.records}건 → 독립 사건 확인 {d.episode_counts.confirmed}건
            {d.episode_counts.uncertain ? ` · 앞 증상과 관계 미확인 ${d.episode_counts.uncertain}건` : ''}{d.episode_counts.continuation_records ? ` · 이어지는 기록 ${d.episode_counts.continuation_records}건` : ''}
          </Text>
          <View style={styles.row}>
            {[['ALL', '전체'], ['PURCHASE', '같은 구매분'], ['KIND', '같은 종류 재료'], ['BATCH', '같은 조리분'], ['DISH', '같은 음식 이름']].map(([v, l]) => (
              <Pill key={v} label={l} on={lv === v} onPress={() => setLv(v)} />
            ))}
          </View>
          {rows.length === 0 && <Text style={styles.meta}>여러 식사에 반복해 나타난 {lv === 'ALL' ? '음식·재료' : '항목'}이 아직 없어요. 재료가 기록되지 않은 식사는 비교하지 못해요.</Text>}
          {rows.map((r) => <Row key={`${r.level}:${r.key}`} token={token} r={r} />)}
          {d.indirect.length > 0 && (
            <View style={styles.box}>
              <Text style={styles.sub}>간접 접촉 기록(먹은 횟수에 넣지 않음)</Text>
              {d.indirect.map((x, i) => <Text key={i} style={styles.meta}>{x.source} → {x.tool} → {x.target}: {x.text}</Text>)}
            </View>
          )}
          <Basis items={[d.range_basis, ...d.limits, d.notice]} />
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  card: { backgroundColor: colors.card, borderRadius: radius.md, padding: space.md, gap: space.sm, ...ink },
  ask: { backgroundColor: colors.soft, borderRadius: radius.md, padding: space.sm, gap: space.xs },
  title: { fontSize: font.base, fontWeight: '800', color: colors.text },
  sub: { fontSize: font.sm, fontWeight: '700', color: colors.text },
  name: { fontSize: font.base, fontWeight: '700', color: colors.text },
  tag: { fontSize: font.sm, fontWeight: '800', color: colors.primary },
  meta: { fontSize: font.sm, color: colors.sub, lineHeight: 20 },
  note: { fontSize: font.sm, color: colors.text, backgroundColor: colors.soft, padding: space.xs, borderRadius: radius.sm },
  notice: { fontSize: font.sm, color: colors.text, lineHeight: 20 },
  item: { borderTopWidth: 1, borderTopColor: colors.line, paddingTop: space.xs, gap: space.xs },
  box: { backgroundColor: colors.surface, borderRadius: radius.sm, padding: space.xs, gap: 2 },
  row: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  pill: { ...pillBase, minHeight: 44, justifyContent: 'center' },
  pillText: { fontSize: font.sm, fontWeight: '700', color: colors.text },
});
