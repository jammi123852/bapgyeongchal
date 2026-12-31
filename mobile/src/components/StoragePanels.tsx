// M6 화면 조각: 냉장고 '보관 점검' · 식품 상세 '보관 방법·이력' · 남은 음식 보관 상태 · 배 아파요 '원인별 발생 조건 비교' · 반복 배탈 · 연구용 성장 그래프.
// 기본 화면에는 지금 해야 할 행동 하나만, 근거·출처는 펼쳐서 본다. 안전·오염·확률·원인 확정 문구를 쓰지 않는다.
import { useCallback, useEffect, useState } from 'react';
import { Linking, Pressable, StyleSheet, Text, View } from 'react-native';

import { GrowthModel, MechanismView, RepeatM6, StorageBar, StorageDetail, StorageRow, api } from '../api';
import { LeftoverPlanPicker } from './LeftoverPlan';
import { colors, font, ink, pillBase, pillOn, radius, space } from '../theme';
import { Basis } from '../components/Basis';

const CAT_TONE: Record<string, string> = { F: colors.warn, D: colors.warn, C: colors.warn, E: colors.sub, B: colors.primary, H: colors.sub, G: colors.sub, A: colors.primary };

function Pill({ label, on, onPress, disabled }: { label: string; on?: boolean; onPress: () => void; disabled?: boolean }) {
  return (
    <Pressable accessibilityRole="button" accessibilityState={{ selected: !!on, disabled: !!disabled }} disabled={disabled} onPress={onPress}
      style={[styles.pill, on && pillOn, disabled && { opacity: 0.5 }]}>
      <Text style={[styles.pillText, on && { color: colors.primaryText }]}>{label}</Text>
    </Pressable>
  );
}

// 비교표 한 줄 다듬기: 줄마다 붙는 단서 괄호와 'N~N시간' 중복 숫자만 정리(뜻은 그대로)
function tidy(t: string) {
  return t.replace(/\(배제 아님\)/g, '').replace(/\(균·독소가 있었다는 증거는 아님\)/g, '').replace(/(\d+)~\1시간/g, '$1시간').trim();
}

function hours(h: number | null) {
  if (h == null) return '모름';
  return h < 48 ? `${Math.round(h)}시간` : `${Math.round((h / 24) * 10) / 10}일`;
}

// 권장 기간 대비 경과 막대(균 증식량 아님). 최소~최대 경과를 겹쳐 그린다.
export function ElapsedBar({ b }: { b: StorageBar }) {
  const max = Math.max(b.range_max_h, b.elapsed_max_h ?? b.elapsed_min_h, 1);
  const pct = (v: number) => `${Math.min(100, Math.max(0, (v / max) * 100))}%` as const;
  return (
    <View style={{ gap: 4 }} accessibilityLabel={`${b.label}: 경과 ${hours(b.elapsed_min_h)}${b.elapsed_max_h != null && b.elapsed_max_h !== b.elapsed_min_h ? `~${hours(b.elapsed_max_h)}` : ''}, 권장 ${hours(b.range_min_h)}~${hours(b.range_max_h)}`}>
      <Text style={styles.meta}>{b.label}</Text>
      <View style={styles.track}>
        <View style={[styles.rangeBand, { left: pct(b.range_min_h), width: pct(b.range_max_h - b.range_min_h) }]} />
        <View style={[styles.fill, { width: pct(b.elapsed_min_h) }]} />
        {b.elapsed_max_h != null && b.elapsed_max_h > b.elapsed_min_h && (
          <View style={[styles.fillMaybe, { left: pct(b.elapsed_min_h), width: pct(b.elapsed_max_h - b.elapsed_min_h) }]} />
        )}
      </View>
      <Text style={styles.meta}>경과 {hours(b.elapsed_min_h)}{b.elapsed_max_h != null && b.elapsed_max_h !== b.elapsed_min_h ? `~${hours(b.elapsed_max_h)}` : ''} · 권장 {hours(b.range_min_h)}~{hours(b.range_max_h)} · {b.meaning}</Text>
    </View>
  );
}

