// EXP-RECOVERY-02: 배 아파요 결과 아래 '지금 몸 상태와 식사' 영역.
// 빠른 상태 버튼 5개(긴 설문 없음) + 선택 세부 → 상태별 식사 안내(집에서 만들기 · 사서 먹기 · 배달 메뉴 찾기).
// 위험 신호 안내는 이 영역의 맨 위, 추천은 기록을 만들지 않는다(실제로 먹었으면 '먹은 것'에 직접 기록).
import { useCallback, useEffect, useState } from 'react';
import { Linking, Pressable, StyleSheet, Text, View } from 'react-native';

import { ApiError, MealGuide, ObservationList, api } from '../api';
import { colors, font, pillBase, radius, space, stroke } from '../theme';

const QUICK: [string, string][] = [['WORSE', '더 심해졌어요'], ['SAME', '비슷해요'], ['BETTER', '조금 나아졌어요'], ['RECOVERED', '괜찮아졌어요'], ['AGAIN', '다시 아파요']];
const FLAGS: [string, string][] = [['BLOODY_STOOL', '피 섞인 변'], ['HIGH_FEVER', '고열'], ['SEVERE_PAIN', '심한 복통'], ['DEHYDRATION', '소변이 줄고 어지러움'], ['NEURO', '시야 흐림·말하기 어려움']];
type Tri = boolean | null;

function YesNo({ label, value, onChange }: { label: string; value: Tri; onChange: (v: Tri) => void }) {
  return (
    <View style={styles.yn}>
      <Text style={styles.meta}>{label}</Text>
      {([[true, '네'], [false, '아니요']] as [boolean, string][]).map(([v, t]) => (
        <Pressable key={t} accessibilityRole="radio" accessibilityState={{ checked: value === v }} onPress={() => onChange(value === v ? null : v)}
          style={[styles.chip, value === v && styles.chipOn]}>
          <Text style={[styles.chipText, value === v && styles.chipTextOn]}>{value === v ? '✓ ' : ''}{t}</Text>
        </Pressable>
      ))}
    </View>
  );
}