function Guidance({ g }: { g: StorageDetail['guidance'] }) {
  const [open, setOpen] = useState(false);
  if (!g.length) return null;
  return (
    <View style={{ gap: space.xs }}>
      <Pressable accessibilityRole="button" onPress={() => setOpen(!open)} style={styles.toggle}>
        <Text style={styles.sub}>공식 보관 방법과 출처 {open ? '▲' : '▼'}</Text>
      </Pressable>
      {open && g.map((r) => (
        <View key={r.id} style={styles.box}>
          <Text style={styles.name}>{r.topic}{r.kind === 'QUALITY' ? ' (품질 기준)' : ''}</Text>
          {r.quotes.map((q, i) => (
            <Pressable key={i} accessibilityRole="link" onPress={() => Linking.openURL(q.url).catch(() => undefined)}>
              <Text style={styles.quote}>“{q.text}”</Text>
              <Text style={styles.meta}>{q.org}({q.country}) 「{q.title}」 {q.date}{q.page ? ` · ${q.page}쪽` : ''}</Text>
            </Pressable>
          ))}
        </View>
      ))}
    </View>
  );
}

// M6.1 선택 질문: 상온 1~2시간처럼 공식 고온 기준(32.2℃ 넘는 곳 1시간)이 결과를 바꿀 때만. 온도를 재거나 적지 않는다.
function HotAsk({ d, onHot }: { d: StorageDetail; onHot?: (segment: string, answer: string) => void }) {
  const a = d.asks?.[0];
  if (!a || !onHot) return null;
  return (
    <View style={styles.ask} accessibilityLabel="더운 곳이었는지 선택 질문">
      <Text style={styles.sub}>{a.text} (선택)</Text>
      <View style={styles.row}>{a.options.map(([v, l]) => <Pill key={v} label={l} onPress={() => onHot(a.segment, v)} />)}</View>
    </View>
  );
}

// M6.3: 안전 정보를 확인하지 못해 현재 식품 권고에서 뺀 일반 조리·보관 방법 — 펼쳐서만 보고, 이 식품을 먹어도 된다는 뜻이 아님을 같은 줄에 적는다
function GeneralInfo({ d }: { d: StorageDetail }) {
  const [open, setOpen] = useState(false);
  if (!d.general_info?.length) return null;
  return (
    <View style={{ gap: 4 }}>
      <Pressable accessibilityRole="button" onPress={() => setOpen(!open)} style={styles.toggle}>
        <Text style={styles.sub}>일반적인 조리·보관 방법(이 식품 권고 아님) {open ? '▲' : '▼'}</Text>
      </Pressable>
      {open && d.general_info.map((g) => <Text key={g.code} style={styles.body}>· {g.text} — {g.note}</Text>)}
    </View>
  );
}

// FINAL-2 문구 정리: 결론 한 줄 → 할 일 → '위치·보관' 값 → 근거·이력·출처는 '자세히'에서. 내부 등급 코드([G] 등)와 면책 문단은 화면에 안 쓴다.
export const HEADLINE: Record<string, string> = {
  A: '권장 보관 범위 안이에요', B: '권장 기간이 곧 끝나요', C: '권장 기간이 지났어요', D: '권장과 다르게 보관한 기록이 있어요',
  E: '보관 기록이 부족해요', F: '회수 공고를 확인해 주세요', G: '포장에 적힌 보관 방법을 따라 주세요', H: '실온 권장 기간이 지났어요',
};

function dur(t: string) {
  return t.replace(/~모름$/, ' 넘게');
}