export function RecoveryGuide({ token, symptomId }: { token: string; symptomId: string }) {
  const [g, setG] = useState<MealGuide | null>(null);
  const [obs, setObs] = useState<ObservationList | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [more, setMore] = useState(false);
  const [busy, setBusy] = useState(false);
  const [det, setDet] = useState<{ appetite: Tri; can_drink: Tri; diarrhea: Tri; vomiting: Tri; can_cook: Tri }>({ appetite: null, can_drink: null, diarrhea: null, vomiting: null, can_cook: null });
  const [flags, setFlags] = useState<string[] | null>(null);
  const [medical, setMedical] = useState(false);
  const [copied, setCopied] = useState<string | null>(null);

  const load = useCallback(() => {
    Promise.all([api.mealGuide(token, symptomId), api.observations(token, symptomId)])
      .then(([a, b]) => { setG(a); setObs(b); setErr(null); })
      .catch((e) => setErr(e instanceof ApiError ? e.message : '식사 안내를 불러오지 못했어요'));
  }, [token, symptomId]);
  useEffect(() => { load(); }, [load]);

  const send = (quick: string) => {
    if (busy) return;
    setBusy(true);
    const body: Record<string, unknown> = { quick, ...Object.fromEntries(Object.entries(det).filter(([, v]) => v !== null)) };
    if (flags !== null) body.red_check = flags;
    if (medical) body.medical_checked = true;
    api.addObservation(token, symptomId, body).then(load).catch((e) => setErr(e instanceof ApiError ? e.message : '저장하지 못했어요'))
      .finally(() => setBusy(false));
  };
  const copy = (t: string) => {
    const nav = (globalThis as { navigator?: { clipboard?: { writeText: (s: string) => Promise<void> } } }).navigator;
    if (nav?.clipboard) nav.clipboard.writeText(t).then(() => setCopied(t)).catch(() => setCopied(null));
    else setCopied(t);
  };

  return (
    <View style={styles.wrap} accessibilityLabel="지금 몸 상태와 식사">
      {g && (g.flags_now.length > 0 || g.state === 'G_PAST' || g.state === 'D') && (
        <View style={[styles.card, styles.flag]} accessibilityLabel="식사보다 먼저">
          <Text style={styles.title}>식사보다 먼저 확인해 주세요</Text>
          {g.guidance.map((t) => <Text key={t} style={styles.body}>• {t}</Text>)}
          {g.flags_now.length > 0 && <Text style={styles.body}>지금 기록된 위험 신호: {g.flags_now.join(', ')}</Text>}
          {g.flags_past.length > 0 && <Text style={styles.meta}>이전에 기록한 위험 신호: {g.flags_past.join(', ')}</Text>}
        </View>
      )}

      <View style={styles.card} accessibilityLabel="지금 상태 기록">
        <Text style={styles.title}>지금은 어떠세요?</Text>
        <View style={styles.row}>
          {QUICK.map(([k, t]) => (
            <Pressable key={k} accessibilityRole="button" disabled={busy} onPress={() => send(k)} style={styles.pill}>
              <Text style={styles.pillText}>{t}</Text>
            </Pressable>
          ))}
        </View>
        <Pressable accessibilityRole="button" accessibilityState={{ expanded: more }} onPress={() => setMore(!more)}>
          <Text style={styles.link}>자세히 기록하기(선택) {more ? '▲' : '▼'}</Text>
        </Pressable>
        {more && (
          <View style={{ gap: space.xs }}>
            <YesNo label="먹고 싶은 마음이 있나요" value={det.appetite} onChange={(v) => setDet({ ...det, appetite: v })} />
            <YesNo label="물을 마시고 넘길 수 있나요" value={det.can_drink} onChange={(v) => setDet({ ...det, can_drink: v })} />
            <YesNo label="지금 설사가 있나요" value={det.diarrhea} onChange={(v) => setDet({ ...det, diarrhea: v })} />
            <YesNo label="지금 토하나요" value={det.vomiting} onChange={(v) => setDet({ ...det, vomiting: v })} />
            <YesNo label="요리할 수 있나요" value={det.can_cook} onChange={(v) => setDet({ ...det, can_cook: v })} />
            <Text style={styles.meta}>위험 신호 다시 확인(고른 것만 '지금 있음', '없어요'를 누르면 이번에 확인한 것으로 저장)</Text>
            <View style={styles.row}>
              {FLAGS.map(([k, t]) => {
                const on = (flags ?? []).includes(k);
                return (
                  <Pressable key={k} accessibilityRole="checkbox" accessibilityState={{ checked: on }}
                    onPress={() => setFlags(on ? (flags ?? []).filter((x) => x !== k) : [...(flags ?? []), k])} style={[styles.chip, on && styles.chipOn]}>
                    <Text style={[styles.chipText, on && styles.chipTextOn]}>{on ? '✓ ' : ''}{t}</Text>
                  </Pressable>
                );
              })}
              <Pressable accessibilityRole="checkbox" accessibilityState={{ checked: flags !== null && flags.length === 0 }} onPress={() => setFlags([])}
                style={[styles.chip, flags !== null && flags.length === 0 && styles.chipOn]}>
                <Text style={[styles.chipText, flags !== null && flags.length === 0 && styles.chipTextOn]}>{flags !== null && flags.length === 0 ? '✓ ' : ''}없어요</Text>
              </Pressable>
            </View>
            <Pressable accessibilityRole="checkbox" accessibilityState={{ checked: medical }} onPress={() => setMedical(!medical)} style={[styles.chip, medical && styles.chipOn]}>
              <Text style={[styles.chipText, medical && styles.chipTextOn]}>{medical ? '✓ ' : ''}의료진에게 확인받았어요</Text>
            </Pressable>
            <Text style={styles.meta}>위 항목을 고른 뒤 맨 위 상태 버튼을 누르면 함께 저장돼요. 고르지 않은 항목은 '모름'으로 남아요.</Text>
          </View>
        )}
        {obs && obs.items.length > 0 && (
          <Text style={styles.meta}>최근 기록: {obs.items.slice(-3).map((o) => `${o.observed_at} ${o.quick_ko ?? '세부 기록'}`).join(' · ')}{obs.recurred ? ' · 회복 뒤 다시 아파요(별도 사건으로 봐요)' : ''}</Text>
        )}
        {obs && obs.symptoms.DIARRHEA?.observed_span_h != null && (
          <Text style={styles.meta}>설사는 {obs.symptoms.DIARRHEA.first_seen}부터 기록됐어요(기록된 기간 {obs.symptoms.DIARRHEA.observed_span_h}시간). {obs.note}</Text>
        )}
      </View>

      {err && <Text style={styles.warn}>{err}</Text>}
      {g && g.state !== 'G' && (
        <View style={styles.card} accessibilityLabel="지금 상태에 맞는 식사">
          <Text style={styles.title}>지금 상태에 맞는 식사 · {g.state_ko}</Text>
          {g.audience_note ? <Text style={styles.meta}>{g.audience_note}</Text> : null}
          {g.state !== 'G_PAST' && g.state !== 'D' && g.guidance.map((t) => <Text key={t} style={styles.body}>• {t}</Text>)}
          {g.fluids && <Text style={styles.body}>수분: {g.fluids}</Text>}
          {g.reason ? <Text style={styles.meta}>{g.reason}</Text> : null}
          {g.pool ? <Text style={styles.meta}>{g.pool.why}</Text> : null}

          {(g.home.length > 0 || g.home_empty_reason) && <Text style={styles.sub}>집에서 만들기</Text>}
          {g.home.map((h) => (
            <View key={h.recipe_id} style={styles.item}>
              <Text style={styles.body}>{h.name}{h.fully_owned ? '' : ' · 재료 더 필요'}</Text>
              <Text style={styles.meta}>쓸 구매분: {h.uses.map((u) => u.name).join(', ')}{h.missing.length ? ` · 더 필요: ${h.missing.join(', ')}` : ''}</Text>
            </View>
          ))}
          {g.home.length === 0 && g.home_empty_reason ? <Text style={styles.meta}>{g.home_empty_reason}</Text> : null}

          {g.external.length > 0 && <Text style={styles.sub}>사서 먹기 · 배달 메뉴 찾기</Text>}
          {g.external.map((x) => (
            <View key={x.name} style={styles.item}>
              <Text style={styles.body}>{x.name}</Text>
              <View style={styles.row}>
                <Pressable accessibilityRole="link" onPress={() => Linking.openURL(x.map_url)} style={styles.chip}><Text style={styles.chipText}>지도에서 찾기</Text></Pressable>
                {x.routes.includes('DELIVERY') && (
                  <Pressable accessibilityRole="button" onPress={() => copy(x.search)} style={styles.chip}>
                    <Text style={styles.chipText}>{copied === x.search ? '✓ 복사했어요' : '배달앱 검색어 복사'}</Text>
                  </Pressable>
                )}
              </View>
              <Text style={styles.meta}>{x.check}</Text>
            </View>
          ))}
          {g.external.length > 0 && <Text style={styles.meta}>{g.external[0].not_shown}</Text>}

          {g.excluded_units.length > 0 && (
            <Text style={styles.meta}>추천에서 뺀 구매분: {g.excluded_units.map((u) => `${u.name}(${u.why})`).join(' · ')}</Text>
          )}
          {(g.check_separately_units ?? []).length > 0 && (
            <Text style={styles.meta}>따로 확인할 재료: {(g.check_separately_units ?? []).map((u) => u.name).join(', ')} — 이 재료로 만든 음식에서 조리 후 보관 문제가 확인됐어요. 남은 재료는 보관 상태와 소비기한을 확인하세요.</Text>
          )}
          {g.kept_time_related_units.length > 0 && (
            <Text style={styles.meta}>시간상 관련될 수 있지만 근거가 부족해 빼지 않은 구매분: {g.kept_time_related_units.map((u) => u.name).join(', ')}</Text>
          )}
          <Text style={styles.meta}>{g.notice}</Text>
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { gap: space.sm },
  card: { backgroundColor: colors.noteBg, borderRadius: radius.md, padding: space.md, borderWidth: stroke.thin, borderColor: colors.outline, gap: space.sm },
  flag: { borderColor: colors.danger, backgroundColor: colors.dangerSoft },
  title: { fontSize: 15, fontWeight: '700', color: colors.text },
  sub: { fontSize: font.sm, fontWeight: '800', color: colors.text, marginTop: space.xs },
  body: { fontSize: font.sm, color: colors.text, lineHeight: 21 },
  meta: { fontSize: font.sm, color: colors.sub, lineHeight: 20 },
  link: { fontSize: font.sm, fontWeight: '700', color: colors.primary },
  warn: { fontSize: font.sm, color: colors.danger },
  row: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  yn: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: space.sm },
  item: { gap: 2, paddingVertical: space.xs, borderTopWidth: 1, borderTopColor: colors.line },
  pill: { ...pillBase, minHeight: 44 },
  pillText: { fontSize: font.sm, fontWeight: '700', color: colors.text },
  chip: { ...pillBase, minHeight: 36, paddingHorizontal: space.md },
  chipOn: { backgroundColor: colors.primary, borderColor: colors.primary },
  chipText: { fontSize: font.sm, fontWeight: '700', color: colors.text },
  chipTextOn: { color: colors.primaryText },
});