function StatusBody({ d, onHot }: { d: StorageDetail; onHot?: (segment: string, answer: string) => void }) {
  const [more, setMore] = useState(false);
  const last = d.segments[d.segments.length - 1];
  const head = HEADLINE[d.overall] ?? d.overall_label;
  // 결론과 같은 말을 되풀이하는 근거 문장은 '자세히'에서도 빼고, 나머지만 둔다
  const findings = d.findings.filter((f) => !(f.cat === 'G' && d.overall === 'G'));
  return (
    <View style={{ gap: space.sm }}>
      <Text style={[styles.status, { color: CAT_TONE[d.overall] ?? colors.text }]}>{head}</Text>
      {d.actions[0] && <Text style={styles.action}>{d.actions[0].text}</Text>}
      {d.actions.slice(1).map((a) => <Text key={a.code} style={styles.body}>{a.text}</Text>)}
      <View style={styles.kv}>
        <Text style={styles.k}>위치</Text><Text style={styles.v}>{d.current_location_label}</Text>
      </View>
      {last && (
        <View style={styles.kv}>
          <Text style={styles.k}>보관</Text><Text style={styles.v}>{dur(last.duration)}{last.temp_c != null ? ` · ${last.temp_c}℃` : ''}</Text>
        </View>
      )}
      <HotAsk d={d} onHot={onHot} />
      <Pressable accessibilityRole="button" accessibilityState={{ expanded: more }} onPress={() => setMore(!more)} style={styles.toggle}>
        <Text style={styles.sub}>자세히 {more ? '▲' : '▼'}</Text>
      </Pressable>
      {more && (
        <View style={{ gap: space.sm }}>
          {d.actions[0]?.limits ? <Text style={styles.body}>{d.actions[0].limits}</Text> : null}
          {findings.map((f) => <Text key={f.code} style={styles.body}>{f.text}</Text>)}
          {d.bars.map((b) => <ElapsedBar key={b.kind} b={b} />)}
          <Text style={styles.sub}>보관 이력</Text>
          {d.segments.map((s, i) => (
            <Text key={i} style={styles.body}>{s.label} · {s.start}부터 {dur(s.duration)}{s.temp_c != null ? ` · ${s.temp_c}℃` : ''}</Text>
          ))}
          {d.unknown && d.unknown.length > 0 && <Text style={styles.body}>모르는 것: {d.unknown.map((u) => u.replace(/\(.*\)/, '').trim()).join(', ')}</Text>}
          <GeneralInfo d={d} />
          <Guidance g={d.guidance} />
        </View>
      )}
    </View>
  );
}

// 식품 상세: 보관 방법·이력 + 위치 바꾸기(바뀔 때만 한 번 누름)
export function ItemStorage({ token, itemId, defaultOpen = false, onChanged }: { token: string; itemId: string; defaultOpen?: boolean; onChanged?: () => void }) {
  const [open, setOpen] = useState(defaultOpen); // PC 상세 칸은 처음부터 펼침 (FINAL-1)
  const [d, setD] = useState<StorageDetail | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const load = useCallback(() => { api.storageItem(token, itemId).then(setD).catch(() => setErr('보관 정보를 불러오지 못했어요.')); }, [token, itemId]);
  useEffect(() => { if (open && !d) load(); }, [open, d, load]);
  const send = async (event: string, location?: string) => {
    // QA-01: 서버 저장이 성공했을 때만 부모(냉장고 목록·상세 상단·추천)에 알린다. 실패하면 화면을 바꾸지 않는다
    try { setD(await api.storageEvent(token, itemId, { event, ...(location ? { location } : {}) })); onChanged?.(); } catch { setErr('기록하지 못했어요.'); }
  };
  const hot = async (segment: string, answer: string) => {
    try { setD(await api.storageHot(token, itemId, segment, answer)); onChanged?.(); } catch { setErr('기록하지 못했어요.'); }
  };
  const cur = d?.current_location;
  return (
    <View style={styles.card} accessibilityLabel="보관 방법과 이력">
      <Pressable accessibilityRole="button" onPress={() => setOpen(!open)} style={styles.toggle}>
        <Text style={styles.title}>보관 {open ? '▲' : '▼'}</Text>
      </Pressable>
      {open && err && <Text style={styles.meta}>{err}</Text>}
      {open && d && (
        <View style={{ gap: space.sm }}>
          <StatusBody d={d} onHot={hot} />
          <Text style={styles.sub}>방금 옮겼다면 눌러 주세요</Text>
          <View style={styles.row}>
            {cur !== 'ROOM' && <Pill label="상온에 둘게요" onPress={() => send('MOVE', 'ROOM')} />}
            {cur !== 'FRIDGE' && <Pill label="냉장고에 넣었어요" onPress={() => send('MOVE', 'FRIDGE')} />}
            {cur !== 'FREEZER' && <Pill label="냉동실에 넣었어요" onPress={() => send('MOVE', 'FREEZER')} />}
            {cur === 'FREEZER' && <Pill label="냉장실에서 해동 시작" onPress={() => send('THAW_START')} />}
            {cur === 'FRIDGE_THAW' && <Pill label="해동 끝났어요" onPress={() => send('THAW_DONE')} />}
            <Pill label="개봉했어요" onPress={() => send('OPEN')} />
          </View>
        </View>
      )}
    </View>
  );
}

// 냉장고 머리: '보관 점검' — 먼저 볼 식품만(기본은 닫힘, 냉장고를 밀어내지 않음)
export function StorageCheckPanel({ token, onPick }: { token: string; onPick?: (id: string) => void }) {
  const [rows, setRows] = useState<StorageRow[] | null>(null);
  const [showUnknown, setShowUnknown] = useState(false);
  useEffect(() => { api.storageItems(token).then(setRows).catch(() => setRows([])); }, [token]);
  if (!rows) return null;
  // FINAL-2: 손볼 식품(회수·보관 위반·기간 지남·임박)만 바로, 정보·기준이 부족한 식품은 한 줄로 묶고 눌렀을 때만 이름을 보여 준다
  const act = rows.filter((r) => ['F', 'D', 'C', 'B', 'H'].includes(r.overall));
  const unknown = rows.filter((r) => ['E', 'G'].includes(r.overall));
  return (
    <View style={styles.card} accessibilityLabel="보관 점검">
      <Text style={styles.title}>보관 점검 · 확인할 식품 {act.length}개</Text>
      {act.length === 0 && <Text style={styles.meta}>지금 손볼 식품이 없어요.</Text>}
      {act.slice(0, 8).map((r) => (
        <Pressable key={r.id} accessibilityRole="button" onPress={() => onPick?.(r.id)} style={styles.item}>
          <Text style={styles.name}>{r.name} · {r.location}</Text>
          <Text style={[styles.meta, { color: CAT_TONE[r.overall] }]}>{HEADLINE[r.overall] ?? r.overall_label}</Text>
          {r.action && <Text style={styles.body}>{r.action.text}</Text>}
        </Pressable>
      ))}
      {unknown.length > 0 && (
        <Pressable accessibilityRole="button" accessibilityState={{ expanded: showUnknown }} onPress={() => setShowUnknown(!showUnknown)} style={styles.toggle}>
          <Text style={styles.sub}>보관 기록이 부족한 식품 {unknown.length}개 {showUnknown ? '▲' : '▼'}</Text>
        </Pressable>
      )}
      {showUnknown && (
        <Text style={styles.meta}>
          {unknown.map((r) => r.name).join(', ')}
        </Text>
      )}
    </View>
  );
}

// 남은 음식 보관 상태(M1.4 이력에 더해 M6 관리 상태·재가열 안내)
export function LeftoverStorage({ token, leftoverId }: { token: string; leftoverId: string }) {
  const [d, setD] = useState<StorageDetail | null>(null);
  useEffect(() => { api.storageLeftover(token, leftoverId).then(setD).catch(() => setD(null)); }, [token, leftoverId]);
  if (!d) return null;
  const hot = (segment: string, answer: string) => { api.leftoverHot(token, leftoverId, segment, answer).then(setD).catch(() => undefined); };
  return (
    <View style={styles.box} accessibilityLabel="남은 음식 보관 상태">
      <StatusBody d={d} onHot={hot} />
      {/* QA-01: 예정을 바꿔 다시 볼 수 있다(저장하지 않음 · 실제 보관 이력은 그대로) */}
      <LeftoverPlanPicker load={(plan) => api.leftoverPlanAdvice(token, leftoverId, plan)} />
    </View>
  );
}

// ───────────────────────── 배 아파요: 원인별 발생 조건 비교 ─────────────────────────
const ST_MARK: Record<string, string> = { MATCH: '일치', PARTIAL: '일부', CONFLICT: '상충', UNKNOWN: '모름', NOT_APPLICABLE: '해당 없음', NO_SOURCE: '자료 부족' };

export function MechanismPanel({ token, symptomId }: { token: string; symptomId: string }) {
  const [open, setOpen] = useState(false);
  const [d, setD] = useState<MechanismView | null>(null);
  const [cause, setCause] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { if (open && !d) api.mechanism(token, symptomId).then(setD).catch(() => setErr('불러오지 못했어요.')); }, [open, d, token, symptomId]);
  const answer = async (qid: string, a: string, target?: string | null) => {
    try { setD(await api.mechanismAnswer(token, symptomId, qid, a, target)); } catch { setErr('저장하지 못했어요.'); }
  };
  return (
    <View style={styles.card} accessibilityLabel="원인별 발생 조건 비교">
      <Pressable accessibilityRole="button" onPress={() => setOpen(!open)} style={styles.toggle}>
        <Text style={styles.title}>원인별 발생 조건 비교 {open ? '▲' : '▼'}</Text>
      </Pressable>
      {open && err && <Text style={styles.meta}>{err}</Text>}
      {open && d && (
        <View style={{ gap: space.sm }}>
          {d.red_flags.length > 0 && (
            <View style={styles.warnBox}><Text style={styles.warnText}>위험 신호({d.red_flags.join(', ')})가 있어요. 이 비교보다 의료기관 상담이 먼저예요.</Text></View>
          )}
          {d.neuro_question && (
            <View style={styles.ask} accessibilityLabel="신경 증상 확인(선택)">
              <Text style={styles.sub}>{d.neuro_question.text} (선택)</Text>
              <View style={styles.row}>{d.neuro_question.options.map(([v, l]) => <Pill key={v} label={l} onPress={() => answer('Q_NEURO', v)} />)}</View>
            </View>
          )}
          {d.question && (
            <View style={styles.ask}>
              <Text style={styles.sub}>{d.question.target_name ? `'${d.question.target_name}' — ` : ''}{d.question.text} (선택)</Text>
              <View style={styles.row}>{d.question.options.map(([v, l]) => <Pill key={v} label={l} onPress={() => answer(d.question!.id, v, d.question!.target)} />)}</View>
              <Text style={styles.meta}>{`${d.question.target_name ? `${d.question.target_name} · ` : ''}답하지 않아도 돼요.`}</Text>
            </View>
          )}
          {!d.question && (d.unresolved_pairs?.length ?? 0) > 0 && (
            <Text style={styles.meta}>지금 기록과 질문으로는 구분할 수 없는 원인: {d.unresolved_pairs!.map((p) => p.join('·')).join(' / ')}</Text>
          )}
          <Text style={styles.meta}>증상 시작 {d.onset} · 비교한 식사 {d.meals.map((m) => m.name).join(', ') || '없음'}</Text>
          {d.comparison.causes.map((c) => {
            const best = c.meals.find((m) => ['MATCH', 'PARTIAL'].includes(m.axes.T.state));
            return (
              <View key={c.id} style={styles.item}>
                <Pressable accessibilityRole="button" onPress={() => setCause(cause === c.id ? null : c.id)} style={{ minHeight: 44, justifyContent: 'center', gap: 2 }}>
                  <Text style={styles.name}>{c.name} · {c.category === 'VIRUS' ? '바이러스' : '세균'} · {c.fsk_class} {cause === c.id ? '▲' : '▼'}</Text>
                  <Text style={styles.meta}>{c.mechanism_ko}</Text>
                  {best && <Text style={styles.body}>{best.name}: {Object.entries(best.axes).map(([a, v]) => `${d.axis_labels[a].replace(/\(.*\)/, '')} ${ST_MARK[v.state]}`).join(' · ')}</Text>}
                </Pressable>
                {cause === c.id && (
                  <View style={{ gap: 4 }}>
                    {c.reheat_note && <Text style={styles.note}>{c.reheat_note}</Text>}
                    {c.storage_note && <Text style={styles.note}>{c.storage_note}</Text>}
                    {c.meals.map((m) => (
                      <View key={m.key} style={styles.box}>
                        <Text style={styles.name}>{m.name}</Text>
                        {Object.entries(m.axes).map(([a, v]) => <Text key={a} style={styles.meta}>{d.axis_labels[a].replace(/\(.*\)/, '')}: {tidy(v.why)}</Text>)}
                        {m.conditions.map((x) => <Text key={x.code} style={styles.meta}>· {x.label}: {tidy(x.why)}</Text>)}
                      </View>
                    ))}
                  </View>
                )}
              </View>
            );
          })}
          <Medical d={d} />
          {d.reference_only.length > 0 && (
            <Basis label="비교에 넣지 않은 원인" items={d.reference_only.map((r) => `${r.name}: ${r.reason}`)} />
          )}
          <Lab token={token} symptomId={symptomId} label={d.lab.label} causes={d.comparison.causes.map((c) => [c.id, c.name])} />
          <Basis items={['맞지 않는 근거가 있어도 원인에서 빼지 않아요.', '보관 기록이 권고와 달라도 균이 있었다는 뜻은 아니에요.', d.scope_note, d.notice]} />
        </View>
      )}
    </View>
  );
}

function Medical({ d }: { d: MechanismView }) {
  const [open, setOpen] = useState(false);
  return (
    <View style={{ gap: 4 }}>
      <Pressable accessibilityRole="button" onPress={() => setOpen(!open)} style={styles.toggle}>
        <Text style={styles.sub}>원인 후보별 주의와 공통 안내 {open ? '▲' : '▼'}</Text>
      </Pressable>
      {open && (
        <View style={{ gap: 4 }}>
          <Text style={styles.meta}>원인을 정한 것이 아니에요. 기록과 맞는 원인 후보가 있을 때만 그 원인의 공식 주의를 보여 드려요. 치료·약은 의료진과 정하세요.</Text>
          {(d.cause_cautions ?? []).map((c, i) => (
            <View key={`c${i}`} style={styles.box}>
              <Text style={styles.name}>{c.name}</Text>
              <Text style={styles.body}>{c.text_ko}</Text>
              {c.reason ? <Text style={styles.meta}>{c.reason}</Text> : null}
              <Text style={styles.quote}>원문 “{c.text}” — {c.org} 「{c.title}」{c.page ? ` ${c.page}쪽` : ''} {c.date}</Text>
            </View>
          ))}
          {d.medical.map((m) => (
            <View key={m.id} style={styles.box}>
              <Text style={styles.name}>{m.name}</Text>
              {m.quotes.map((q, i) => (
                <View key={i} style={{ gap: 2 }}>
                  {q.text_ko ? <Text style={styles.body}>{q.text_ko}{q.audience ? ` (${q.audience})` : ''}</Text> : null}
                  {q.condition_ko ? <Text style={styles.body}>{q.condition_ko}</Text> : null}
                  <Text style={styles.quote}>원문 “{q.text}” — {q.org} 「{q.title}」 {q.date}</Text>
                </View>
              ))}
              {m.note && <Text style={styles.meta}>{m.note}</Text>}
              {m.ko_note && <Text style={styles.meta}>{m.ko_note}</Text>}
            </View>
          ))}
        </View>
      )}
    </View>
  );
}

function Lab({ token, symptomId, label, causes }: { token: string; symptomId: string; label: string; causes: string[][] }) {
  const [open, setOpen] = useState(false);
  const [cur, setCur] = useState(label);
  return (
    <View style={{ gap: 4 }}>
      <Pressable accessibilityRole="button" onPress={() => setOpen(!open)} style={styles.toggle}>
        <Text style={styles.sub}>검사 결과로 원인이 확인됐다면(선택) · 지금: {cur} {open ? '▲' : '▼'}</Text>
      </Pressable>
      {open && (
        <View style={styles.row}>
          {causes.map(([id, nm]) => <Pill key={id} label={nm} onPress={async () => { const r = await api.labResult(token, symptomId, id).catch(() => null); if (r) setCur(r.label); }} />)}
          <Pill label="확인 안 됨" onPress={async () => { const r = await api.labResult(token, symptomId, null).catch(() => null); if (r) setCur(r.label); }} />
        </View>
      )}
    </View>
  );
}

export function RepeatPanel({ token, symptomId }: { token: string; symptomId: string }) {
  const [open, setOpen] = useState(false);
  const [d, setD] = useState<RepeatM6 | null>(null);
  useEffect(() => { if (open && !d) api.repeatM6(token, symptomId).then(setD).catch(() => setD(null)); }, [open, d, token, symptomId]);
  return (
    <View style={styles.card} accessibilityLabel="반복 배탈과 식품 관리 습관">
      <Pressable accessibilityRole="button" onPress={() => setOpen(!open)} style={styles.toggle}>
        <Text style={styles.title}>반복 배탈·식품 관리 습관 {open ? '▲' : '▼'}</Text>
      </Pressable>
      {open && d && (
        <View style={{ gap: 4 }}>
          {d.summary.map((s, i) => <Text key={i} style={styles.body}>{s}</Text>)}
          {d.same_purchase.map((s, i) => <Text key={`p${i}`} style={styles.meta}>· {s}</Text>)}
          {d.same_kind.map((s, i) => <Text key={`k${i}`} style={styles.meta}>· {s}</Text>)}
          {d.habits.map((h) => <Text key={h.code} style={styles.meta}>· {h.label} {h.count}건</Text>)}
          <Text style={styles.body}>{d.consult}</Text>
          <Basis items={[d.postinfection.text, d.notice]} />
        </View>
      )}
    </View>
  );
}

// ───────────────────────── 연구용 성장 그래프(정보 화면) ─────────────────────────
export function GrowthResearch() {
  const [open, setOpen] = useState(false);
  const [g, setG] = useState<GrowthModel | null>(null);
  const [pick, setPick] = useState('scottA|8|30');
  useEffect(() => { if (open && !g) api.growthModel({}).then(setG).catch(() => setG(null)); }, [open, g]);
  const c = g?.conditions.find((x) => `${x.strain}|${x.temp_c}|${x.treatment_min}` === pick);
  const W = 280, H = 140, tMax = 30, yMax = 10;
  const px = (t: number) => (t / tMax) * W;
  const py = (y: number) => H - (Math.max(0, Math.min(yMax, y)) / yMax) * H;
  return (
    <View style={styles.card} accessibilityLabel="연구용 성장 곡선">
      <Pressable accessibilityRole="button" onPress={() => setOpen(!open)} style={styles.toggle}>
        <Text style={styles.title}>연구용: 공개 실험 데이터 성장 곡선 {open ? '▲' : '▼'}</Text>
      </Pressable>
      {open && g && (
        <View style={{ gap: space.sm }}>
          <Text style={styles.meta}>{g.organism} · {g.matrix} · {g.model}</Text>
          <View style={styles.row}>
            {g.conditions.filter((x) => x.strain === 'scottA').map((x) => {
              const k = `${x.strain}|${x.temp_c}|${x.treatment_min}`;
              return <Pill key={k} label={`${x.temp_c}℃ · 처리 ${x.treatment_min}분`} on={pick === k} onPress={() => setPick(k)} />;
            })}
          </View>
          {c && (
            <View style={{ gap: 4 }}>
              <View style={[styles.chart, { width: W, height: H }]} accessibilityLabel="관측점과 모델 곡선">
                {c.curve.fitted.map(([t, y], i) => <View key={`f${i}`} style={[styles.dotLine, { left: px(t) - 1, top: py(y) - 1 }]} />)}
                {c.curve.observed.map(([t, y], i) => <View key={`o${i}`} style={[styles.dotObs, { left: px(t) - 3, top: py(y) - 3 }]} />)}
              </View>
              <Text style={styles.meta}>가로: 보관 일수(0~30일) · 세로: log CFU/g(0~10) · 점: 실측(반복 3회) · 선: Baranyi 모델 적합</Text>
              <Text style={styles.meta}>μ {c.mu_log10_per_day.toFixed(2)} log/일 · 지연기 {c.lag_day.toFixed(1)}일 · RMSE {c.rmse.toFixed(2)}{c.author_mu != null ? ` · 논문 μ ${c.author_mu}` : ''}</Text>
            </View>
          )}
          <Text style={styles.meta}>처리 조건 하나를 빼고 예측한 오차(RMSE 중앙값): 4℃ {g.loto_summary['observed_y0_4C']?.rmse_median.toFixed(2)} · 8℃ {g.loto_summary['observed_y0_8C']?.rmse_median.toFixed(2)} log CFU/g</Text>
          {g.comparison && (
            <View style={styles.box} accessibilityLabel="성장 모델 비교(연구용)">
              <Text style={styles.sub}>모델 비교(연구용, 실험 단위로 나눠 예측한 RMSE 중앙값)</Text>
              {g.comparison.rows.map((r, i) => <Text key={i} style={styles.meta}>{r.eval} · {r.model} {r.median_rmse.toFixed(2)} (곡선 {r.n})</Text>)}
              {g.comparison.secondary.map((r, i) => <Text key={`s${i}`} style={styles.meta}>살모넬라 온도 모델 · {r.model} 평균 절대오차 {r.mae.toFixed(3)} log/시간 (온도 {r.n}개)</Text>)}
              {g.comparison.notes.map((n, i) => <Text key={`n${i}`} style={styles.meta}>· {n}</Text>)}
            </View>
          )}
          <Basis label="쓰는 범위·자료" items={[...g.use_limits, `${g.notice} 자료: doi ${g.data.doi} (${g.data.license})`]} />
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  card: { backgroundColor: colors.card, borderRadius: radius.md, padding: space.md, gap: space.sm, ...ink },
  box: { backgroundColor: colors.surface, borderRadius: radius.sm, padding: space.xs, gap: 2 },
  ask: { backgroundColor: colors.soft, borderRadius: radius.md, padding: space.sm, gap: space.xs },
  toggle: { minHeight: 44, justifyContent: 'center' },
  kv: { flexDirection: 'row', gap: space.md },
  k: { width: 36, fontSize: font.sm, color: colors.sub },
  v: { flex: 1, fontSize: font.sm, color: colors.text, fontWeight: '600' },
  title: { fontSize: font.base, fontWeight: '800', color: colors.text },
  sub: { fontSize: font.sm, fontWeight: '700', color: colors.text },
  name: { fontSize: font.base, fontWeight: '700', color: colors.text },
  status: { fontSize: font.base, fontWeight: '800' },
  action: { fontSize: font.base, fontWeight: '700', color: colors.text, backgroundColor: colors.soft, borderRadius: radius.sm, padding: space.xs },
  body: { fontSize: font.sm, color: colors.text, lineHeight: 20 },
  meta: { fontSize: font.sm, color: colors.sub, lineHeight: 20 },
  quote: { fontSize: font.sm, color: colors.text, lineHeight: 20, fontStyle: 'italic' },
  note: { fontSize: font.sm, color: colors.text, backgroundColor: colors.soft, padding: space.xs, borderRadius: radius.sm },
  notice: { fontSize: font.sm, color: colors.text, lineHeight: 20 },
  item: { borderTopWidth: 1, borderTopColor: colors.line, paddingTop: space.xs, gap: 2 },
  row: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  pill: { ...pillBase, minHeight: 44, justifyContent: 'center' },
  pillText: { fontSize: font.sm, fontWeight: '700', color: colors.text },
  track: { height: 12, borderRadius: 6, backgroundColor: colors.line, overflow: 'hidden', position: 'relative' },
  rangeBand: { position: 'absolute', top: 0, bottom: 0, backgroundColor: colors.soft, borderLeftWidth: 1, borderRightWidth: 1, borderColor: colors.sub },
  fill: { position: 'absolute', top: 2, bottom: 2, left: 0, backgroundColor: colors.primary, borderRadius: 4 },
  fillMaybe: { position: 'absolute', top: 4, bottom: 4, backgroundColor: colors.primary, opacity: 0.35 },
  warnBox: { backgroundColor: colors.warnSoft, borderRadius: radius.md, padding: space.sm, borderWidth: 1, borderColor: colors.warn },
  warnText: { fontSize: font.sm, color: colors.warn, fontWeight: '700' },
  chart: { position: 'relative', backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.line, borderRadius: radius.sm, overflow: 'hidden' },
  dotLine: { position: 'absolute', width: 3, height: 3, borderRadius: 2, backgroundColor: colors.primary },
  dotObs: { position: 'absolute', width: 7, height: 7, borderRadius: 4, borderWidth: 1.5, borderColor: colors.text, backgroundColor: colors.surface },
});
